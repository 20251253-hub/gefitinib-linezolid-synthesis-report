import hashlib
from importlib.util import find_spec
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from scripts import predict_route


SCRIPT = Path(predict_route.__file__).resolve()
HAS_RDKIT = find_spec("rdkit") is not None
SMOKE_ASSETS = os.environ.get("ROUTE_TEST_ASSETS")


class PredictRouteTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.base = Path(directory.name)
        self.out = self.base / "run"
        self.assets = self.base / "assets"

    def run_cli(self, smiles, *options):
        return subprocess.run(
            [sys.executable, "-B", str(SCRIPT), "--smiles", smiles, "--assets", str(self.assets),
             "--out", str(self.out), *options], capture_output=True, text=True, timeout=200,
        )

    def read(self, name):
        return json.loads((self.out / name).read_bytes())

    def test_limits_cannot_be_increased_or_disabled(self):
        for option, invalid in (("--max-iterations", ("0", "101")), ("--search-seconds", ("-1", "61"))):
            for value in invalid:
                with self.subTest(option=option, value=value):
                    process = self.run_cli("CO", option, value)
                    self.assertEqual(process.returncode, 2, process.stderr)
                    self.assertIn("must be an integer", process.stderr)
                    self.assertFalse(self.out.exists())

    def test_existing_output_is_untouched(self):
        self.out.mkdir()
        sentinel = self.out / "result.json"
        sentinel.write_bytes(b"previous result")
        process = self.run_cli("CO")
        self.assertEqual(process.returncode, 2)
        self.assertEqual(sentinel.read_bytes(), b"previous result")
        self.assertEqual(list(self.out.iterdir()), [sentinel])

    def test_supervisor_timeout_records_error_and_terminates_worker(self):
        self.out.mkdir()
        with patch.object(predict_route.subprocess, "Popen") as spawn, patch.object(predict_route, "stop_worker") as stop:
            process = spawn.return_value.__enter__.return_value
            process.wait.side_effect = subprocess.TimeoutExpired("worker", 180)
            process.returncode = 1
            result = predict_route.supervise(self.out)
            process.wait.assert_called_once_with(timeout=180)
            self.assertIs(stop.call_args.args[0], process)
        self.assertEqual(result["status"], "timeout")
        self.assertEqual(result["error"]["code"], "hard_timeout")

    def test_failure_when_worker_exits_without_result(self):
        self.out.mkdir()
        with patch.object(predict_route.subprocess, "Popen") as spawn:
            spawn.return_value.__enter__.return_value.returncode = 2
            result = predict_route.supervise(self.out)
        self.assertEqual(result["error"]["code"], "worker_exit")
        self.assertEqual(result["return_code"], 2)

    @unittest.skipUnless(HAS_RDKIT, "RDKit is needed for SMILES validation")
    def test_invalid_smiles_leaves_durable_input_and_failure(self):
        process = self.run_cli("C1", "--name", "example")
        self.assertEqual(process.returncode, 1, process.stderr)
        request = self.read("input.json")
        self.assertEqual((request["smiles"], request["name"], request["seed"]), ("C1", "example", 42))
        self.assertEqual(request["search"], {
            "algorithm": "mcts", "iteration_limit": 100, "time_limit": 60,
            "max_transforms": 6, "return_first": False, "exclude_target_from_stock": True,
        })
        self.assertEqual(request["external_timeout_seconds"], 180)
        result = self.read("result.json")
        self.assertEqual((result["status"], result["stage"], result["error"]["code"]),
                         ("failed", "input_validation", "invalid_smiles"))
        self.assertEqual(result["input"]["sha256"], hashlib.sha256((self.out / "input.json").read_bytes()).hexdigest())
        self.assertFalse((self.out / "config.json").exists())

    @unittest.skipUnless(HAS_RDKIT, "RDKit is needed for SMILES validation")
    def test_disconnected_and_placeholder_are_rejected(self):
        for smiles, expected in (("C[NH3+].[Cl-]", "disconnected_target"), ("*C", "placeholder_atom")):
            with self.subTest(smiles=smiles):
                with self.assertRaises(predict_route.RunFailure) as error:
                    predict_route.validate_target(smiles)
                self.assertEqual(error.exception.code, expected)

    @unittest.skipUnless(HAS_RDKIT, "RDKit is needed for SMILES validation")
    def test_unspecified_stereo_is_recorded_even_when_assets_missing(self):
        process = self.run_cli("CC(O)C(F)=CC", "--max-iterations", "20", "--search-seconds", "15")
        self.assertEqual(process.returncode, 1, process.stderr)
        self.assertEqual(self.read("result.json")["error"]["code"], "missing_assets")
        warning, = self.read("result.json")["warnings"]
        self.assertEqual(warning["code"], "unspecified_stereo")
        self.assertEqual({site["type"] for site in warning["sites"]}, {"Atom_Tetrahedral", "Bond_Double"})
        self.assertEqual(self.read("target.json")["input_smiles"], "CC(O)C(F)=CC")
        search = self.read("input.json")["search"]
        self.assertEqual((search["iteration_limit"], search["time_limit"], search["max_transforms"]), (20, 15, 6))

    @unittest.skipUnless(HAS_RDKIT, "RDKit is needed for SMILES validation")
    def test_explicit_stereo_and_charge_are_preserved(self):
        target = predict_route.validate_target("C[C@@H](O)F")
        self.assertIn("@", target["canonical_isomeric_smiles"])
        self.assertEqual(target["warnings"], [])
        target = predict_route.validate_target("C[NH3+]")
        self.assertEqual(target["formal_charge"], 1)
        self.assertEqual(target["input_smiles"], "C[NH3+]")
        self.assertEqual(target["warnings"][0]["code"], "charged_target")

    @unittest.skipUnless(HAS_RDKIT, "RDKit is needed for SMILES validation")
    def test_unsupported_environment_stops_before_model_loading(self):
        self.assets.mkdir()
        for filename in predict_route.ASSET_FILES.values():
            (self.assets / filename).touch()
        self.out.mkdir()
        predict_route.write_json(self.out / "input.json", {"smiles": "CCO", "assets": str(self.assets)})
        with patch.object(predict_route, "version", return_value="0.0"), patch.object(predict_route, "run_search") as search:
            self.assertEqual(predict_route.worker_main(self.out), 1)
            search.assert_not_called()
        self.assertEqual(self.read("worker-result.json")["error"]["code"], "unsupported_model_api")

    @unittest.skipUnless(SMOKE_ASSETS, "Set ROUTE_TEST_ASSETS to run the optional local ONNX smoke test")
    def test_fresh_linezolid_smoke(self):
        self.assets = Path(SMOKE_ASSETS).resolve()
        process = self.run_cli("CC(=O)NC[C@H]1CN(C(=O)O1)C2=CC(=C(C=C2)N3CCOCC3)F",
                               "--name", "linezolid smoke", "--max-iterations", "20", "--search-seconds", "15")
        self.assertEqual(process.returncode, 0, (process.stderr, self.read("result.json")))
        result = self.read("result.json")
        self.assertEqual(result["status"], "completed")
        self.assertLessEqual(result["summary"]["iterations"], 20)
        self.assertLessEqual(result["summary"]["max_observed_transforms"], 6)
        self.assertEqual(self.read("effective.json")["root_in_stock_list"], [False])
        self.assertEqual(self.read("target.json")["inchi_key"], "TYZROVQLWOKYKF-ZDUSSCGKSA-N")
        self.assertEqual(set(self.read("assets.json")), set(predict_route.ASSET_FILES))
        self.assertTrue(self.read("tree.json")["tree"])
        self.assertIsInstance(self.read("routes.json"), list)
        self.assertEqual(self.read("statistics.json")["search_time"], self.read("search-stats.json")["time"])
