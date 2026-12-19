import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from scripts.predict_askcos import MODEL_ID, OUTPUT_ARTIFACTS
from scripts.predict_yield import MODEL, PINS, REVISION, SCALING, SCENARIO
from scripts.validate_evidence import validate_bundle


PROJECT = Path(__file__).resolve().parents[1]
SCRIPT = PROJECT / "scripts/merge_auxiliary.py"


def write(path, data):
    path.write_text(json.dumps(data), encoding="utf-8")


def read(path):
    return json.loads(path.read_bytes())


def digest(path):
    raw = path.read_bytes()
    return {"sha256": hashlib.sha256(raw).hexdigest(), "bytes": len(raw)}


class MergeTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.base = self.root / "base"
        self.askcos = self.root / "askcos"
        self.yields = self.root / "yield"
        for path in (self.base, self.askcos, self.yields, self.base / "raw", self.base / "raw/route"):
            path.mkdir()
        self.steps = [
            {"step_id": "a", "reactants": ["C", "C", "O"], "product": "CO",
             "reaction_smiles": "C.C.O>>CO", "depends_on": [],
             "condition_candidates": [{"rank": 1, "solvent1": "fixture"}]},
            {"step_id": "b", "reactants": ["CO"], "product": "COC", "reaction_smiles": "CO>>COC",
             "depends_on": ["a"], "condition_candidates": [{"rank": 1, "solvent1": "original"}]},
        ]
        self.inputs = [
            {"target": "fixture", "step_id": "a", "reaction_smiles": "O.C.C>>CO"},
            {"target": "fixture", "step_id": "b", "reaction_smiles": "CO>>COC"},
        ]
        source = self.base / "raw/route/routes.json"
        write(source, {"fixture": True})
        self.context = {
            "format": "solar-report-context", "schema_version": 1, "errors": [],
            "target": {"name": "fixture", "validated": {"canonical_isomeric_smiles": "COC"}},
            "selected_route": {"steps": self.steps},
            "condition_run": {"status": "mapped"},
            "raw_artifacts": {"route": {"routes.json": {"source": "raw/route/routes.json", **digest(source)}}},
            "evidence_bundle": {"status": "validated", "path": "evidence.json"},
        }
        self.base_evidence = {
            "schema_version": 1, "target": {"name": "fixture", "smiles": "COC"},
            "runs": [
                {"run_id": "route", "model": "fixture", "model_version": "1", "status": "success",
                 "source": "raw/route/routes.json", "sha256": digest(source)["sha256"]},
                {"run_id": "yield", "model": "unselected", "model_version": None, "status": "not_run",
                 "source": None, "sha256": None},
            ],
            "steps": [{**{key: step[key] for key in ("step_id", "reactants", "product")},
                       "reaction_class": "fixture"} for step in self.steps],
            "estimates": [], "failures": [],
        }
        write(self.base / "solar-context.json", self.context)
        write(self.base / "evidence.json", self.base_evidence)
        self.write_askcos()
        self.write_yield()

    def fingerprint_files(self, root, name):
        return {path.name: digest(path) for path in root.iterdir() if path.is_file() and path.name != name}

    def write_askcos(self, *, partial=False):
        for name in OUTPUT_ARTIFACTS:
            (self.askcos / name).write_bytes(b"")
        write(self.askcos / "input.json", self.inputs)
        d = digest(self.askcos / "input.json")
        details = {"checkpoint": MODEL_ID, "temperature_unit": "K", "amount_unit": "unverified"}
        write(self.askcos / "protocol.json", {**details, "input_bytes": d["bytes"], "input_sha256": d["sha256"]})
        write(self.askcos / "manifest.json", details)
        write(self.askcos / "asset-manifest.json", {"checkpoint": MODEL_ID})
        write(self.askcos / "input-audit.json", self.inputs)
        candidate = {"temperature": 300.25, "reactants": {"C": 1.2}, "reagents": {"O": 50},
                     "reagents_score": 0.1}
        rows = [dict(row, status="success", candidates=[candidate]) for row in self.inputs]
        if partial:
            rows[-1] = dict(self.inputs[-1], status="failed", error="fixture", traceback="fixture")
        write(self.askcos / "results.json", rows)
        worker = {"status": "partial" if partial else "completed", "input_count": 2, "processed_count": 2,
                  "successful_count": 1 if partial else 2}
        write(self.askcos / "worker-result.json", worker)
        write(self.askcos / "process.json",
              {**worker, "returncode": 1 if partial else 0,
               "artifacts": self.fingerprint_files(self.askcos, "process.json")})

    def write_yield(self):
        write(self.yields / "input.json", self.inputs)
        protocol = {
            "model": MODEL, "revision": REVISION, "scenario": SCENARIO, "normalization": SCALING,
            "checkpoint_files": {key: {"sha256": val} for key, val in PINS.items()},
            "inputs": self.inputs, "input": digest(self.yields / "input.json"),
        }
        write(self.yields / "protocol.json", protocol)
        z = 3.0
        value = 100 * (z * SCALING["label_sample_std_fraction"] + SCALING["label_mean_fraction"])
        rows = [dict(row, scenario_id=SCENARIO["id"], applicability="unknown", status="exploratory",
                     validated_yield_percent=None, diagnostic={"normalized_prediction": z,
                     "unclipped_model_percent": value, "outside_0_to_100": True}) for row in self.inputs]
        write(self.yields / "raw-predictions.json", rows)
        write(self.yields / "manifest.json",
              {"schema_version": 1, "status": "completed", "worker_return_code": 0, "input_rows": 2,
               "exploratory_rows": 2, "artifacts": self.fingerprint_files(self.yields, "manifest.json")})

    def bind_change(self, root, manifest_name, artifact_name, value):
        path = root / artifact_name
        write(path, value)
        manifest = read(root / manifest_name)
        manifest["artifacts"][artifact_name] = digest(path)
        write(root / manifest_name, manifest)

    def run_cli(self, output, *, expected=0, models=("askcos", "yield")):
        out = self.root / output
        model_paths = {"askcos": self.askcos, "yield": self.yields}
        flags = [item for model in models for item in (f"--{model}-run", str(model_paths[model]))]
        result = subprocess.run(
            [sys.executable, "-B", str(SCRIPT), "--context", str(self.base / "solar-context.json"),
             *flags, "--out", str(out)],
            capture_output=True, text=True, timeout=30,
        )
        self.assertEqual(result.returncode, expected, (result.stdout, result.stderr))
        return out

    def test_unsuccessful_attempts_require_matching_fingerprinted_inputs(self):
        for kind, directory, filename in (("yield", self.yields, "manifest.json"),
                                           ("askcos", self.askcos, "process.json")):
            for status in ("failed", "timeout"):
                with self.subTest(kind=kind, status=status):
                    write(directory / "input.json", self.inputs)
                    record = {"schema_version": 1, "status": status, "error": "fixture",
                              "artifacts": {"input.json": digest(directory / "input.json")}}
                    write(directory / filename, record)
                    matched = self.run_cli(f"{kind}-{status}-matched", models=(kind,))
                    context = read(matched / "solar-context.json")
                    self.assertEqual(context["auxiliary_runs"][kind]["status"], status)
                    self.assertEqual(context["errors"], [])
                    wrong = [dict(row, target="another-target") for row in self.inputs]
                    self.bind_change(directory, filename, "input.json", wrong)
                    rejected = self.run_cli(f"{kind}-{status}-wrong", models=(kind,), expected=1)
                    context = read(rejected / "solar-context.json")
                    self.assertEqual(context["auxiliary_runs"][kind]["status"], "rejected")
                    self.assertTrue(context["errors"])
                    self.assertTrue((rejected / f"raw/{kind}/input.json").is_file())
                    record["artifacts"] = {}
                    write(directory / filename, record)
                    missing = self.run_cli(f"{kind}-{status}-unbound", models=(kind,), expected=1)
                    self.assertIn("input", read(missing / "solar-context.json")["errors"][0]["message"].lower())

    def test_verified_merge_preserves_parrot_raw_input_and_null_yield(self):
        out = self.run_cli("merged")
        merged = read(out / "solar-context.json")
        first = merged["selected_route"]["steps"][0]
        self.assertEqual(first["condition_candidates"], self.steps[0]["condition_candidates"])
        candidate, = first["askcos_candidates"]
        self.assertEqual((candidate["temperature_k"], candidate["amount_unit"]), (300.25, "unknown"))
        self.assertAlmostEqual(candidate["temperature_c"], 27.10)
        self.assertEqual(candidate["reagents"], {"O": 50})
        self.assertEqual(first["yield_diagnostic"]["reaction_smiles"], "O.C.C>>CO")
        self.assertEqual(first["yield_diagnostic"]["input_match"], "component_string_sorted")
        self.assertGreater(first["yield_diagnostic"]["diagnostic"]["unclipped_model_percent"], 100)
        self.assertEqual(first["reaction_smiles"], "C.C.O>>CO")
        self.assertIsNone(first["yield_diagnostic"]["validated_yield_percent"])
        validate_bundle(out / "evidence.json")
        evidence = read(out / "evidence.json")
        self.assertEqual([row["value"] for row in evidence["estimates"] if row["quantity"] == "yield"],
                         [None, None])
        self.assertEqual([row["value"] for row in evidence["estimates"] if row["quantity"] == "temperature"],
                         [300.25, 300.25])
        self.assertEqual((out / "raw/merge-input/evidence.json").read_bytes(), (self.base / "evidence.json").read_bytes())
        self.assertEqual(read(self.base / "solar-context.json"), self.context)

    def test_partial_askcos_keeps_rows_as_diagnostics_without_temperature_estimates(self):
        self.write_askcos(partial=True)
        out = self.run_cli("partial")
        context = read(out / "solar-context.json")
        self.assertEqual(context["auxiliary_runs"]["askcos"]["status"], "partial")
        self.assertEqual([len(step["askcos_candidates"]) for step in context["selected_route"]["steps"]], [1, 0])
        evidence = read(out / "evidence.json")
        self.assertFalse(any(row["quantity"] == "temperature" for row in evidence["estimates"]))
        self.assertEqual(next(run for run in evidence["runs"] if run["run_id"] == "askcos")["status"], "failed")

    def test_tampering_is_preserved_but_rejected(self):
        file = self.askcos / "results.json"
        original = file.read_bytes()
        file.write_bytes(original.replace(b"300.25", b"301.25"))
        out = self.run_cli("tampered", expected=1)
        merged = read(out / "solar-context.json")
        self.assertEqual(merged["auxiliary_runs"]["askcos"]["status"], "rejected")
        self.assertIn("SHA-256 mismatch", merged["errors"][0]["message"])
        self.assertEqual((out / "raw/askcos/results.json").read_bytes(), file.read_bytes())
        self.assertNotIn("askcos_candidates", merged["selected_route"]["steps"][0])
        validate_bundle(out / "evidence.json")

    def test_yield_output_must_match_exact_submitted_reaction(self):
        rows = read(self.yields / "raw-predictions.json")
        rows[0]["reaction_smiles"] = "C.C.O>>CO"
        self.bind_change(self.yields, "manifest.json", "raw-predictions.json", rows)
        out = self.run_cli("bad-raw-order", expected=1)
        self.assertIn("exact reaction strings", read(out / "solar-context.json")["errors"][0]["message"])

    def test_component_multiplicity_and_preregistered_scenario_are_enforced(self):
        raw = self.inputs[0]["reaction_smiles"]
        self.inputs[0]["reaction_smiles"] = "O.C>>CO"
        self.write_askcos()
        self.inputs[0]["reaction_smiles"] = raw
        protocol = read(self.yields / "protocol.json")
        protocol["scenario"] = dict(SCENARIO, id="parrot-augmented")
        self.bind_change(self.yields, "manifest.json", "protocol.json", protocol)
        out = self.run_cli("bad-contracts", expected=1)
        errors = read(out / "solar-context.json")["errors"]
        self.assertIn("raw reaction mismatch", errors[0]["message"])
        self.assertIn("preregistered", errors[1]["message"])

    def test_corrupt_base_never_publishes_a_context(self):
        shutil.copyfile(self.base / "solar-context.json", self.base / "raw/route/routes.json")
        out = self.run_cli("bad-base", expected=1)
        self.assertTrue((out / "merge-error.json").is_file())
        self.assertFalse((out / "solar-context.json").exists())

    def test_model_paths_are_independently_optional(self):
        out = self.run_cli("snapshot-only", models=())
        self.assertEqual(read(out / "solar-context.json")["auxiliary_runs"], {})
        self.assertEqual(read(out / "evidence.json"), self.base_evidence)
        out = self.run_cli("askcos-only", models=("askcos",))
        self.assertEqual(set(read(out / "solar-context.json")["auxiliary_runs"]), {"askcos"})
        self.assertEqual(next(run for run in read(out / "evidence.json")["runs"]
                              if run["run_id"] == "yield")["status"], "not_run")
