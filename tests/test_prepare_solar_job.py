import hashlib
import json
import os
from pathlib import Path
from shutil import copytree
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from scripts import prepare_solar_job


SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "prepare_solar_job.py"


def write_json(path, data):
    path.write_text(json.dumps(data), encoding="utf-8")


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


class SolarJobTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.base = Path(directory.name)
        self.out = self.base / "job"
        self.project = self.base / "project"
        self.skill = self.project / "skills/synthesis-report/SKILL.md"
        self.skill.parent.mkdir(parents=True)
        self.skill.write_text("Read `../../references/report-export.md` and `../../references/models.md`.\n",
                              encoding="utf-8")
        guides = self.project / "references"
        guides.mkdir()
        (guides / "report-export.md").write_text("export grammar", encoding="utf-8")
        (guides / "models.md").write_text("model provenance", encoding="utf-8")
        (guides / "model-setup.md").write_text("[Verified assets](verified-assets.json)\n", encoding="utf-8")
        write_json(guides / "verified-assets.json", {"source": "fixture", "sha256": "0" * 64})
        (guides / "archive.zip").write_bytes(b"excluded")
        (guides / "environment-pins.txt").write_bytes(b"numpy==1.26.4\n")
        (guides / "nested").mkdir()
        write_json(guides / "nested/unrelated.json", {"excluded": True})
        self.context_path = self.base / "context" / "solar-context.json"
        self.raw = self.context_path.parent / "raw/route/result.json"
        self.raw.parent.mkdir(parents=True)
        self.raw.write_bytes(b'{"status":"completed"}\n')
        self.evidence_path = self.context_path.with_name("evidence.json")
        self.steps = [
            {"step_id": name, "forward_order": order, "depends_on": deps, "reactants": ["C"], "product": "CC"}
            for order, (name, deps) in enumerate([("left", []), ("right", []), ("root", ["left", "right"])], 1)
        ]
        self.context = {
            "format": "solar-report-context", "schema_version": 1, "errors": [],
            "target": {"validated": {"canonical_isomeric_smiles": "CC", "inchi_key": "fixture-key"}},
            "selected_route": {"steps": self.steps},
            "raw_artifacts": {"route": {"result.json": {
                "source": "raw/route/result.json", "sha256": digest(self.raw), "bytes": self.raw.stat().st_size,
            }}},
            "evidence_bundle": {"status": "validated", "path": "evidence.json"},
        }
        self.evidence = {
            "schema_version": 1, "target": {"name": "fixture", "smiles": "CC"},
            "runs": [{"run_id": "route", "model": "fixture", "model_version": "1", "status": "success",
                      "source": "raw/route/result.json", "sha256": digest(self.raw)}],
            "steps": [{"step_id": step["step_id"], "reactants": step["reactants"],
                       "product": step["product"], "reaction_class": "unclassified"} for step in self.steps],
            "estimates": [], "failures": [],
        }
        write_json(self.evidence_path, self.evidence)
        self.figures = self.base / "figures"
        self.figures.mkdir()
        self.images = ["step-01.png", "step-02.png", "step-03.png", "target.png", "target.sdf"]
        for name in self.images:
            (self.figures / name).write_bytes(name.encode())
        self.figure_manifest = {
            "target": {"image": "target.png", "sdf": "target.sdf", "inchikey": "fixture-key"},
            "steps": [dict(step, image=image) for step, image in zip(self.steps, self.images[:3])],
            "outputs": {name: digest(self.figures / name) for name in self.images},
        }
        self.write_inputs()

    def write_inputs(self):
        write_json(self.context_path, self.context)
        self.figure_manifest["context_sha256"] = digest(self.context_path)
        write_json(self.figures / "manifest.json", self.figure_manifest)

    def cli(self, *options, expected=0):
        process = subprocess.run(
            [sys.executable, "-B", str(SCRIPT), "--context", str(self.context_path),
             "--figures", str(self.figures), "--skill", str(self.skill), "--out", str(self.out), *options],
            capture_output=True, text=True, timeout=15,
        )
        self.assertEqual(process.returncode, expected, (process.stdout, process.stderr))
        return process

    def test_snapshot_preserves_references_and_every_file_hash(self):
        refs = []
        for index in range(2):
            note = self.base / f"source-{index}" / "research notes.md"
            note.parent.mkdir()
            note.write_text(f"evidence {index} [source](../raw/source.json)", encoding="utf-8")
            refs.append(note)
        research_raw = self.base / "raw" / "source.json"
        research_raw.parent.mkdir()
        research_raw.write_bytes(b"linked material outside the bundle inputs")
        self.cli("--reference", str(refs[0]), "--reference", str(refs[1]))
        manifest = json.loads((self.out / "job-manifest.json").read_bytes())
        self.assertEqual(manifest["status"], "prepared")
        self.assertEqual(manifest["requested_model"], "Solar Pro 4")
        self.assertEqual(manifest["max_pdf_pages"], 20)
        self.assertEqual(manifest["requested_output"], "report.md")
        self.assertEqual(manifest["evidence"], "context/evidence.json")
        self.assertEqual(manifest["evidence_status"], "validated")
        self.assertEqual(manifest["job_mode"], "report")
        self.assertEqual(manifest["research_local_links"], "unresolved")
        self.assertEqual(manifest["research_references"],
                         ["research/001/research notes.md", "research/002/research notes.md"])
        for name, fingerprint in manifest["files"].items():
            path = self.out / name
            self.assertEqual((digest(path), path.stat().st_size), (fingerprint["sha256"], fingerprint["bytes"]))
        actual = {path.relative_to(self.out).as_posix() for path in self.out.rglob("*") if path.is_file()}
        self.assertEqual(actual, set(manifest["files"]) | {"job-manifest.json"})
        copied_skill = self.out / manifest["skill"]
        self.assertEqual(copied_skill.read_bytes(), self.skill.read_bytes())
        self.assertTrue((copied_skill.parent / "../../references/models.md").is_file())
        setup = self.out / "references/model-setup.md"
        self.assertIn("(verified-assets.json)", setup.read_text(encoding="utf-8"))
        assets = setup.with_name("verified-assets.json")
        self.assertEqual(assets.read_bytes(), (self.project / "references/verified-assets.json").read_bytes())
        self.assertIn("references/verified-assets.json", manifest["files"])
        self.assertEqual((self.out / "references/environment-pins.txt").read_bytes(), b"numpy==1.26.4\n")
        self.assertIn("references/environment-pins.txt", manifest["files"])
        self.assertNotIn("references/archive.zip", actual)
        self.assertNotIn("references/nested/unrelated.json", actual)
        self.assertEqual((self.out / manifest["context"]).read_bytes(), self.context_path.read_bytes())
        self.assertEqual((self.out / manifest["evidence"]).read_bytes(), self.evidence_path.read_bytes())
        self.assertEqual((self.out / manifest["figure_manifest"]).read_bytes(),
                         (self.figures / "manifest.json").read_bytes())
        task = (self.out / "task.md").read_text(encoding="utf-8")
        self.assertNotIn("### Copy-ready standalone structure sections", task)
        for phrase in ("Keep missing yield values null", "out-of-domain", "20 pages", "UTF-8 Markdown",
                       "Read `context/evidence.json`", "marked unresolved"):
            self.assertIn(phrase, task)
        self.assertFalse(any(name.endswith("source.json") for name in actual))
        self.assertNotIn("진단 표시 자료", task)
        self.raw.write_bytes(b"changed original")
        self.assertEqual((self.out / "context/raw/route/result.json").read_bytes(), b'{"status":"completed"}\n')

    def selected_display(self):
        task = (self.out / "task.md").read_text(encoding="utf-8")
        marker = "### Declared selected-route display"
        return json.loads(task.split(marker, 1)[1].split("```json\n", 1)[1].split("\n```", 1)[0]), task

    def stage_display_source(self, run_id, category, filename, data, status):
        relative = f"raw/{category}/{filename}"
        raw = self.context_path.parent / relative
        raw.parent.mkdir(parents=True, exist_ok=True)
        raw.write_bytes(data)
        self.evidence["runs"].append({
            "run_id": run_id, "model": run_id, "model_version": "fixture", "status": status,
            "source": relative, "sha256": digest(raw),
        })
        return raw

    def test_selected_route_only_distinguishes_absent_yield_run_from_not_run(self):
        self.context["yield_run"] = {"status": "not_run", "applicability": "unknown"}
        self.write_inputs()
        self.cli()
        display, task = self.selected_display()
        self.assertEqual([row["step_id"] for row in display["steps"]], ["left", "right", "root"])
        self.assertIsNone(display["yield_protocol"])
        self.assertEqual(display["steps"][0]["structure"]["reactant_smiles"], self.steps[0]["reactants"])
        self.assertEqual(display["steps"][-1]["structure"]["depends_on"], ["left", "right"])
        self.assertIn("선행 단계: `left`, `right`.", task)
        self.assertTrue(all(row["conditions"] == {} and row["yield"] == {
            "execution_status": None, "raw_row_status": None, "evidence_status": None, "applicability": None,
            "validated_yield_percent": None,
        } for row in display["steps"]))
        self.assertNotIn("job-manifest.json", task.split("### Declared selected-route display", 1)[1])
        self.evidence["runs"].append({"run_id": "yield", "model": "Yield prediction (unselected model)",
                                      "model_version": None, "status": "not_run", "source": None, "sha256": None})
        write_json(self.evidence_path, self.evidence)
        self.out = self.base / "job-declared-not-run"
        self.cli()
        declared = self.selected_display()[0]["steps"][0]["yield"]
        self.assertEqual((declared["execution_status"], declared["evidence_status"], declared["applicability"]),
                         ("not_run", "not_run", "unknown"))
        self.assertNotIn("raw_diagnostic", declared)

    def test_raw_route_projects_copy_ready_structures_with_bound_sources(self):
        source = SCRIPT.parents[1] / "examples/enriched/core/gefitinib"
        prepare_solar_job.prepare(source / "context/solar-context.json", source / "figures",
                                  self.skill, [], self.out)
        job = json.loads((self.out / "job-manifest.json").read_bytes())
        context = json.loads((self.out / job["context"]).read_bytes())
        figures = json.loads((self.out / job["figure_manifest"]).read_bytes())
        display, task = self.selected_display()
        marker = "### Copy-ready standalone structure sections"
        self.assertEqual(task.count(marker), 1)
        instructions, block = task.split(marker, 1)[1].split("```markdown\n", 1)
        block = block.split("\n```", 1)[0]
        self.assertIn("combined root task", instructions)
        self.assertIn(context["target"]["validated"]["canonical_isomeric_smiles"], block)
        self.assertIn(context["target"]["validated"]["inchi_key"], block)
        self.assertIn(f"](figures/{figures['target']['image']})", block)
        self.assertIn("`figures/manifest.json` `/target/image`", block)
        self.assertIn("`context/solar-context.json` `/target/validated`, `/target`", block)
        self.assertIn("`figures/manifest.json` `/target/chiral_centers`", block)
        sections = block.split("\n### 단계 ")[1:]
        for index, (section, step, figure) in enumerate(zip(
                sections, context["selected_route"]["steps"], figures["steps"], strict=True)):
            with self.subTest(step=step["step_id"]):
                self.assertTrue(section.startswith(f"{step['forward_order']}\n"))
                self.assertIn(f"`{step['step_id']}`", section)
                self.assertIn(f"`{step['reaction_smiles']}`", section)
                for dependency in step["depends_on"]:
                    self.assertIn(f"`{dependency}`", section)
                self.assertIn(f"](figures/{figure['image']})", section)
                self.assertIn(f"`figures/manifest.json` `/steps/{index}/image`", section)
                self.assertIn(f"`context/solar-context.json` `/selected_route/steps/{index}`", section)
        self.assertEqual(display["yield_protocol"]["source"]["locators"]["normalization"], "/normalization")
        self.assertEqual(job["files"]["task.md"]["sha256"], digest(self.out / "task.md"))

    def test_selected_route_displays_partial_bound_conditions_and_raw_yield(self):
        self.stage_display_source("conditions", "condition", "conditions.csv",
                                  b"rxn_smiles,top-k,catalyst1,solvent1,solvent2,reagent1,reagent2,scores\n"
                                  b"C.O>>CC,top-1,,O,,,,-0.41\n", "success")
        self.steps[0]["reaction_smiles"] = "C.O>>CC"
        self.steps[0]["condition_input_audit"] = {"runner_canonical_input": "C.O>>CC"}
        audit = self.raw.parent.parent / "condition/input-audit.json"
        write_json(audit, [{"target": "fixture", "step_id": "left", "reaction_smiles": "O.C>>CC",
                            "canonical_input": "C.O>>CC", "status": "ready"}])
        self.context["raw_artifacts"]["condition"] = {"input-audit.json": {
            "source": "raw/condition/input-audit.json", "sha256": digest(audit), "bytes": audit.stat().st_size,
        }}
        self.steps[0]["condition_candidates"] = [{"rank": 1, "beam_score": "-0.41", "solvent1": "O", "source_csv_line": 2}]

        raw_candidates = [{"temperature": 261.015 + i, "reagents_score": -0.3 + i,
                           "reagents": {"CO": 987654.321}, "reactants": {"C": 123.456}} for i in range(4)]
        askcos_source = self.stage_display_source("askcos", "askcos", "results.json", json.dumps([
            {"target": "fixture", "step_id": "left", "status": "success", "candidates": raw_candidates},
            {"target": "fixture", "step_id": "right", "status": "no_candidates", "candidates": []},
        ]).encode(), "failed")
        self.context["auxiliary_runs"] = {"askcos": {"status": "partial"}}
        self.steps[0]["askcos_status"] = "success"
        self.steps[1]["askcos_status"] = "no_candidates"
        self.steps[0]["askcos_candidates"] = [
            {"rank": i + 1, "reagents_score": raw["reagents_score"], "temperature_k": raw["temperature"],
             "reagents": raw["reagents"], "source_locator": f"#/0/candidates/{i}"} for i, raw in reversed(list(enumerate(raw_candidates)))
        ]
        rows = [
            {"target": "fixture", "step_id": "left", "status": "exploratory", "applicability": "unknown",
             "validated_yield_percent": None, "diagnostic": {"normalized_prediction": -1.25, "unclipped_model_percent": 112.375}},
            {"target": "fixture", "step_id": "right", "status": "failed", "applicability": "unknown",
             "validated_yield_percent": None, "error": {"message": "fixture failure"}},
        ]
        self.stage_display_source("yield", "yield", "raw-predictions.json", json.dumps(rows).encode(), "unsupported")
        self.context["yield_run"] = {"status": "partial", "applicability": "unknown", "value": None}
        for i, row in enumerate(rows):
            self.steps[i]["yield_diagnostic"] = {**row, "source_locator": f"#/{i}", "input_match": "exact"}
        self.write_inputs()
        write_json(self.evidence_path, self.evidence)
        self.cli()
        display, task = self.selected_display()
        left, right, root = display["steps"]
        self.assertEqual(left["conditions"]["parrot"]["candidates"], [
            {"rank": 1, "score": "-0.41", "component_smiles": ["O"], "source_csv_line": 2},
        ])
        askcos = left["conditions"]["askcos"]["candidates"]
        self.assertEqual([row["rank"] for row in askcos], [1, 2, 3])
        self.assertEqual(askcos[0], {"rank": 1, "score": -0.3, "temperature_k": 261.02,
                                    "temperature_c": -12.14, "component_smiles": ["CO"], "source_locator": "#/0/candidates/0",
                                    "amounts_omitted_reason": "Raw amount units are unknown.", "roles_unassigned": True})
        self.assertNotIn("987654.321", task)
        self.assertNotIn("123.456", task)
        self.assertNotIn("fixture failure", task)
        self.assertEqual(left["yield"], {"execution_status": "partial", "raw_row_status": "exploratory",
                                        "evidence_status": "unsupported", "applicability": "unknown",
                                        "validated_yield_percent": None, "source": "context/raw/yield/raw-predictions.json",
                                        "source_locator": "#/0", "raw_diagnostic": {
                                            "normalized_prediction": -1.25, "unclipped_model_percent": 112.375}})
        self.assertEqual(right["yield"]["raw_row_status"], "failed")
        self.assertNotIn("raw_diagnostic", right["yield"])
        self.assertIsNone(root["yield"]["raw_row_status"])
        self.assertNotIn("raw_diagnostic", root["yield"])
        self.assertEqual(right["conditions"]["askcos"], {
            "source": "context/raw/askcos/results.json", "execution_status": "partial",
            "evidence_status": "failed", "raw_row_status": "no_candidates", "candidates": [],
        })
        self.assertEqual(right["conditions"]["parrot"]["candidates"], [])
        manifest = json.loads((self.out / "job-manifest.json").read_bytes())
        self.assertEqual(manifest["files"]["task.md"]["sha256"], digest(self.out / "task.md"))

        self.context["yield_run"]["status"] = "failed"
        self.write_inputs()
        self.out = self.base / "job-failed-execution"
        self.cli()
        failed = self.selected_display()[0]["steps"][0]["yield"]
        self.assertEqual(failed["execution_status"], "failed")
        self.assertEqual(failed["raw_row_status"], "exploratory")
        self.assertNotIn("raw_diagnostic", failed)

        self.out = self.base / "job-wrong-askcos-row"
        self.steps[0]["askcos_candidates"][-1]["source_locator"] = "#/1/candidates/0"
        self.write_inputs()
        error = self.cli(expected=1)
        self.assertIn("raw result locator does not match the selected step", error.stderr)
        self.assertFalse(self.out.exists())

        self.out = self.base / "job-bad-source-hash"
        askcos_source.write_bytes(b"changed")
        error = self.cli(expected=1)
        self.assertIn("SHA-256 mismatch", error.stderr)
        self.assertFalse(self.out.exists())

    def test_portable_selected_route_structure_and_yield_protocol(self):
        source = SCRIPT.parents[1] / "examples/enriched/core/gefitinib"
        context_dir, figures = self.base / "portable-context", self.base / "portable-figures"
        copytree(source / "context", context_dir)
        copytree(source / "figures", figures)
        context_path = context_dir / "solar-context.json"
        context = json.loads(context_path.read_bytes())
        figure_path = figures / "manifest.json"
        figure_manifest = json.loads(figure_path.read_bytes())
        protocol_path = context_dir / "raw/yield/protocol.json"
        protocol = json.loads(protocol_path.read_bytes())
        input_path = context_dir / "raw/yield/input.json"
        inputs = json.loads(input_path.read_bytes())
        raw_rows = json.loads((context_dir / "raw/yield/raw-predictions.json").read_bytes())

        def save_context():
            write_json(context_path, context)
            figure_manifest["context_sha256"] = digest(context_path)
            write_json(figure_path, figure_manifest)

        prepare_solar_job.prepare(context_path, figures, self.skill, [], self.out)
        display, task = self.selected_display()
        for index, ((row, step), figure) in enumerate(zip(
                zip(display["steps"], context["selected_route"]["steps"], strict=True),
                figure_manifest["steps"], strict=True)):
            structure = row["structure"]
            self.assertEqual(row["step_id"], step["step_id"])
            for field in ("forward_order", "depends_on"):
                self.assertEqual(structure[field], step[field])
            self.assertEqual(structure["reactant_smiles"], step["reactants"])
            self.assertEqual(structure["product_smiles"], step["product"])
            self.assertEqual(structure["source"], {
                "path": "context/solar-context.json", "locator": f"/selected_route/steps/{index}",
            })
            self.assertEqual(structure["figure"]["path"], "figures/" + figure["image"])
            self.assertEqual(structure["figure"]["source"], {
                "path": "figures/manifest.json", "locator": f"/steps/{index}/image",
            })
            self.assertIn(step["step_id"], structure["figure"]["caption"])
            projected_yield = row["yield"]
            self.assertEqual(projected_yield["submitted_input"], {
                "reaction_smiles": inputs[index]["reaction_smiles"],
                "scenario_id": protocol["scenario"]["id"],
                "source": {"path": "context/raw/yield/input.json", "locator": f"/{index}/reaction_smiles"},
                "protocol_source": {"path": "context/raw/yield/protocol.json",
                                    "locator": f"/inputs/{index}/reaction_smiles"},
            })
            self.assertEqual(inputs[index]["reaction_smiles"], raw_rows[index]["reaction_smiles"])
            self.assertIs(projected_yield["raw_diagnostic"]["unclipped_model_percent_outside_0_to_100"],
                          raw_rows[index]["diagnostic"]["outside_0_to_100"])
        self.assertLess(display["steps"][1]["yield"]["raw_diagnostic"]["normalized_prediction"], 0)
        self.assertFalse(display["steps"][1]["yield"]["raw_diagnostic"]["unclipped_model_percent_outside_0_to_100"])
        displayed = display["yield_protocol"]
        self.assertEqual(displayed["checkpoint_name"], protocol["model"])
        self.assertEqual(displayed["repository_revision"], protocol["revision"])
        for field in ("formula", "label_mean_fraction", "label_sample_std_fraction"):
            self.assertEqual(displayed["normalization"][field], protocol["normalization"][field])
        self.assertEqual(displayed["source"], {
            "path": "context/raw/yield/protocol.json",
            "locators": {"checkpoint_name": "/model", "repository_revision": "/revision",
                         "normalization": "/normalization"},
        })
        self.assertIn("standalone selected route", task)
        self.assertIn("combined job", task)
        self.assertIn("Parrot canonicalization is not a Yield-BERT order probe.", task)
        job = json.loads((self.out / "job-manifest.json").read_bytes())
        self.assertEqual(job["files"]["task.md"]["sha256"], digest(self.out / "task.md"))
        self.assertEqual(job["files"][displayed["source"]["path"]]["sha256"], digest(protocol_path))

        artifacts = context["raw_artifacts"]["yield"]
        protocol_record = artifacts.pop("protocol.json")
        self.out = self.base / "without-protocol"
        save_context()
        prepare_solar_job.prepare(context_path, figures, self.skill, [], self.out)
        missing, _ = self.selected_display()
        self.assertIsNone(missing["yield_protocol"])
        for old, new in zip(display["steps"], missing["steps"], strict=True):
            del old["yield"]["submitted_input"]
            self.assertEqual(new, old)

        self.out = self.base / "bad-protocol"
        protocol["normalization"]["formula"] = "100 * z"
        write_json(protocol_path, protocol)
        artifacts["protocol.json"] = dict(protocol_record, sha256=digest(protocol_path),
                                           bytes=protocol_path.stat().st_size)
        save_context()
        with self.assertRaisesRegex(ValueError, "Yield protocol completion fingerprint mismatch"):
            prepare_solar_job.prepare(context_path, figures, self.skill, [], self.out)
        self.assertFalse(self.out.exists())

    def test_yield_submission_must_match_completion_protocol_and_result(self):
        source = SCRIPT.parents[1] / "examples/enriched/core/gefitinib"
        for mutation, error in (
                ("input fingerprint", "Yield input completion fingerprint mismatch"),
                ("protocol input row", "Yield protocol inputs differ from submitted input rows"),
                ("result reaction order", "Yield submitted input does not match its raw result")):
            with self.subTest(mutation=mutation):
                root = self.base / mutation
                context_dir = root / "context"
                figures = root / "figures"
                copytree(source / "context", context_dir)
                copytree(source / "figures", figures)
                context_path = context_dir / "solar-context.json"
                context = json.loads(context_path.read_bytes())
                raw = context_dir / "raw/yield"
                inputs = json.loads((raw / "input.json").read_bytes())
                protocol = json.loads((raw / "protocol.json").read_bytes())
                completion = json.loads((raw / "manifest.json").read_bytes())

                def write_artifact(name, value):
                    path = raw / name
                    write_json(path, value)
                    fingerprint = {"sha256": digest(path), "bytes": path.stat().st_size}
                    context["raw_artifacts"]["yield"][name].update(fingerprint)
                    return fingerprint

                reactants, product = inputs[0]["reaction_smiles"].split(">>")
                reordered = ".".join(reversed(reactants.split("."))) + ">>" + product
                if mutation == "protocol input row":
                    protocol["inputs"][0]["reaction_smiles"] = reordered
                    completion["artifacts"]["protocol.json"] = write_artifact("protocol.json", protocol)
                else:
                    inputs[0]["reaction_smiles"] = reordered
                    changed = write_artifact("input.json", inputs)
                    if mutation == "result reaction order":
                        protocol["inputs"] = inputs
                        protocol["input"] = changed
                        completion["artifacts"]["input.json"] = changed
                        completion["artifacts"]["protocol.json"] = write_artifact("protocol.json", protocol)
                write_artifact("manifest.json", completion)
                write_json(context_path, context)
                figure_path = figures / "manifest.json"
                figure_manifest = json.loads(figure_path.read_bytes())
                figure_manifest["context_sha256"] = digest(context_path)
                write_json(figure_path, figure_manifest)

                out = root / "job"
                with self.assertRaisesRegex(ValueError, error):
                    prepare_solar_job.prepare(context_path, figures, self.skill, [], out)
                self.assertFalse(out.exists())

    def test_parrot_display_rejects_another_selected_steps_csv_group(self):
        source = SCRIPT.parents[1] / "examples/enriched/core/gefitinib"
        context_dir = self.base / "portable-context"
        figures = self.base / "portable-figures"
        copytree(source / "context", context_dir)
        copytree(source / "figures", figures)
        context_path = context_dir / "solar-context.json"
        figure_manifest_path = figures / "manifest.json"
        prepare_solar_job.prepare(context_path, figures, self.skill, [], self.out)
        display, _ = self.selected_display()
        first, second = display["steps"]
        self.assertEqual(first["conditions"]["parrot"]["candidates"][0]["source_csv_line"], 2)
        self.assertEqual(second["conditions"]["parrot"]["candidates"][0]["source_csv_line"], 17)

        context = json.loads(context_path.read_bytes())
        first, second = context["selected_route"]["steps"]
        for field in ("condition_candidates", "condition_input_audit"):
            first[field] = second[field]
        write_json(context_path, context)
        figures_manifest = json.loads(figure_manifest_path.read_bytes())
        figures_manifest["context_sha256"] = digest(context_path)
        write_json(figure_manifest_path, figures_manifest)
        self.out = self.base / "job-swapped-group"
        with self.assertRaisesRegex(ValueError, "Parrot:.*input audit"):
            prepare_solar_job.prepare(context_path, figures, self.skill, [], self.out)
        self.assertFalse(self.out.exists())

    def test_excludes_maintainer_iteration_history_from_writer_inputs(self):
        history = self.project / "references/reproduction-status.md"
        history.write_text("Prior draft review sentinel", encoding="utf-8")
        self.cli()
        manifest = json.loads((self.out / "job-manifest.json").read_bytes())
        self.assertNotIn("references/reproduction-status.md", manifest["files"])
        self.assertFalse((self.out / "references/reproduction-status.md").exists())
        self.assertEqual(history.read_text(encoding="utf-8"), "Prior draft review sentinel")

    def test_rejects_skill_requiring_maintainer_history(self):
        (self.project / "references/reproduction-status.md").write_text("Prior draft review", encoding="utf-8")
        with self.skill.open("a", encoding="utf-8") as stream:
            stream.write("\nRead ../../references/reproduction-status.md\n")
        result = self.cli(expected=1)
        self.assertIn("Maintainer-only references", result.stderr)
        self.assertFalse(self.out.exists())

    def test_rejects_job_root_maintainer_reference(self):
        (self.project / "references/reproduction-status.md").write_text("Prior draft review", encoding="utf-8")
        with self.skill.open("a", encoding="utf-8") as stream:
            stream.write("\nFrom the job root, read references/reproduction-status.md.\n")
        result = self.cli(expected=1)
        self.assertIn("Maintainer-only references", result.stderr)
        self.assertFalse(self.out.exists())

    def test_failed_prediction_still_prepares_job_with_empty_figures(self):
        self.context.update(target={"submitted_smiles": "invalid", "validated": None}, selected_route=None,
                            route_status="run_failed",
                            evidence_bundle={"status": "unavailable", "reason": "no validated target structure"})
        self.evidence_path.unlink()
        self.figure_manifest.update(target=None, steps=[], outputs={})
        self.write_inputs()
        self.cli()
        manifest = json.loads((self.out / "job-manifest.json").read_bytes())
        self.assertEqual((manifest["job_mode"], manifest["evidence_status"], manifest["evidence"]),
                         ("diagnostic_only", "unavailable", None))
        task = (self.out / "task.md").read_text(encoding="utf-8")
        self.assertIn("no validated target structure", task)
        self.assertNotIn("진단 표시 자료", task)
        self.assertNotIn("Read `context/evidence.json`", task)
        self.assertEqual(list((self.out / "figures").iterdir()), [self.out / "figures/manifest.json"])

    def prepare_target_only_fixture(self, route_run, route_status, *, count=None, downstream=(),
                                    image="target.png", label="submitted-label", search_stats=None):
        self.context.update(
            selected_route=None, route_run=route_run, route_status=route_status,
            exported_route_count=count, exported_stock_solved_route_count=count,
            condition_run={"status": "not_run"},
            yield_run={"status": "not_run", "applicability": "unknown", "value": None},
        )
        self.context["target"].update(name=label, submitted_smiles="CC")
        self.context["target"]["validated"].update(formula="C2H6", formal_charge=0)
        self.evidence["target"]["name"] = label
        result = dict(route_run)
        if search_stats is not None:
            raw_stats = self.raw.with_name("search-stats.json")
            write_json(raw_stats, search_stats)
            fingerprint = {"bytes": raw_stats.stat().st_size, "sha256": digest(raw_stats)}
            result["artifacts"] = {"search-stats.json": fingerprint}
            self.context["raw_artifacts"]["route"]["search-stats.json"] = {
                **fingerprint, "source": "raw/route/search-stats.json",
            }
        write_json(self.raw, result)
        self.context["raw_artifacts"]["route"]["result.json"].update(
            sha256=digest(self.raw), bytes=self.raw.stat().st_size)
        route = self.evidence["runs"][0]
        route.update(sha256=digest(self.raw), status="success" if route_run["status"] == "completed" else "failed")
        self.evidence.update(runs=[route, *downstream], steps=[])
        write_json(self.evidence_path, self.evidence)
        self.figure_manifest["steps"] = []
        (self.figures / image).write_bytes(b"fixture target image")
        self.figure_manifest["target"]["image"] = image
        self.figure_manifest["outputs"] = {
            name: digest(self.figures / name) for name in (image, "target.sdf")
        }
        self.write_inputs()
        self.cli()
        manifest = json.loads((self.out / "job-manifest.json").read_bytes())
        self.assertEqual((manifest["job_mode"], manifest["evidence_status"], manifest["evidence"]),
                         ("report", "validated", "context/evidence.json"))
        task_path = self.out / manifest["task"]
        self.assertEqual(manifest["files"]["task.md"],
                         {"sha256": digest(task_path), "bytes": task_path.stat().st_size})
        self.assertEqual(set(p.name for p in (self.out / "figures").iterdir()),
                         {"manifest.json", image, "target.sdf"})
        self.assertEqual((self.out / manifest["evidence"]).read_bytes(), self.evidence_path.read_bytes())
        return task_path.read_text(encoding="utf-8")

    def diagnostic_rows(self, task):
        block = task.split("### 진단 표시 자료\n", 1)[1].split("\n\nUse UTF-8", 1)[0]
        rows = {}
        for line in block.splitlines():
            if line.startswith("|"):
                label, value, source = (cell.strip() for cell in line.strip("|").split("|"))
                rows[label] = (value, source)
        self.assertEqual(rows.pop("항목"), ("기록", "출처"))
        self.assertEqual(rows.pop("---"), ("---", "---"))
        return rows

    def test_target_only_timeout_preserves_declared_models_and_unknown_search(self):
        downstream = [
            {"run_id": "conditions", "model": "Parrot", "model_version": None, "status": "not_run",
             "source": None, "sha256": None},
            {"run_id": "yield", "model": "Yield prediction (unselected model)", "model_version": None,
             "status": "not_run", "source": None, "sha256": None},
        ]
        task = self.prepare_target_only_fixture(
            {"status": "timeout", "stage": "worker", "error": {"code": "hard_timeout"},
             "started_at_utc": "2026-01-01T01:01:02+00:00", "finished_at_utc": "2026-01-01T01:02:15+00:00",
             "elapsed_seconds": 72.5, "external_timeout_seconds": 70, "seed": 11,
             "requested_search": {"algorithm": "mcts", "iteration_limit": 17, "time_limit": 12},
             "configuration": None, "effective": None},
            "run_timeout", downstream=downstream, image="target-alt.png",
            label="batch | A\nuntrusted \u0060text\u0060",
        )
        rows = self.diagnostic_rows(task)
        self.assertIn("Write a concise diagnostic for the recorded route outcome", task)
        self.assertIn("제출 표적 라벨: `\"batch \\u007c A\\nuntrusted \\u0060text\\u0060\"`", task)
        self.assertIn("제출 구조에서 계산한 값: 정규 이성질체 SMILES `CC`; InChIKey `fixture-key`; "
                      "분자식 `C2H6`; 형식 전하 0", task)
        self.assertIn("대상 그림: `figures/target-alt.png`; 그림 출처: `figures/manifest.json` `/target/image`", task)
        self.assertNotIn("\nuntrusted ", task)
        self.assertIn("실행 상태 `timeout`; 기록 단계 `worker`; 오류 코드 `hard_timeout`", rows["경로 실행 결과"][0])
        self.assertEqual(rows["경로 실행 시간"][0],
                         "시작 `2026-01-01T01:01:02+00:00`; 종료 `2026-01-01T01:02:15+00:00`; "
                         "감독 프로세스 경과 시간(초) 72.5")
        self.assertIn("반복 한계 17; 탐색 시간 한계(초) 12; 시드 11; 작업 프로세스 제한 시간(초) 70",
                      rows["요청 설정"][0])
        self.assertEqual(rows["탐색 관측"][0], "탐색 진입 미확인; 관측 반복 횟수 미기록; 탐색 경과 시간(초) 미기록")
        self.assertEqual(rows["저장 결과"][0], "선택 경로 저장 안 됨; 저장된 반응 단계 0개; "
                         "저장된 경로 수 미기록; 저장된 스톡 해결 경로 수 미기록")
        self.assertEqual(rows["`conditions` 실행"],
                         ("모델 `Parrot`; 상태 `not_run`", "`context/evidence.json` `/runs/1`"))
        self.assertEqual(rows["`yield` 실행"],
                         ("모델 `Yield prediction (unselected model)`; 상태 `not_run`; 적용성 `unknown`; 수율 값 `null`",
                          "`context/evidence.json` `/runs/2`; `context/solar-context.json` `/yield_run`"))
        self.assertNotIn("Yield-BERT", task)

    def test_target_only_completed_search_preserves_observed_values_and_zero_exports(self):
        task = self.prepare_target_only_fixture(
            {"status": "completed", "stage": "route_export", "elapsed_seconds": 70,
             "requested_search": {"iteration_limit": 19, "time_limit": 9},
             "summary": {"iterations": 0, "search_seconds": 3.75}},
            "no_routes", count=0,
        )
        rows = self.diagnostic_rows(task)
        self.assertIn("경로 결과 `no_routes`; 실행 상태 `completed`", rows["경로 실행 결과"][0])
        self.assertIn("감독 프로세스 경과 시간(초) 70", rows["경로 실행 시간"][0])
        self.assertIn("반복 한계 19; 탐색 시간 한계(초) 9", rows["요청 설정"][0])
        self.assertEqual(rows["탐색 관측"][0], "탐색 단계 기록 있음; 관측 반복 횟수 0; 탐색 경과 시간(초) 3.75")
        self.assertEqual(rows["저장 결과"][0], "선택 경로 저장 안 됨; 저장된 반응 단계 0개; "
                         "저장된 경로 수 0; 저장된 스톡 해결 경로 수 0")
        self.assertNotIn("`timeout`", task)
        self.assertNotIn("`conditions` 실행", rows)
        self.assertNotIn("`yield` 실행", rows)

    def test_target_only_failed_export_uses_fingerprint_bound_search_stats(self):
        task = self.prepare_target_only_fixture(
            {"status": "failed", "stage": "route_export", "elapsed_seconds": 25.0,
             "requested_search": {"iteration_limit": 19, "time_limit": 9}},
            "run_failed", search_stats={"iterations": 4, "time": 2.25},
        )
        rows = self.diagnostic_rows(task)
        self.assertEqual(rows["탐색 관측"][0], "탐색 단계 기록 있음; 관측 반복 횟수 4; 탐색 경과 시간(초) 2.25")
        self.assertTrue(rows["탐색 관측"][1].endswith("`context/raw/route/search-stats.json` `/iterations`, `/time`"))
        self.assertIn("감독 프로세스 경과 시간(초) 25.0", rows["경로 실행 시간"][0])
        self.assertIn("저장된 경로 수 미기록", rows["저장 결과"][0])

    def test_target_only_presearch_asset_failure_has_no_search(self):
        task = self.prepare_target_only_fixture(
            {"status": "failed", "stage": "asset_validation", "error": {"code": "missing_assets"}},
            "run_failed",
        )
        rows = self.diagnostic_rows(task)
        self.assertEqual(rows["탐색 관측"][0], "탐색 미실행; 관측 반복 횟수 미기록; 탐색 경과 시간(초) 미기록")
        self.assertIn("기록 단계 `asset_validation`; 오류 코드 `missing_assets`", rows["경로 실행 결과"][0])
        self.assertIn("`/route_status`", rows["경로 실행 결과"][1])
        self.assertNotIn("탐색 진입 미확인", task)

    def test_target_only_uses_alternative_and_absent_downstream_records(self):
        conditions = {"run_id": "conditions", "model": "Alternate | conditions", "model_version": "2026",
                      "status": "unsupported", "source": None, "sha256": None}
        named_yield = {"run_id": "yield", "model": "Named yield model", "model_version": None,
                       "status": "not_run", "source": None, "sha256": None}
        for runs, expected_yield in (([conditions], False), ([named_yield, conditions], True)):
            with self.subTest(expected_yield=expected_yield):
                self.out = self.base / ("job-named" if expected_yield else "job-absent")
                task = self.prepare_target_only_fixture({"status": "failed", "stage": "asset_validation"},
                                                        "run_failed", downstream=runs)
                rows = self.diagnostic_rows(task)
                loc = "/runs/2" if expected_yield else "/runs/1"
                self.assertEqual(rows["`conditions` 실행"],
                                 ("모델 `\"Alternate \\u007c conditions\"` `2026`; 상태 `unsupported`",
                                  f"`context/evidence.json` `{loc}`"))
                self.assertEqual("`yield` 실행" in rows, expected_yield)
                if expected_yield:
                    self.assertEqual(rows["`yield` 실행"],
                                     ("모델 `Named yield model`; 상태 `not_run`; 적용성 `unknown`; 수율 값 `null`",
                                      "`context/evidence.json` `/runs/1`; `context/solar-context.json` `/yield_run`"))
                for absent in ("Parrot", "ASKCOS", "Yield-BERT", "unselected model"):
                    self.assertNotIn(absent, task)


    def test_reference_root_rewrites_links_and_preserves_provenance(self):
        root = self.base / "work"
        notes = root / "notes"
        notes.mkdir(parents=True)
        raw = root / "raw"
        raw.mkdir()
        (raw / "data file.json").write_bytes(b'{"source": "fixture"}\r\n')
        (raw / "nested.csv").write_bytes(b"excluded,unless directly linked\n")
        supplied = notes / "other.md"
        supplied.write_text("[missing](../raw/missing.json)\n", encoding="utf-8")
        (notes / "unsupplied.md").write_text("[nested](../raw/nested.csv)\n", encoding="utf-8")
        note = notes / "start.md"
        original = (
            b'[data](../raw/data%20file.json#L12) [repeat](<../raw/data file.json#L13>)\r\n'
            b'[other](other.md#methods) [unsupplied](unsupplied.md)\r\n'
            b'[ref]: ../raw/data%20file.json#L14\r\n'
            b'[web](https://example.org/file.json#p1) [anchor](#heading)\r\n'
            b'`[code](../raw/nested.csv)`\r\n'
            b'<a href="../raw/nested.csv">unsupported</a>\r\n'
        )
        note.write_bytes(original)
        self.cli("--reference-root", str(root), "--reference", str(note), "--reference", str(supplied))
        manifest = json.loads((self.out / "job-manifest.json").read_bytes())
        self.assertEqual(manifest["research_local_links"], "partial")
        record = manifest["reference_records"][0]
        self.assertEqual(record["source"], "notes/start.md")
        self.assertEqual(record["original"], {"sha256": hashlib.sha256(original).hexdigest(), "bytes": len(original)})
        bundled = (self.out / record["bundle_path"]).read_bytes()
        self.assertEqual(record["bundled"], {"sha256": hashlib.sha256(bundled).hexdigest(), "bytes": len(bundled)})
        self.assertNotEqual(record["original"], record["bundled"])
        self.assertEqual(note.read_bytes(), original)
        self.assertIn(b"../linked/001/data%20file.json#L12", bundled)
        self.assertIn(b"<../linked/001/data%20file.json#L13>", bundled)
        self.assertIn(b"[ref]: ../linked/001/data%20file.json#L14\r\n", bundled)
        self.assertIn(b"../002/other.md#methods", bundled)
        self.assertIn(b"https://example.org/file.json#p1", bundled)
        self.assertIn(b"`[code](../raw/nested.csv)`", bundled)
        self.assertIn(b'<a href="../raw/nested.csv">', bundled)
        self.assertEqual({link.get("reason") for link in record["links"] if link["status"] == "unresolved"},
                         {"markdown_not_supplied", "unsupported_html_link"})
        self.assertEqual(list(path.name for path in (self.out / "research/linked/001").iterdir()), ["data file.json"])
        bundled_raw = self.out / "research/linked/001/data file.json"
        self.assertEqual(bundled_raw.read_bytes(), (raw / "data file.json").read_bytes())
        self.assertEqual(manifest["files"]["research/linked/001/data file.json"]["sha256"], digest(bundled_raw))
        self.assertNotIn("nested.csv", " ".join(manifest["files"]))

    def test_reference_root_excludes_disallowed_files_and_caps_distinct_linked_evidence(self):
        root = self.base / "work"
        root.mkdir()
        (root / "models").mkdir()
        (self.base / "outside.json").write_bytes(b"outside")
        for name, content in {
            "allowed.json": b"1234", "total.log": b"123", "large.csv": b"1234567",
            "doc.pdf": b"pdf", "run.exe": b"exe", "archive.zip": b"zip", "models/config.json": b"{}",
        }.items():
            (root / name).write_bytes(content)
        note = root / "note.md"
        note.write_text("\n".join(f"[{index}]({name})" for index, name in enumerate(
            ("allowed.json", "allowed.json#same", "total.log", "large.csv", "doc.pdf",
             "run.exe", "archive.zip", "models/config.json", "../outside.json", "file:///C:/skip.json")
        )), encoding="utf-8")
        self.out.mkdir()
        snapshot = prepare_solar_job.Snapshot(self.out)
        with patch.object(prepare_solar_job, "MAX_LINK_BYTES", 6), patch.object(prepare_solar_job, "MAX_LINK_TOTAL", 6):
            records = prepare_solar_job.ResearchSnapshot(snapshot, [note], root).copy()
        statuses = {link["original_url"]: link.get("reason") for link in records[0]["links"]}
        self.assertEqual(statuses, {
            "allowed.json": None, "allowed.json#same": None, "total.log": "total_size_limit",
            "large.csv": "file_size_limit", "doc.pdf": "unsupported_file_type", "run.exe": "unsupported_file_type",
            "archive.zip": "unsupported_file_type", "models/config.json": "excluded_model_path",
            "../outside.json": "outside_reference_root", "file:///C:/skip.json": "unsupported_local_path",
        })
        self.assertEqual(len([name for name in snapshot.files if name.startswith("research/linked/")]), 1)

    def test_validated_target_requires_evidence_and_passes_existing_validator(self):
        self.evidence_path.unlink()
        self.cli(expected=1)
        self.assertFalse(self.out.exists())
        self.evidence["runs"][0]["status"] = "wrong-status"
        write_json(self.evidence_path, self.evidence)
        self.assertIn("runs[0].status", self.cli(expected=1).stderr)
        self.context["evidence_bundle"] = {"status": "unavailable", "reason": "fixture"}
        self.write_inputs()
        self.assertIn("Validated-target jobs require validated evidence", self.cli(expected=1).stderr)

    def test_copies_only_additional_linked_raw_evidence_and_checks_context_identity(self):
        extra = self.raw.with_name("extra.json")
        extra.write_bytes(b"extra source")
        unrelated = self.raw.with_name("unrelated.json")
        unrelated.write_bytes(b"not declared")
        self.evidence["runs"].append(dict(self.evidence["runs"][0], run_id="extra",
                                         source="raw/route/extra.json", sha256=digest(extra)))
        write_json(self.evidence_path, self.evidence)
        self.cli()
        self.assertEqual((self.out / "context/raw/route/extra.json").read_bytes(), extra.read_bytes())
        self.assertFalse((self.out / "context/raw/route/unrelated.json").exists())
        self.out = self.base / "stale"
        self.evidence["steps"][0]["product"] = "CCC"
        write_json(self.evidence_path, self.evidence)
        self.assertIn("Evidence reaction steps do not match context", self.cli(expected=1).stderr)

    def test_changed_raw_evidence_or_figures_are_rejected(self):
        for path in (self.raw, self.figures / "step-01.png"):
            with self.subTest(path=path.name):
                original = path.read_bytes()
                path.write_bytes(original + b" ")
                process = self.cli(expected=1)
                self.assertIn("SHA-256 mismatch", process.stderr)
                self.assertFalse(self.out.exists())
                path.write_bytes(original)

    def test_figures_must_match_exact_context_and_step_layout(self):
        with self.context_path.open("ab") as stream:
            stream.write(b" ")
        self.assertIn("Figure manifest context SHA-256 mismatch", self.cli(expected=1).stderr)
        self.figure_manifest["steps"][-1]["depends_on"] = ["left"]
        self.write_inputs()
        self.assertIn("Figure steps do not match context step IDs and dependencies", self.cli(expected=1).stderr)
        self.assertFalse(self.out.exists())

    def test_path_traversal_and_unsafe_output_names_are_rejected(self):
        artifact = self.context["raw_artifacts"]["route"]["result.json"]
        for name in ("raw/../solar-context.json", "../secret.json", "raw/C:secret", "raw\\secret", "/secret"):
            with self.subTest(name=name):
                artifact["source"] = name
                self.write_inputs()
                self.assertIn("Unsafe relative path", self.cli(expected=1).stderr)
                self.assertFalse(self.out.exists())

    def test_directory_link_to_outside_figure_root_is_rejected(self):
        external = self.base / "outside"
        external.mkdir()
        image = external / "outside.png"
        image.write_bytes(b"outside")
        linked = self.figures / "linked"
        try:
            linked.symlink_to(external, target_is_directory=True)
        except OSError:
            if os.name != "nt":
                self.skipTest("The environment cannot create symbolic links")
            junction = subprocess.run(
                ["cmd.exe", "/d", "/c", "mklink", "/J", str(linked), str(external)],
                capture_output=True, timeout=10,
            )
            if junction.returncode:
                self.skipTest("The environment cannot create a directory link")
        self.figure_manifest["outputs"]["linked/outside.png"] = digest(image)
        self.write_inputs()
        self.assertIn("escapes its input directory", self.cli(expected=1).stderr)
        note = self.figures / "note.md"
        note.write_text("[outside](linked/outside.png)", encoding="utf-8")
        self.out.mkdir()
        snapshot = prepare_solar_job.Snapshot(self.out)
        records = prepare_solar_job.ResearchSnapshot(snapshot, [note], self.figures).copy()
        self.assertEqual(records[0]["links"][0]["reason"], "symlink_or_reparse_point")
        self.assertNotIn("research/linked/001/outside.png", snapshot.files)

    def test_legacy_context_and_rejected_evidence_cannot_be_packaged(self):
        self.context.pop("format")
        self.write_inputs()
        self.assertIn("Expected generic solar-report-context version 1", self.cli(expected=1).stderr)
        self.context.update(format="solar-report-context", errors=[{"source": "condition", "message": "mismatch"}])
        self.write_inputs()
        self.assertIn("Context has rejected evidence", self.cli(expected=1).stderr)
        self.assertFalse(self.out.exists())

    def test_existing_output_is_preserved(self):
        self.out.mkdir()
        sentinel = self.out / "sentinel.txt"
        sentinel.write_bytes(b"original")
        self.assertIn("Output directory already exists", self.cli(expected=1).stderr)
        self.assertEqual(list(self.out.iterdir()), [sentinel])
        self.assertEqual(sentinel.read_bytes(), b"original")


if __name__ == "__main__":
    unittest.main()
