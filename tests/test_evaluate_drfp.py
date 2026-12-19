import csv
from hashlib import sha256
from importlib.util import find_spec
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import time
import unittest
from unittest.mock import patch

from scripts import evaluate_drfp as evaluator


SPLIT_DEPENDENCIES = all(find_spec(name) is not None for name in ("numpy", "pandas", "rdkit", "sklearn"))
FIXTURE = b"""id,yield,reactant_smiles,solvent_smiles,base_smiles,product_smiles
z,30,CCO.O,CC#N,N,[CH3:1][C@H](O)F
a,60,CCO,CC#N,N,[13CH3][C@@H](O)F
c,40,O,CC#N,N,CO
d,80,CO,CC#N,N,CCO
e,0,CCO,CC#N,N,CCC
f,100,CCO,CC#N,N,CC
g,101,CCO,CC#N,N,CCO
h,nan,CCO,CC#N,N,CCO
i,10,CCO,,N,CCO
"""
SPLIT_FILES = ("environment.json", "excluded-rows.csv", "split-ids.csv", "split-summary.json")
FIT_FILES = ("model.joblib", "holdout-predictions.csv", "metrics.json")


class DrfpEvaluatorTests(unittest.TestCase):
    def setUp(self):
        scratch = TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name)
        self.out = self.root / "run"
        self.data = self.root / "input.csv"
        self.data.write_bytes(FIXTURE)

    def cli(self):
        return subprocess.run(
            [sys.executable, "-B", str(evaluator.SCRIPT), "--data", str(self.data),
             "--out", str(self.out), "--split-only"],
            capture_output=True, text=True, timeout=30, cwd=self.root,
        )

    def test_cli_rejects_wrong_input_before_worker_and_leaves_original_unchanged(self):
        result = self.cli()
        self.assertEqual(result.returncode, 1, result.stderr)
        manifest = json.loads((self.out / "manifest.json").read_bytes())
        self.assertEqual(manifest["mode"], "split-only")
        self.assertEqual(manifest["status"], "supervisor_error")
        self.assertIn("Raw input does not match the frozen SHA-256", manifest["traceback"])
        self.assertFalse((self.out / evaluator.DATA_FILE).exists())
        self.assertFalse((self.out / "stdout.log").exists())
        self.assertEqual(self.data.read_bytes(), FIXTURE)

    def test_cli_refuses_existing_output(self):
        self.out.mkdir()
        sentinel = self.out / "manifest.json"
        sentinel.write_bytes(b"keep")
        self.assertEqual(self.cli().returncode, 2)
        self.assertEqual(sentinel.read_bytes(), b"keep")

    def test_protocol_pin_rejects_changed_bytes(self):
        protocol = self.root / "protocol.json"
        protocol.write_bytes(evaluator.PROTOCOL.read_bytes() + b" ")
        with self.assertRaisesRegex(ValueError, "Protocol does not match"):
            evaluator.pinned_bytes(protocol, evaluator.PROTOCOL_SHA256, "Protocol")

    def supervise_fixture(self, out, source, *, split_only=True, timeout=10):
        script = self.root / "worker.py"
        script.write_text(source, encoding="utf-8")
        protocol = self.root / "fixture-protocol.json"
        protocol.write_text(json.dumps({
            "expected_input_sha256": sha256(FIXTURE).hexdigest(),
            "external_timeout_seconds": timeout,
            "seed": 42,
        }), encoding="utf-8")
        argv = [str(script), "--data", str(self.data), "--out", str(out)]
        if split_only:
            argv.append("--split-only")
        with patch.object(sys, "argv", argv), patch.multiple(
            evaluator, SCRIPT=script, PROTOCOL=protocol,
            PROTOCOL_SHA256=sha256(protocol.read_bytes()).hexdigest(),
        ):
            result = evaluator.main()
        return result, json.loads((out / "manifest.json").read_bytes())

    def test_zero_exit_requires_outputs_for_requested_mode(self):
        write_split = (
            "from pathlib import Path\n"
            f"for name in {SPLIT_FILES!r}: Path(name).write_text('fixture', encoding='utf-8')\n"
        )
        for mode, split_only, source, missing in (
            ("empty", True, "", SPLIT_FILES),
            ("full", False, write_split, FIT_FILES),
            ("split", True, write_split, ()),
        ):
            with self.subTest(mode=mode):
                result, manifest = self.supervise_fixture(self.root / mode, source, split_only=split_only)
                self.assertEqual(manifest["return_code"], 0)
                self.assertEqual(result, int(bool(missing)))
                self.assertEqual(manifest["status"], "artifact_error" if missing else "completed")
                self.assertEqual(manifest.get("missing_artifacts", []), sorted(missing))
                self.assertIn("finished_at_utc", manifest)

    def test_artifact_hash_lock_publishes_terminal_failure_and_preserves_exit_code(self):
        write_split = (
            "from pathlib import Path\n"
            f"for name in {SPLIT_FILES!r}: Path(name).write_text('fixture', encoding='utf-8')\n"
        )
        fingerprint = evaluator.fingerprint

        def locked(path):
            if path.name == "split-ids.csv":
                raise PermissionError("fixture lock")
            return fingerprint(path)

        with patch.object(evaluator, "fingerprint", side_effect=locked):
            result, manifest = self.supervise_fixture(self.out, write_split)
        self.assertEqual((result, manifest["status"], manifest["return_code"]), (1, "artifact_error", 0))
        self.assertIn("fixture lock", manifest["artifact_errors"]["split-ids.csv"])
        self.assertNotIn("split-ids.csv", manifest["artifacts"])
        self.assertIn("split-summary.json", manifest["artifacts"])
        self.assertIn("finished_at_utc", manifest)

    def test_timeout_stops_owned_descendant_before_it_can_write(self):
        descendant = (
            "from pathlib import Path; import time; Path('child-ready').touch(); "
            "time.sleep(4); Path('child-survived').touch()"
        )
        worker = (
            "import subprocess, sys, time\n"
            f"subprocess.Popen([sys.executable, '-B', '-c', {descendant!r}])\n"
            "time.sleep(10)\n"
        )
        result, manifest = self.supervise_fixture(self.out, worker, timeout=2)
        self.assertEqual((result, manifest["status"]), (1, "timeout"))
        self.assertTrue((self.out / "child-ready").is_file(), "Fixture descendant did not start")
        time.sleep(4)
        self.assertFalse((self.out / "child-survived").exists())

    @unittest.skipUnless(SPLIT_DEPENDENCIES, "DRFP split environment is unavailable")
    def test_split_keeps_row_order_and_groups_connectivity_without_rewriting_reactions(self):
        protocol = json.loads(evaluator.PROTOCOL.read_bytes())
        self.out.mkdir()
        train, holdout = evaluator.prepare_split(FIXTURE, self.out, protocol)
        self.assertTrue(set(train["canonical_product_group"]).isdisjoint(holdout["canonical_product_group"]))
        with (self.out / "split-ids.csv").open(newline="", encoding="utf-8") as file:
            rows = list(csv.DictReader(file))
        self.assertEqual([row["id"] for row in rows], list("zacdef"))
        self.assertEqual(rows[0]["partition"], rows[1]["partition"])
        self.assertEqual(rows[0]["canonical_product_group"], rows[1]["canonical_product_group"])
        partition = train if rows[0]["partition"] == "train" else holdout
        self.assertEqual(partition.loc[partition["id"] == "z", "reaction_smiles"].item(),
                         "CCO.O.CC#N.N>>[CH3:1][C@H](O)F")
        with (self.out / "excluded-rows.csv").open(newline="", encoding="utf-8") as file:
            excluded = list(csv.DictReader(file))
        self.assertEqual([(row["id"], row["reason"]) for row in excluded], [
            ("g", "yield_outside_0_to_100"), ("h", "missing_or_nonfinite_yield"),
            ("i", "missing_or_unparseable_smiles"),
        ])

    @unittest.skipUnless(SPLIT_DEPENDENCIES, "DRFP metrics environment is unavailable")
    def test_metrics_use_percentage_points_without_clipping(self):
        scores = evaluator.metrics([0, 40, 100], [-10, 70, 110])
        self.assertAlmostEqual(scores["mae_percentage_points"], 50 / 3)
        self.assertAlmostEqual(scores["rmse_percentage_points"], (1100 / 3) ** 0.5)
        self.assertAlmostEqual(scores["r2"], 1 - 1100 / (15200 / 3))


if __name__ == "__main__":
    unittest.main()
