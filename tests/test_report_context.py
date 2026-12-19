import csv
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from scripts.validate_evidence import validate_bundle


SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "build_report_context.py"
CONDITION_HEADER = ["rxn_smiles", "top-k", "catalyst1", "solvent1", "solvent2", "reagent1", "reagent2", "scores"]


def write_json(path, value):
    path.write_text(json.dumps(value), encoding="utf-8")


def fingerprint(path):
    content = path.read_bytes()
    return {"bytes": len(content), "sha256": hashlib.sha256(content).hexdigest()}


def molecule(smiles, *precursors, in_stock=None):
    if in_stock is None:
        in_stock = not precursors
    node = {"type": "mol", "smiles": smiles, "in_stock": in_stock}
    if precursors:
        node["children"] = [{
            "type": "reaction", "smiles": "source retro template",
            "metadata": {"policy_name": "uspto"}, "children": list(precursors),
        }]
    return node


class ReportContextTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.base = Path(directory.name)
        self.route = self.base / "route"
        self.condition = self.base / "condition"
        self.out = self.base / "out"
        self.route.mkdir()
        self.target = "COCN"
        self.root = molecule(self.target, molecule("CO", molecule("C"), molecule("O")),
                             molecule("CN", molecule("C"), molecule("N")))
        write_json(self.route / "input.json", {
            "name": "branched fixture", "smiles": self.target, "seed": 42,
            "search": {"iteration_limit": 12, "time_limit": 5, "max_transforms": 6},
            "external_timeout_seconds": 180,
        })

    def finalize(self, status="completed", **details):
        write_json(self.route / "result.json", {
            "schema_version": 1, "status": status, **details,
            "runner": {"bytes": 15, "sha256": "a" * 64},
            "input": fingerprint(self.route / "input.json"),
            "artifacts": {path.name: fingerprint(path) for path in self.route.iterdir()
                          if path.name != "result.json"},
        })

    def completed(self, routes=None):
        if routes is None:
            routes = [{"route": self.root, "is_solved": True}]
        write_json(self.route / "routes.json", routes)
        write_json(self.route / "target.json", {"canonical_isomeric_smiles": self.target, "warnings": []})
        write_json(self.route / "environment.json", {"packages": {"aizynthfinder": "4.4.1"}})
        write_json(self.route / "assets.json", {"expansion": {"sha256": "b" * 64}})
        write_json(self.route / "effective.json", {
            "selection": {"expansion": "uspto", "filter": "uspto", "stock": "zinc"},
            "search": {"iteration_limit": 12, "time_limit": 5, "max_transforms": 6},
        })
        self.finalize(summary={"tree_stock_solved_terminal_nodes": sum(r["is_solved"] for r in routes)})

    def run_cli(self, *args, out=None, expected=0):
        out = self.out if out is None else out
        process = subprocess.run(
            [sys.executable, "-B", str(SCRIPT), "--route-run", str(self.route), "--out", str(out), *args],
            capture_output=True, text=True, timeout=20,
        )
        self.assertEqual(process.returncode, expected, (process.stdout, process.stderr))
        return self.read(out / "solar-context.json")

    @staticmethod
    def read(path):
        return json.loads(path.read_bytes())

    def write_conditions(self, inputs, *, mismatch=False):
        self.condition.mkdir()
        # Reverse the CSV groups relative to the audit and the route.
        indices = {}
        audit = [
            dict(row, canonical_input=row["reaction_smiles"], token_length=9, max_seq_length=512,
                 status="ready", reason=None, unknown_tokens=[],
                 inference_index=indices.setdefault(row["reaction_smiles"], len(indices) + 1))
            for row in inputs
        ]
        audit[0]["reaction_smiles"] = "O.C>>CO"
        if mismatch:
            audit[0]["reaction_smiles"] = "O.O>>CO"
        write_json(self.condition / "input-audit.json", audit)
        write_json(self.condition / "input.json", [
            {key: row[key] for key in ("target", "step_id", "reaction_smiles")} for row in audit
        ])
        write_json(self.condition / "protocol.json", {
            "input_sha256": fingerprint(self.condition / "input.json")["sha256"], "max_wall_seconds": 240,
        })
        write_json(self.condition / "manifest.json", {"checkpoint_sha256": "c" * 64, "beam": {"0": 2}})
        with (self.condition / "conditions.csv").open("w", encoding="utf-8", newline="") as stream:
            writer = csv.writer(stream)
            writer.writerow(CONDITION_HEADER)
            for canonical, index in reversed(list(indices.items())):
                writer.writerow([canonical, "top-1", "", f"fixture-{index - 1}", "", "", "", "-0.1"])
                writer.writerow(["", "top-2", "", "", "", "", "", "-2.0"])
        self.complete_conditions()

    def complete_conditions(self, status="success", returncode=0):
        write_json(self.condition / "process.json", {
            "schema_version": 2, "status": status, "returncode": returncode,
            "artifacts": {path.name: fingerprint(path) for path in self.condition.iterdir()
                          if path.name != "process.json" and path.is_file()},
        })

    def test_three_reactions_at_depth_two_preserve_both_branches(self):
        self.completed()
        context = self.run_cli()
        selected = context["selected_route"]
        steps = selected["steps"]
        ids = [step["step_id"] for step in steps]
        self.assertEqual((selected["reaction_count"], selected["max_depth"]), (3, 2))
        self.assertEqual([step["depth"] for step in steps], [1, 1, 2])
        self.assertEqual([step["forward_order"] for step in steps], [1, 2, 3])
        self.assertEqual(len(set(ids)), 3)
        self.assertEqual(steps[-1]["depends_on"], ids[:2])
        self.assertEqual([precursor["producer_step_id"] for precursor in steps[-1]["precursors"]], ids[:2])
        self.assertEqual([leaf["smiles"] for leaf in selected["leaves"]], ["C", "O", "C", "N"])
        self.assertEqual([step["reaction_smiles"] for step in steps], ["C.O>>CO", "C.N>>CN", "CO.CN>>COCN"])
        self.assertEqual(self.read(self.out / "condition-input.json"), [
            {"target": "branched fixture", "step_id": step["step_id"], "reaction_smiles": step["reaction_smiles"]}
            for step in steps
        ])
        self.assertTrue(selected["stock_solved"])
        self.assertEqual(selected["experimental_feasibility"], "unverified")
        self.assertEqual(context["yield_run"], {"status": "not_run", "applicability": "unknown", "value": None})
        for step in steps:
            self.assertEqual([step[key] for key in ("temperature", "time", "yield")], [None, None, None])
        runtime = context["route_run"]
        self.assertEqual(runtime["runner"]["sha256"], "a" * 64)
        self.assertEqual(runtime["assets"]["expansion"]["sha256"], "b" * 64)
        self.assertEqual(runtime["environment"]["packages"]["aizynthfinder"], "4.4.1")
        self.assertEqual(runtime["effective"]["selection"]["stock"], "zinc")
        self.assertEqual(runtime["requested_search"]["iteration_limit"], 12)
        for name, artifact in context["raw_artifacts"]["route"].items():
            copy = self.out / artifact["source"]
            self.assertEqual(copy.read_bytes(), (self.route / name).read_bytes())
            self.assertEqual(fingerprint(copy)["sha256"], artifact["sha256"])
        with (self.out / "route-steps.csv").open(newline="", encoding="utf-8") as stream:
            rows = list(csv.DictReader(stream))
        self.assertEqual([row["step_id"] for row in rows], ids)
        self.assertEqual(json.loads(rows[-1]["depends_on"]), ids[:2])

    def test_failed_route_still_writes_context_without_exporting_partial_files(self):
        for code in ("invalid_smiles", "missing_assets", "hard_timeout"):
            with self.subTest(code=code):
                # Even if a worker exported a file before failing, it cannot become selected evidence.
                write_json(self.route / "routes.json", [{"route": self.root, "is_solved": True}])
                status = "timeout" if code == "hard_timeout" else "failed"
                self.finalize(status, error={"code": code, "message": "fixture failure"})
                out = self.base / code
                context = self.run_cli(out=out)
                self.assertIsNone(context["selected_route"])
                self.assertEqual(context["route_status"], "run_" + status)
                self.assertEqual(context["route_run"]["error"]["code"], code)
                self.assertEqual(self.read(out / "condition-input.json"), [])

    def test_no_exported_route_and_real_unsolved_candidate_are_distinct(self):
        self.completed([])
        context = self.run_cli()
        self.assertEqual(context["route_status"], "no_routes")
        self.assertIsNone(context["selected_route"])
        self.assertEqual(context["exported_stock_solved_route_count"], 0)
        unsolved = molecule(self.target, molecule("CO", in_stock=False), molecule("CN"))
        self.completed([{"route": unsolved, "is_solved": False}])
        context = self.run_cli(out=self.base / "partial")
        self.assertEqual(context["route_status"], "stock_unsolved")
        self.assertFalse(context["selected_route"]["stock_solved"])
        self.assertEqual(context["exported_stock_solved_route_count"], 0)

    def test_explicit_route_index_and_invalid_selection(self):
        route = {"route": self.root, "is_solved": True}
        self.completed([route, route])
        picked = self.run_cli("--route-index", "1")
        self.assertEqual(picked["selected_route"]["route_index"], 1)
        self.assertTrue(all(step["step_id"].startswith("route-1.") for step in picked["selected_route"]["steps"]))
        invalid = self.run_cli("--route-index", "2", out=self.base / "invalid", expected=1)
        self.assertIsNone(invalid["selected_route"])
        self.assertIn("out of range", invalid["errors"][0]["message"])

    def test_selected_product_accepts_equivalent_stereochemical_notation(self):
        self.target = "C[C@H](O)C(=O)O"
        write_json(self.route / "input.json", {"name": "lactic acid", "smiles": self.target})
        equivalent = "O=C(O)[C@@H](O)C"
        self.completed([{"route": molecule(equivalent, molecule("CCO")), "is_solved": True}])

        context = self.run_cli()

        self.assertEqual(context["route_status"], "stock_solved")
        self.assertEqual(context["selected_route"]["steps"][-1]["product"], equivalent)
        self.assertEqual(self.read(self.out / "condition-input.json")[0]["reaction_smiles"],
                         f"CCO>>{equivalent}")
        validate_bundle(self.out / "evidence.json")

    def test_selected_product_rejects_opposite_enantiomer_despite_valid_fingerprints(self):
        self.target = "C[C@H](O)C(=O)O"
        write_json(self.route / "input.json", {"name": "lactic acid", "smiles": self.target})
        opposite = "C[C@@H](O)C(=O)O"
        self.completed([{"route": molecule(opposite, molecule("CCO")), "is_solved": True}])

        context = self.run_cli(expected=1)

        self.assertEqual(context["route_status"], "invalid_route_artifacts")
        self.assertIsNone(context["selected_route"])
        self.assertIn("final product does not match the validated target structure",
                      context["errors"][0]["message"])
        self.assertEqual(self.read(self.out / "condition-input.json"), [])
        self.assertFalse((self.out / "evidence.json").exists())
        self.assertEqual(fingerprint(self.out / "raw" / "route" / "routes.json"),
                         fingerprint(self.route / "routes.json"))

    def test_conditions_use_identity_and_group_header_with_component_string_matching(self):
        self.completed()
        self.run_cli()
        self.write_conditions(self.read(self.out / "condition-input.json"))
        context = self.run_cli("--condition-run", str(self.condition), out=self.base / "enriched")
        self.assertEqual(context["condition_run"]["status"], "mapped")
        self.assertEqual(context["condition_run"]["manifest"]["checkpoint_sha256"], "c" * 64)
        self.assertEqual(context["condition_run"]["protocol"]["max_wall_seconds"], 240)
        steps = context["selected_route"]["steps"]
        self.assertEqual([step["condition_input_audit"]["match"] for step in steps],
                         ["component_string_sorted", "exact", "exact"])
        self.assertEqual([step["condition_candidates"][0]["solvent1"] for step in steps],
                         ["fixture-0", "fixture-1", "fixture-2"])
        self.assertEqual([len(step["condition_candidates"]) for step in steps], [2, 2, 2])
        evidence = self.base / "enriched" / "evidence.json"
        validate_bundle(evidence)
        self.assertEqual(context["evidence_bundle"], {"status": "validated", "path": "evidence.json"})
        bundle = self.read(evidence)
        self.assertEqual([run["status"] for run in bundle["runs"]], ["success", "success", "not_run"])
        self.assertEqual(bundle["runs"][1]["source"], "raw/condition/conditions.csv")
        self.assertEqual([step["step_id"] for step in bundle["steps"]], [step["step_id"] for step in steps])
        self.assertEqual({entry["quantity"] for entry in bundle["estimates"]}, {"yield"})
        self.assertTrue(all(entry["value"] is None for entry in bundle["estimates"]))

    def test_repeated_canonical_maps_one_group_to_both_occurrences(self):
        precursors = self.root["children"][0]["children"]
        precursors[1] = precursors[0]
        self.completed()
        self.run_cli()
        self.write_conditions(self.read(self.out / "condition-input.json"))
        context = self.run_cli("--condition-run", str(self.condition), out=self.base / "repeated")
        left, right, final = context["selected_route"]["steps"]
        self.assertNotEqual(left["step_id"], right["step_id"])
        self.assertEqual(final["depends_on"], [left["step_id"], right["step_id"]])
        self.assertEqual([step["condition_input_audit"]["inference_index"]
                          for step in (left, right, final)], [1, 1, 2])
        self.assertEqual(left["condition_candidates"], right["condition_candidates"])
        self.assertNotEqual(left["condition_candidates"], final["condition_candidates"])

        audit_file = self.condition / "input-audit.json"
        audit = self.read(audit_file)
        audit[1]["inference_index"] = 2
        write_json(audit_file, audit)
        self.complete_conditions()
        rejected = self.run_cli("--condition-run", str(self.condition), out=self.base / "ambiguous", expected=1)
        self.assertIn("ambiguous canonical inference group", rejected["errors"][0]["message"])

    def test_mismatched_condition_raw_input_is_rejected_even_with_matching_csv_label(self):
        self.completed()
        self.run_cli()
        self.write_conditions(self.read(self.out / "condition-input.json"), mismatch=True)
        context = self.run_cli("--condition-run", str(self.condition), out=self.base / "rejected", expected=1)
        self.assertEqual(context["condition_run"]["status"], "rejected")
        self.assertIn("raw reaction mismatch", context["errors"][0]["message"])
        self.assertTrue(all(not step["condition_candidates"] for step in context["selected_route"]["steps"]))

    def test_condition_artifact_changes_are_rejected_with_raw_snapshot(self):
        self.completed()
        self.run_cli()
        self.write_conditions(self.read(self.out / "condition-input.json"))
        for name in ("input.json", "input-audit.json", "conditions.csv", "manifest.json", "protocol.json"):
            with self.subTest(name=name):
                path = self.condition / name
                original = path.read_bytes()
                changed = original + b" "
                path.write_bytes(changed)
                out = self.base / f"altered-{name}"
                context = self.run_cli("--condition-run", str(self.condition), out=out, expected=1)
                self.assertEqual(context["condition_run"]["status"], "rejected")
                self.assertIn(f"{name}: SHA-256 mismatch", context["errors"][0]["message"])
                self.assertTrue(all(not s["condition_candidates"] for s in context["selected_route"]["steps"]))
                self.assertEqual((out / "raw/condition" / name).read_bytes(), changed)
                self.assertFalse((out / "evidence.json").exists())
                path.write_bytes(original)

    def test_missing_or_legacy_completion_never_maps_candidates(self):
        self.completed()
        self.run_cli()
        self.write_conditions(self.read(self.out / "condition-input.json"))
        process = self.condition / "process.json"
        process.unlink()
        missing = self.run_cli("--condition-run", str(self.condition), out=self.base / "missing", expected=1)
        self.assertIn("process.json", missing["errors"][0]["message"])
        write_json(process, {"status": "success", "returncode": 0})
        legacy = self.run_cli("--condition-run", str(self.condition), out=self.base / "legacy", expected=1)
        self.assertIn("expected Parrot completion schema v2", legacy["errors"][0]["message"])
        self.complete_conditions()
        incomplete = self.read(process)
        del incomplete["artifacts"]["conditions.csv"]
        write_json(process, incomplete)
        result = self.run_cli("--condition-run", str(self.condition), out=self.base / "unbound", expected=1)
        self.assertIn("conditions.csv: missing from completion artifact fingerprints", result["errors"][0]["message"])

    def test_failed_condition_preserves_diagnostics_without_candidates(self):
        self.completed()
        self.run_cli()
        self.write_conditions(self.read(self.out / "condition-input.json"))
        log = self.condition / "stderr.log"
        log.write_bytes(b"fixture error")
        audit_file = self.condition / "input-audit.json"
        audit = self.read(audit_file)
        audit[0].update(status="rejected", reason="unknown_token", inference_index=None,
                        unknown_tokens=["[13CH2]"])
        write_json(audit_file, audit)
        self.complete_conditions("input_rejected", 3)
        output = self.base / "input-rejected"
        context = self.run_cli("--condition-run", str(self.condition), out=output)
        self.assertEqual(context["condition_run"]["status"], "input_rejected")
        self.assertTrue(all(not s["condition_candidates"] for s in context["selected_route"]["steps"]))
        self.assertEqual((output / "raw/condition/stderr.log").read_bytes(), log.read_bytes())
        validate_bundle(output / "evidence.json")
        self.assertEqual(self.read(output / "evidence.json")["runs"][1]["status"], "failed")

    def test_invalid_condition_input_survives_as_unlinked_diagnostic(self):
        self.completed()
        self.run_cli()
        self.condition.mkdir()
        raw = b"invalid JSON"
        (self.condition / "input.json").write_bytes(raw)
        self.complete_conditions("invalid_input", None)
        output = self.base / "invalid-condition"
        context = self.run_cli("--condition-run", str(self.condition), out=output)
        self.assertEqual(context["condition_run"]["status"], "invalid_input")
        self.assertEqual((output / "raw/condition/input.json").read_bytes(), raw)
        validate_bundle(output / "evidence.json")
        self.assertEqual([run["run_id"] for run in self.read(output / "evidence.json")["runs"]],
                         ["route", "yield"])

    def test_altered_raw_artifact_with_declared_fingerprint_fails(self):
        self.completed()
        raw = self.route / "routes.json"
        raw.write_bytes(raw.read_bytes() + b" ")
        context = self.run_cli(expected=1)
        self.assertIsNone(context["selected_route"])
        self.assertEqual(context["route_status"], "invalid_route_artifacts")
        self.assertIn("routes.json: SHA-256 mismatch", context["errors"][0]["message"])
        self.assertEqual((self.out / "raw" / "route" / "routes.json").read_bytes(), raw.read_bytes())
        self.assertEqual(self.read(self.out / "condition-input.json"), [])


if __name__ == "__main__":
    unittest.main()
