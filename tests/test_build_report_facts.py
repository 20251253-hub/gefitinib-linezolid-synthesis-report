import hashlib
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest


SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "build_report_facts.py"
CONTEXT = "context/solar-context.json"
EVIDENCE = "context/evidence.json"
FIGURES = "figures/manifest.json"
YIELD = "context/raw/yield/raw-predictions.json"
PARROT = "context/raw/condition/conditions.csv"
ASKCOS = "context/raw/askcos/results.json"
ANCESTOR = "context/raw/merge-input/evidence.json"


def digest(data):
    return hashlib.sha256(data).hexdigest()


class ReportFactsTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.folder = Path(directory.name)
        self.job = self.folder / "job"
        self.output = self.folder / "facts.json"
        self.files = {}
        self.write(PARROT, b"original Parrot candidate rows\n")
        self.write(ASKCOS, b"[]\n")
        self.write(ANCESTOR, b"{historical snapshot must not be parsed")
        for image in ("target.png", "branch.png", "finish.png"):
            self.write(f"figures/{image}", image.encode())

        inputs = [("left", "C.O>>CO", [], 1), ("root", "CO.N>>CON", ["left"], 2)]
        self.yields = [
            {"target": "sample", "step_id": step, "reaction_smiles": reaction,
             "status": "exploratory", "scenario_id": "route-reactants-and-products-only",
             "applicability": "unknown", "validated_yield_percent": None,
             "diagnostic": {"normalized_prediction": 0.1, "unclipped_model_percent": score,
                            "outside_0_to_100": False}}
            for (step, reaction, _, _), score in zip(inputs, (61.12, 39.05))
        ]
        self.yields[0]["reaction_smiles"] = "O.C>>CO"
        self.yields.reverse()
        self.write(YIELD, self.yields)
        parrot = [{"rank": rank, "beam_score": f"-{rank}.25", "catalyst1": None,
                   "solvent1": "CCO", "reagent1": "[Cu]I", "source_csv_line": rank + 1}
                  for rank in (4, 2, 1, 3)]
        askcos = [{"rank": 1, "reagents_score": 0.031, "reagents": {"CS(C)=O": 12.3},
                   "reactants": {"C": 1.0}, "amount_unit": "unknown", "temperature_k": 345.0,
                   "source_locator": "#/0/candidates/0"}]
        evidence_steps = []
        steps = []
        figure_steps = []
        for (step_id, reaction, dependencies, order), image in zip(inputs, ("branch.png", "finish.png")):
            reactants, product = reaction.split(">>")
            layout = {"step_id": step_id, "depends_on": dependencies, "forward_order": order}
            figure_steps.append({**layout, "image": image})
            evidence_step = {"step_id": step_id, "reactants": reactants.split("."), "product": product,
                             "reaction_class": "fixture-label"}
            evidence_steps.append(evidence_step)
            index = 2 - order
            diagnostic = {**self.yields[index], "source_locator": f"#/{index}",
                          "input_match": "component_string_sorted" if order == 1 else "exact"}
            steps.append({**layout, **evidence_step, "depth": order, "reaction_smiles": reaction,
                          "condition_candidates": parrot, "askcos_candidates": askcos if order == 1 else [],
                          "yield_diagnostic": diagnostic})
        self.context = {
            "target": {"name": "sample", "validated": {"canonical_isomeric_smiles": "CON",
                                                       "inchi_key": "sample-key"}},
            "route_run": {"status": "completed"}, "route_status": "stock_solved",
            "selected_route": {"steps": steps}, "condition_run": {"status": "mapped",
                                                                 "process": {"status": "success"}},
            "auxiliary_runs": {"askcos": {"status": "partial"}},
            "yield_run": {"status": "completed"}, "errors": [],
        }
        self.evidence = {
            "target": {"name": "sample", "smiles": "CON"},
            "runs": [self.run_entry("conditions", PARROT, "success"),
                     self.run_entry("askcos", ASKCOS, "failed"),
                     self.run_entry("yield", YIELD, "unsupported")],
            "steps": evidence_steps,
            "failures": [{"run_id": "askcos", "step_id": "root", "message": "No candidates"}],
        }
        self.figures = {
            "target": {"image": "target.png", "inchikey": "sample-key"},
            "steps": figure_steps,
            "outputs": {name[8:]: record["sha256"] for name, record in self.files.items()
                        if name.startswith("figures/")},
        }
        self.write_inputs()

    def run_entry(self, run_id, path, status):
        return {"run_id": run_id, "model": run_id, "model_version": "1", "status": status,
                "source": path.removeprefix("context/"), "sha256": self.files[path]["sha256"]}

    def write(self, name, value):
        raw = value if isinstance(value, bytes) else json.dumps(value).encode()
        path = self.job / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(raw)
        self.files[name] = {"sha256": digest(raw), "bytes": len(raw)}

    def write_inputs(self):
        self.write(CONTEXT, self.context)
        self.write(EVIDENCE, self.evidence)
        self.figures["context_sha256"] = self.files[CONTEXT]["sha256"]
        self.write(FIGURES, self.figures)
        manifest = {"format": "solar-report-job", "schema_version": 1, "status": "prepared",
                    "context": CONTEXT, "evidence": EVIDENCE, "figure_manifest": FIGURES,
                    "job_mode": "report", "evidence_status": "validated", "files": self.files}
        (self.job / "job-manifest.json").write_text(json.dumps(manifest), encoding="utf-8")

    def write_diagnostic_inputs(self, *, has_figure=False):
        self.files = {}
        requested = {"algorithm": "mcts", "iteration_limit": 100, "exclude_target_from_stock": True}
        error = {"code": "invalid_smiles", "message": "Supply a nonempty SMILES for one molecule."}
        target = {"name": "invalid-control", "submitted_smiles": " invalid text ", "validated": None}
        self.write("context/raw/route/input.json",
                   {"name": target["name"], "smiles": target["submitted_smiles"], "search": requested})
        self.write("context/raw/route/result.json", {"status": "failed", "error": error})
        artifacts = {
            name: {"source": f"raw/route/{name}", **self.files[f"context/raw/route/{name}"]}
            for name in ("input.json", "result.json")
        }
        self.write(CONTEXT, {
            "target": target,
            "route_run": {"status": "failed", "stage": "input_validation", "return_code": 1,
                          "error": error, "requested_search": requested,
                          "effective": None, "environment": None},
            "route_status": "run_failed", "selected_route": None,
            "condition_run": {"status": "not_run"}, "yield_run": {"status": "not_run"},
            "evidence_bundle": {"status": "unavailable", "reason": "no validated target structure"},
            "errors": [], "raw_artifacts": {"route": artifacts},
        })
        self.write(FIGURES, {
            "context_sha256": self.files[CONTEXT]["sha256"],
            "target": {"image": "target.png"} if has_figure else None,
            "steps": [], "outputs": {},
        })
        manifest = {"format": "solar-report-job", "schema_version": 1, "status": "prepared",
                    "context": CONTEXT, "evidence": None, "figure_manifest": FIGURES,
                    "job_mode": "diagnostic_only", "evidence_status": "unavailable", "files": self.files}
        (self.job / "job-manifest.json").write_text(json.dumps(manifest), encoding="utf-8")

    def invoke(self, output=None, error=None):
        result = subprocess.run(
            [sys.executable, "-B", str(SCRIPT), "--job", str(self.job),
             "--out", str(output or self.output)], capture_output=True, text=True, check=False,
        )
        self.assertEqual(result.returncode, 1 if error else 0, result.stderr)
        if error:
            self.assertIn(error, result.stderr)
        return result

    def test_unnamed_target_uses_the_evidence_canonical_smiles_fallback(self):
        canonical = self.context["target"]["validated"]["canonical_isomeric_smiles"]
        self.evidence["target"]["name"] = canonical
        for row in self.yields:
            row["target"] = canonical
        for step in self.context["selected_route"]["steps"]:
            step["yield_diagnostic"]["target"] = canonical
        self.write(YIELD, self.yields)
        self.evidence["runs"][-1] = self.run_entry("yield", YIELD, "unsupported")
        for index, label in enumerate((None, "", "  ")):
            with self.subTest(label=label):
                self.context["target"]["name"] = label
                self.write_inputs()
                output = self.output.with_name(f"unnamed-{index}.json")
                self.invoke(output)
                self.assertEqual(json.loads(output.read_bytes())["target"]["name"], canonical)

    def test_current_facts_preserve_raw_order_figures_scores_and_statuses(self):
        self.invoke()
        facts = json.loads(self.output.read_bytes())
        self.assertEqual(facts["schema_version"], 1)
        self.assertEqual(facts["target"]["figure"], "figures/target.png")
        self.assertEqual(facts["run_statuses"]["yield"], "completed")
        self.assertEqual(facts["route_summary"]["reaction_count"], 2)
        self.assertEqual(facts["route_summary"]["max_depth"], 2)
        self.assertEqual(facts["runs"][-1]["status"], "unsupported")
        self.assertEqual(facts["failures"], self.evidence["failures"])
        self.assertNotIn(ANCESTOR, facts["sources"])
        self.assertEqual(facts["sources"][YIELD], self.files[YIELD])
        self.assertEqual(facts["sources"][PARROT], self.files[PARROT])
        self.assertEqual(facts["sources"]["figures/branch.png"], self.files["figures/branch.png"])
        left, root = facts["steps"]
        self.assertEqual((left["step_id"], left["figure"]), ("sample:left", "figures/branch.png"))
        self.assertEqual(root["depends_on"], ["sample:left"])
        self.assertEqual(left["reaction_smiles"], "C.O>>CO")
        self.assertEqual(left["yield"]["reaction_smiles"], "O.C>>CO")
        self.assertEqual(left["yield"]["source_locator"], "#/1")
        self.assertEqual(left["yield"]["diagnostic"]["unclipped_model_percent"], 61.12)
        self.assertEqual(left["yield"]["applicability"], "unknown")
        self.assertIsNone(left["yield"]["validated_yield_percent"])
        self.assertEqual(left["parrot"]["candidate_count"], 4)
        self.assertEqual(left["parrot"]["source"], PARROT)
        self.assertEqual([row["beam_score"] for row in left["parrot"]["top_three"]],
                         ["-1.25", "-2.25", "-3.25"])
        self.assertEqual(left["parrot"]["top_three"][0]["reagent1"], "[Cu]I")
        self.assertEqual(left["askcos"]["source"], ASKCOS)
        self.assertEqual(left["askcos"]["top_three"][0]["reagents"], {"CS(C)=O": 12.3})
        self.assertEqual(left["askcos"]["top_three"][0]["reagents_score"], 0.031)
        self.assertEqual(root["askcos"]["top_three"], [])
        repeat = self.folder / "repeat.json"
        self.invoke(output=repeat)
        self.assertEqual(self.output.read_bytes(), repeat.read_bytes())

    def test_checks_hash_before_parsing_or_writing_output(self):
        invalid = b"x" * self.files[EVIDENCE]["bytes"]
        (self.job / EVIDENCE).write_bytes(invalid)
        self.invoke(error="context/evidence.json: SHA-256 mismatch")
        self.assertFalse(self.output.exists())

    def test_askcos_display_omits_amounts_and_keeps_raw_candidates(self):
        step = self.context["selected_route"]["steps"][0]
        raw = {
            "rank": 2, "reagents_score": 0.001234567, "temperature_k": 272.995,
            "temperature_c": -0.15499999999997272, "amount_unit": "unknown",
            "reagents": {"CS(C)=O": 12.345678, "CCO": 9.876543},
            "reactants": {"C": 1.234567}, "source_locator": "#/0/candidates/1",
        }
        step["askcos_candidates"].insert(0, raw)
        self.write_inputs()
        source_context = (self.job / CONTEXT).read_bytes()
        raw_results = (self.job / ASKCOS).read_bytes()

        self.invoke()

        candidates = json.loads(self.output.read_bytes())["steps"][0]["askcos"]["top_three"]
        self.assertEqual([item["report_display"]["rank"] for item in candidates], [1, 2])
        self.assertEqual(candidates[0]["report_display"]["temperature_c"], 71.85)
        display = candidates[1].pop("report_display")
        self.assertEqual(display, {
            "rank": 2, "score": 0.001234567, "temperature_k": 273.0, "temperature_c": -0.16,
            "component_smiles": ["CS(C)=O", "CCO"], "source_locator": "#/0/candidates/1",
            "amounts_omitted_reason": "Raw amount units are unknown.", "roles_unassigned": True,
        })
        self.assertEqual(candidates[1], raw)
        self.assertEqual((self.job / CONTEXT).read_bytes(), source_context)
        self.assertEqual((self.job / ASKCOS).read_bytes(), raw_results)

    def test_branch_reaction_count_is_not_longest_depth(self):
        from scripts.build_report_facts import route_summary
        route = {"reaction_count": 3, "max_depth": 2, "steps": [
            {"step_id": "left", "depends_on": []},
            {"step_id": "right", "depends_on": []},
            {"step_id": "join", "depends_on": ["left", "right"]}]}
        summary = route_summary(route)
        self.assertEqual((summary["reaction_count"], summary["max_depth"]), (3, 2))
        route["reaction_count"] = 2
        with self.assertRaisesRegex(ValueError, "reaction_count differs"):
            route_summary(route)

    def test_route_summary_rejects_unknown_and_cyclic_dependencies(self):
        from scripts.build_report_facts import route_summary
        route = {"steps": [{"step_id": "a", "depends_on": ["missing"]}]}
        with self.assertRaisesRegex(ValueError, "Unknown"):
            route_summary(route)
        route["steps"][0]["depends_on"] = ["a"]
        with self.assertRaisesRegex(ValueError, "Cyclic"):
            route_summary(route)

    def test_checks_the_linked_candidate_file_hash(self):
        (self.job / PARROT).write_bytes(b"x" * self.files[PARROT]["bytes"])
        self.invoke(error=f"{PARROT}: SHA-256 mismatch")
        self.assertFalse(self.output.exists())

    def test_requires_current_raw_yield_even_if_history_is_declared(self):
        self.files.pop(YIELD)
        self.write_inputs()
        self.invoke(error=f"Missing declared job file: {YIELD}")
        self.assertFalse(self.output.exists())

    def test_diagnostic_job_preserves_input_failure_and_unexecuted_fields(self):
        self.write_diagnostic_inputs()
        self.invoke()
        facts = json.loads(self.output.read_bytes())
        self.assertEqual(facts["job_mode"], "diagnostic_only")
        self.assertIsNone(facts["evidence"])
        self.assertNotIn("runs", facts)
        self.assertEqual(facts["steps"], [])
        self.assertEqual(facts["target"], {"name": "invalid-control", "submitted_smiles": " invalid text ",
                                           "validated": None, "figure": None})
        self.assertEqual(facts["run_statuses"]["route"], "failed")
        self.assertEqual(facts["run_statuses"]["parrot_mapping"], "not_run")
        self.assertEqual(facts["run_statuses"]["yield"], "not_run")
        self.assertIsNone(facts["run_statuses"]["askcos"])
        route = facts["route_run"]
        self.assertEqual((route["stage"], route["return_code"]), ("input_validation", 1))
        self.assertEqual(route["error"]["code"], "invalid_smiles")
        self.assertEqual(route["requested_search"]["iteration_limit"], 100)
        self.assertIsNone(route["effective"])
        self.assertIsNone(route["environment"])
        self.assertEqual(facts["sources"]["context/raw/route/input.json"],
                         self.files["context/raw/route/input.json"])
        self.assertNotIn(YIELD, facts["sources"])

    def test_diagnostic_job_rejects_mapped_figure(self):
        self.write_diagnostic_inputs(has_figure=True)
        self.invoke(error="Diagnostic-only figure manifest must be empty")
        self.assertFalse(self.output.exists())

    def test_rejects_missing_or_duplicate_figure_step(self):
        self.figures["steps"].pop()
        self.write_inputs()
        self.invoke(error="Figure steps do not match")
        self.figures["steps"].append(self.figures["steps"][0])
        self.write_inputs()
        self.invoke(error="duplicate step ID")
        self.assertFalse(self.output.exists())

    def test_rejects_duplicate_current_yield_mapping(self):
        self.write(YIELD, [self.yields[0], self.yields[0]])
        self.write_inputs()
        self.invoke(error="duplicate step identity")
        self.assertFalse(self.output.exists())

    def test_rejects_stale_current_yield_diagnostic_even_when_manifest_matches(self):
        self.yields[0]["diagnostic"] = {"unclipped_model_percent": 99.0}
        self.write(YIELD, self.yields)
        self.evidence["runs"][-1] = self.run_entry("yield", YIELD, "unsupported")
        self.write_inputs()
        self.invoke(error="current yield row does not match the context diagnostic")
        self.assertFalse(self.output.exists())

    def test_rejects_an_ancestor_as_the_current_run_source(self):
        self.evidence["runs"][-1] = self.run_entry("yield", ANCESTOR, "not_run")
        self.write_inputs()
        self.invoke(error="expected a current raw evidence source")
        self.assertFalse(self.output.exists())

    def test_refuses_to_overwrite_existing_output(self):
        self.output.write_bytes(b"preserve")
        self.invoke(error="File exists")
        self.assertEqual(self.output.read_bytes(), b"preserve")


if __name__ == "__main__":
    unittest.main()
