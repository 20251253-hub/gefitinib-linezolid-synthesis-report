from copy import deepcopy
from hashlib import sha256
import json
import re
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from scripts.prepare_enriched_examples import (
    Binding, PROJECT, assemble, auxiliary_method_display, course_drafting_aid, current_yield_scope, figure_captions,
    project_selectivity_assessment, rebind_research,
    representative_selectivity_case, required_method_sources,
    write_research_sections,
)
from scripts.prepare_solar_job import Snapshot
from scripts.run_solar_writer import required_images
from scripts.verify_solar_inputs import verify
from scripts.check_report import condition_row_issues, harness_facts, harness_row_issues, literature_facts, literature_row_issues
from scripts.export_report import markdown_document, table_cells


class ResearchBindingTests(unittest.TestCase):
    def setUp(self):
        self.old = {"bytes": 40, "sha256": "a" * 64}
        self.new = {"bytes": 29, "sha256": "b" * 64}
        self.old_path = "targets/gefitinib/research/002/notes.md"
        self.new_path = "targets/gefitinib/research/literature/conditions.md"
        self.record = {"path": self.old_path, "sha256": self.old["sha256"], "locator": "line 19"}
        self.binding = Binding(self.new_path, self.old, self.new, False)

    def test_rebinds_nested_source_and_retires_a_displaced_locator(self):
        source = {"chemical_reference": {"condition_components": [{"sources": [self.record]}]}}
        linked = rebind_research(source, {self.old_path: self.binding}, {self.new_path: self.new})
        self.assertEqual(linked["chemical_reference"]["condition_components"][0]["sources"], [{
            "path": self.new_path, "sha256": self.new["sha256"], "original_source": self.record,
        }])
        self.assertEqual(source["chemical_reference"]["condition_components"][0]["sources"], [self.record])

    def test_keeps_a_reviewed_json_pointer_on_a_portable_core_source(self):
        path = "targets/linezolid/context/solar-context.json"
        record = {"path": path, "sha256": self.old["sha256"], "locator": "/selected_route/steps/0"}
        linked = rebind_research(record, {path: Binding(path, self.old, self.new, True)}, {path: self.new})
        self.assertEqual(linked, {**record, "sha256": self.new["sha256"], "original_source": record})

    def test_uses_only_explicit_locator_replacements_for_projected_sources(self):
        binding = Binding(self.new_path, self.old, self.new, False, {"line 19": "/source_lines_one_based/19"})
        linked = rebind_research(self.record, {self.old_path: binding}, {self.new_path: self.new})
        self.assertEqual(linked["locator"], "/source_lines_one_based/19")
        self.assertEqual(linked["original_source"]["locator"], "line 19")
        unmapped = rebind_research({**self.record, "locator": "line 20"},
                                   {self.old_path: binding}, {self.new_path: self.new})
        self.assertNotIn("locator", unmapped)

    def test_rejects_missing_changed_or_unreviewed_sources(self):
        with self.assertRaisesRegex(ValueError, "Unmapped research source"):
            rebind_research(self.record, {}, {})
        with self.assertRaisesRegex(ValueError, "published source is absent or changed"):
            rebind_research(self.record, {self.old_path: self.binding}, {self.new_path: self.old})
        with self.assertRaisesRegex(ValueError, "original source SHA-256 mismatch"):
            rebind_research({**self.record, "sha256": self.new["sha256"]},
                            {self.old_path: self.binding}, {self.new_path: self.new})

    def test_rebinds_exact_supplemental_image_without_changing_source_key(self):
        old = "targets/gefitinib/research/linked/023/electrophile.png"
        new = "targets/gefitinib/research/ds/electrophile.png"
        data = {"additional_analysis_figures": [{"image": old, "source": "ds_record"}]}
        result = rebind_research(data, {old: Binding(new, self.old, self.old, True)}, {new: self.old})
        self.assertEqual(result["additional_analysis_figures"], [{"image": new, "source": "ds_record"}])


class EnrichedExampleTests(unittest.TestCase):
    def assert_task_source_pin(self, task, manifest, path):
        pin = manifest["files"][path]
        self.assertIn(f"`{path}` (SHA-256 `{pin['sha256']}`; {pin['bytes']} bytes)", task)

    def assert_task_course_outline(self, out, manifest):
        sections = "report-facts/research-sections"
        def section(name):
            return json.loads((out / f"{sections}/{name}.json").read_bytes())[name]

        task = (out / "task.md").read_text(encoding="utf-8")
        aid = section("route_dependencies")["course_drafting_aid"]
        self.assert_task_source_pin(task, manifest, aid["source"]["path"])
        chemical = section("chemical_interpretation")
        display = section("structure_class_facts").get("course_sources_display", {})
        ordered = []
        for row in aid["rows"]:
            step = row["step"]
            source = chemical[step]["course_explanation"]
            locator = f"/chemical_interpretation/{step}/course_explanation"
            self.assertEqual(row["locator"], locator)
            self.assertEqual(row["evidence"], source)
            start = task.index(f"- **{step}** — `{locator}`")
            ordered.append(start)
            block = re.split(r"\n- \*\*|\n\n", task[start:], maxsplit=1)[0]
            for field in ("evidence_level", "electron_pair_movement", "formal_charge_scope", "limitations"):
                self.assertIn(source[field], block)
            for url in source["primary_urls"]:
                self.assertIn(url, block)
            if roles := source.get("experimental_roles"):
                if display.get("schema") == "course-sources-table-v2":
                    self.assertNotIn(roles, task)
                else:
                    self.assertIn(roles, block)
        self.assertEqual(ordered, sorted(ordered))

    def assert_task_scope_notes(self, out, manifest):
        path = "report-facts/research-sections/interpretation_scope.json"
        rows = json.loads((out / path).read_bytes())["interpretation_scope"]["rows"]
        task = (out / "task.md").read_text(encoding="utf-8")
        for row_id, start, end in (
            ("route_stock_scope", "Stock membership", "## Enriched evidence indexes"),
            ("historical_harness_scope", "For a declared harness comparison contract", "Use the declared required_method_sources"),
        ):
            nearby = task[task.index(start):task.index(end)]
            row = next(((i, row) for i, row in enumerate(rows) if row["id"] == row_id), None)
            if row is None:
                self.assertNotIn("/interpretation_scope/rows/", nearby)
                continue
            index, record = row
            self.assert_task_source_pin(nearby, manifest, path)
            self.assertIn(f"`/interpretation_scope/rows/{index}`", nearby)
            for cell in record["table_cells"][1:]:
                self.assertIn(cell, nearby)

    def test_yield_checkpoint_methods_row_binds_both_current_protocols(self):
        with TemporaryDirectory() as folder:
            out = Path(folder) / "enriched"
            manifest = json.loads(assemble(PROJECT / "examples/enriched", out).read_bytes())
            research = json.loads((out / "report-facts/research-facts.json").read_bytes())
            row = research["required_method_sources"]["yield_checkpoint_display"]
            checkpoint = "uspto_milligram_random_test_epochs_2_pretrained/checkpoint-30204-epoch-2"
            revision = "d9e6b87ce1b881978490d68bfc00021e3b48127a"
            self.assertEqual(row["table_cells"], [
                "Yield-BERT", f"체크포인트 디렉터리 {checkpoint} · 저장소 리비전 {revision}",
            ])
            paths = [f"targets/{target}/context/raw/yield/protocol.json" for target in ("gefitinib", "linezolid")]
            self.assertEqual(row["sources"], [{"path": path, "sha256": manifest["files"][path]["sha256"],
                                               "locators": ["/model", "/revision"]} for path in paths])
            task = (out / "task.md").read_text(encoding="utf-8")
            self.assertIn("required_method_sources.yield_checkpoint_display", task)
            self.assertIn("existing Yield-BERT methods row", task)

            path = paths[-1]
            original = (out / path).read_bytes()
            for field, replacement in (("model", "other/checkpoint"), ("revision", "0" * 40)):
                with self.subTest(field=field):
                    protocol = json.loads(original)
                    protocol[field] = replacement
                    raw = json.dumps(protocol).encode()
                    (out / path).write_bytes(raw)
                    inventory = {**manifest["files"], path: {"bytes": len(raw), "sha256": sha256(raw).hexdigest()}}
                    with self.assertRaisesRegex(ValueError, "linezolid: Yield-BERT checkpoint protocol mismatch"):
                        required_method_sources(out, research, manifest["writer_indexes"], inventory)
            (out / path).write_bytes(original)

            old = deepcopy(research)
            for model in old["chemical_reference"]["model_repositories"]:
                model.pop("checkpoint_identity", None)
            result = required_method_sources(out, old, manifest["writer_indexes"], manifest["files"])
            self.assertNotIn("yield_checkpoint_display", result)

    def test_no_auxiliary_display_without_recorded_tool_and_version(self):
        self.assertIsNone(auxiliary_method_display({}))
        self.assertIsNone(auxiliary_method_display({
            "epi": {"tool": "EPI Suite CLI", "version": None, "module": "mpbpvp"},
        }))

    def test_rejects_research_sections_that_exceed_raw_or_escaped_byte_limits(self):
        for value, error in (("a" * 20_000, "section exceeds size limit"),
                             ("\\" * 6_500, "section exceeds escaped Pi page limit")):
            with self.subTest(error=error), TemporaryDirectory() as folder:
                snapshot = Snapshot(Path(folder))
                with self.assertRaisesRegex(ValueError, error):
                    write_research_sections(snapshot, {"sample": {"value": value}})
                self.assertEqual(snapshot.files, {})

    def test_pretty_research_sections_reject_lines_at_the_opencode_limit(self):
        with TemporaryDirectory() as folder:
            snapshot = Snapshot(Path(folder))
            with self.assertRaisesRegex(ValueError, "OpenCode line limit"):
                write_research_sections(snapshot, {"sample": {"value": "\U0001f600" * 1_000}},
                                        section_format="pretty")
            self.assertEqual(snapshot.files, {})

    def test_pretty_chemical_interpretation_uses_lossless_multiline_fallback(self):
        record = {"chemical_interpretation": {"records": [{"value": "내용" * 25}] * 117}}
        with TemporaryDirectory() as folder:
            snapshot = Snapshot(Path(folder))
            [path] = write_research_sections(snapshot, record, section_format="pretty")
            raw = (snapshot.root / path).read_bytes()
            self.assertEqual(path, "report-facts/research-sections/chemical_interpretation.json")
            self.assertEqual(json.loads(raw), record)
            self.assertTrue(raw.startswith(b'{\n"chemical_interpretation":'))
            self.assertLess(len(raw), 20_000)

    def test_pretty_cli_preserves_decoded_sections_and_verified_bindings(self):
        with TemporaryDirectory() as folder:
            compact, pretty = (Path(folder) / name for name in ("compact", "pretty"))
            compact_manifest = json.loads(assemble(PROJECT / "examples/enriched", compact).read_bytes())
            result = subprocess.run(
                [sys.executable, "-B", "scripts/prepare_enriched_examples.py", "--section-format", "pretty",
                 "--out", str(pretty)], cwd=PROJECT, capture_output=True, text=True, timeout=90,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(verify(pretty)["status"], "verified")
            pretty_manifest = json.loads((pretty / "job-manifest.json").read_bytes())
            sections = compact_manifest["research_sections"]
            self.assertIn("report-facts/research-sections/supplementary_assessment.json", sections)
            self.assertEqual(pretty_manifest["research_sections"], sections)
            self.assertEqual((len(pretty_manifest["files"]), len(sections)), (223, 34))
            self.assertEqual(len(required_images(pretty, pretty_manifest, ())[0]), 7)
            self.assertEqual(len(required_images(pretty, pretty_manifest, (), include_all_supplements=True)[0]), 9)
            for out, manifest in ((compact, compact_manifest), (pretty, pretty_manifest)):
                self.assert_task_course_outline(out, manifest)
                self.assert_task_scope_notes(out, manifest)
            literature_table = compact_manifest["literature_table_source"]
            self.assertEqual((pretty / literature_table).read_bytes(), (compact / literature_table).read_bytes())

            def comparable_evidence(value, manifest):
                # New display references use the exact format-specific section fingerprints.
                def remove_pin(source):
                    self.assertEqual({"sha256": source.pop("sha256"), "bytes": source.pop("bytes")},
                                     manifest["files"][source["path"]])

                for section, names in (
                    ("structure_class_facts", ("course_sources_display",)),
                    ("yield_input_distinction", ("uspto_control_display", "drfp_control_display")),
                ):
                    for name in names:
                        for row in value.get(section, {}).get(name, {}).get("rows", []):
                            for source in row["sources"]:
                                remove_pin(source)
                route = value.get("route_dependencies", {})
                if aid := route.get("course_drafting_aid"):
                    remove_pin(aid["source"])
                for row in route.get("figure_captions", []):
                    for source in row["sources"]:
                        remove_pin(source)
                return value

            aggregate = "report-facts/research-facts.json"
            for path in [*sections, aggregate, "task.md", "report-facts/structure-features.json"]:
                with self.subTest(path=path):
                    raw = (pretty / path).read_bytes()
                    if path == aggregate:
                        self.assertEqual(comparable_evidence(json.loads(raw), pretty_manifest),
                                         comparable_evidence(json.loads((compact / path).read_bytes()), compact_manifest))
                        continue
                    self.assertLess(len(raw), 20_000)
                    text = raw.decode("utf-8")
                    self.assertTrue(all(len(line.encode("utf-16-le")) // 2 < 2_000 for line in text.split("\n")))
                    if path in sections or path == "task.md":
                        self.assertGreater(len(text.splitlines()), 1)
                        self.assertLessEqual(len(json.dumps(text, ensure_ascii=False).encode()), 24_064)
                    if path in sections:
                        self.assertEqual(comparable_evidence(json.loads(raw), pretty_manifest),
                                         comparable_evidence(json.loads((compact / path).read_bytes()), compact_manifest))
            for manifest in (compact_manifest, pretty_manifest):
                for path in (*sections, aggregate, "task.md"):
                    del manifest["files"][path]
            self.assertEqual(pretty_manifest, compact_manifest)

    def test_yield_scope_requires_matching_submitted_order_and_preserves_missing_range_flag(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            relative = Path("targets/gefitinib/context/raw/yield")
            destination = root / relative
            shutil.copytree(PROJECT / "examples/enriched/core/gefitinib/context/raw/yield", destination)
            docs = {path.stem: json.loads(path.read_bytes()) for path in destination.glob("*.json")}
            raw = docs["raw-predictions"]
            records = [{"target": "gefitinib", "step_id": f"gefitinib:{row['step_id']}", "report_step": f"G{i + 1}",
                        "yield_execution_status": "completed", "sources": {"raw_prediction": {"locator": f"#/{i}"}}}
                       for i, row in enumerate(raw)]

            def write(name):
                path = destination / f"{name}.json"
                path.write_bytes(json.dumps(docs[name]).encode())
                return {"bytes": path.stat().st_size, "sha256": sha256(path.read_bytes()).hexdigest()}

            def repin():
                pins = {f"{name}.json": write(name) for name in ("input", "raw-predictions")}
                docs["protocol"]["input"] = pins["input.json"]
                pins["protocol.json"] = write("protocol")
                docs["manifest"]["artifacts"].update(pins)
                pins["manifest.json"] = write("manifest")
                return {f"{relative.as_posix()}/{name}": pin for name, pin in pins.items()}

            display = current_yield_scope(root, repin(), records)
            self.assertIn("기록된 범위 이탈: 없음.", display["rows"][2]["table_cells"][1])
            raw[0]["diagnostic"].pop("outside_0_to_100")
            display = current_yield_scope(root, repin(), records)
            self.assertIn("범위 상태 미기록: G1", display["rows"][2]["table_cells"][1])
            left, product = raw[0]["reaction_smiles"].split(">>")
            changed = ".".join(reversed(left.split("."))) + ">>" + product
            self.assertNotEqual(changed, raw[0]["reaction_smiles"])
            docs["input"][0]["reaction_smiles"] = changed
            docs["protocol"]["inputs"][0]["reaction_smiles"] = changed
            with self.assertRaisesRegex(ValueError, "submitted input does not match the current raw result"):
                current_yield_scope(root, repin(), records)

    @unittest.skipUnless(shutil.which("node"), "Node.js is required to test actual Pi job_read pagination")
    def test_required_inputs_fit_a_single_pi_read_in_both_formats(self):
        with TemporaryDirectory() as folder:
            outputs = []
            for section_format in ("compact", "pretty"):
                out = Path(folder) / section_format
                assemble(PROJECT / "examples/enriched", out, section_format=section_format)
                outputs.append(str(out))
            result = subprocess.run(
                ["node", "--input-type=module", "-e", r"""
import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { maxReadLines } from './harnesses/pi/pagination.mjs';
import { limits, makePolicy } from './harnesses/pi/policy.mjs';

function verifyReaders(root, pretty) {
const manifestBytes = readFileSync(join(root, 'job-manifest.json'));
const manifest = JSON.parse(manifestBytes);
assert.equal(manifest.reading_contract, 'research-sections-v2');
const sections = new Set(manifest.research_sections);
assert.equal(manifest.literature_table_source, 'report-facts/literature-table-source.md');
const required = [...sections, manifest.literature_table_source, 'task.md', 'report-facts/structure-features.json'];
assert.equal(sections.size, manifest.research_sections.length);
assert.equal(new Set(required).size, required.length);
assert.ok(sections.has('report-facts/research-sections/literature_crosswalk.json'));
assert.ok(sections.has('report-facts/research-sections/supplementary_assessment.json'));
assert.ok(sections.has('report-facts/research-sections/required_method_sources.json'));
const policy = makePolicy({root, inputs: [
  {path: 'job-manifest.json', sha256: createHash('sha256').update(manifestBytes).digest('hex')},
  ...Object.entries(manifest.files).map(([path, info]) => ({path, sha256: info.sha256})),
]}, {env: {}, spawn: () => { throw Error('Unexpected subprocess'); }});
for (const path of required) {
  const read = (args) => {
    const output = policy.execute('job_read', {path, ...args});
    assert.ok(Buffer.byteLength(output) <= limits.output, path);
    return JSON.parse(output);
  };
  const fileText = readFileSync(join(root, path), 'utf8').replace(/\r\n/gu, '\n');
  // Pretty JSON may exceed Pi's default 200 lines without exceeding a single response.
  const first = read(pretty && sections.has(path) ? {limit: maxReadLines} : {});
  assert.equal(first.next, null, path);
  assert.equal(first.text, fileText, path);
  const small = read({limit: 10});
  if (fileText.split('\n').length <= 10) {
    assert.equal(small.next, null, path);
    assert.equal(small.text, fileText, path);
  } else {
    assert.deepEqual(small.next, {offset: 10, column: 0}, path);
    let cursor = small.next;
    while (cursor !== null) {
      const next = read({limit: 10, ...cursor}).next;
      if (next !== null) assert.ok(next.offset > cursor.offset, path);
      cursor = next;
    }
  }
}
}
const [compact, pretty] = process.argv.slice(1);
verifyReaders(compact, false);
verifyReaders(pretty, true);
""", *outputs], cwd=PROJECT, capture_output=True, text=True, timeout=30,
            )
            self.assertEqual(result.returncode, 0, result.stderr)

    def test_unsupported_prediction_form_keeps_the_v3_display_and_source_directed_task(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            examples = root / "examples"
            shutil.copytree(PROJECT / "examples/enriched", examples)
            research = examples / "research"
            template_path = research / "facts-template.json"
            manifest_path = research / "manifest.json"
            template = json.loads(template_path.read_bytes())
            manifest = json.loads(manifest_path.read_bytes())
            limits = template["target_physical_properties"]["interpretation_limits"]
            for name, form in (("missing", None), ("unsupported", "The estimated solid form is unspecified in this index.")):
                with self.subTest(form=form):
                    if form is None:
                        limits.pop("solid_form")
                    else:
                        limits["solid_form"] = form
                    raw = json.dumps(template, ensure_ascii=False).encode("utf-8")
                    pin = {"bytes": len(raw), "sha256": sha256(raw).hexdigest()}
                    template_path.write_bytes(raw)
                    manifest["artifacts"][template_path.name].update(pin)
                    manifest["source_map"]["report-facts/research-facts.json"]["published"] = pin
                    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
                    out = root / name
                    assemble(examples, out)
                    self.assertEqual(verify(out)["status"], "verified")
                    section = out / "report-facts/research-sections/target_physical_properties.json"
                    facts = json.loads(section.read_bytes())["target_physical_properties"]
                    display = facts["estimates_display"]
                    self.assertEqual(display["table_contract"], "target-epi-property-rows-v3")
                    self.assertEqual(len(display["verification_statements"]), 5)
                    self.assertEqual(facts["interpretation_limits"], limits)
                    task = (out / "task.md").read_text(encoding="utf-8")
                    self.assertEqual("interpretation_limits.solid_form" in task, form is not None)
                    self.assertNotIn("prediction_measurement_gap_cause", task)

    def test_course_roles_projection_preserves_source_changes_and_missing_role_fallback(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            examples = root / "examples"
            shutil.copytree(PROJECT / "examples/enriched", examples)
            research = examples / "research"
            template_path = research / "facts-template.json"
            manifest_path = research / "manifest.json"
            template = json.loads(template_path.read_bytes())
            manifest = json.loads(manifest_path.read_bytes())
            course = template["chemical_interpretation"]["L1"]["course_explanation"]
            changed = "Fixture explicitly documents different material roles."
            course.update(
                electron_pair_movement="Fixture movement: donor → acceptor; π pair returns.",
                formal_charge_scope="Fixture scope distinguishes +1, −1, and neutral states.",
                limitations="Fixture limitation: the experimental mechanism remains unresolved.",
                evidence_level="Fixture evidence: analogous substrate.",
                primary_urls=["https://example.com/course-source#page=3"],
            )
            scope_rows = template["interpretation_scope"]["rows"]
            reversed_scope = list(reversed(scope_rows))
            for row in reversed_scope:
                if row["id"] in ("route_stock_scope", "historical_harness_scope"):
                    row["table_cells"][1:] = [f"Fixture {row['id']}: recorded scope.", f"Fixture {row['id']}: limits."]
            for name, value in (("revised", changed), ("absent", None), ("partial", None)):
                with self.subTest(variant=name):
                    omitted = {"absent": "historical_harness_scope", "partial": "route_stock_scope"}.get(name)
                    template["interpretation_scope"]["rows"] = [row for row in reversed_scope if row["id"] != omitted]
                    if name == "partial":
                        template["chemical_interpretation"]["L1"].pop("course_explanation")
                    elif value is None:
                        course.pop("experimental_roles")
                    else:
                        course["experimental_roles"] = value
                    raw = json.dumps(template, ensure_ascii=False).encode("utf-8")
                    pin = {"bytes": len(raw), "sha256": sha256(raw).hexdigest()}
                    template_path.write_bytes(raw)
                    manifest["artifacts"][template_path.name].update(pin)
                    manifest["source_map"]["report-facts/research-facts.json"]["published"] = pin
                    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
                    out = root / name
                    job_manifest = json.loads(assemble(examples, out).read_bytes())
                    self.assertEqual(verify(out)["status"], "verified")
                    path = "report-facts/research-sections/chemical_interpretation.json"
                    section = out / "report-facts/research-sections/structure_class_facts.json"
                    structure = json.loads(section.read_bytes())["structure_class_facts"]
                    task = (out / "task.md").read_text(encoding="utf-8")
                    table_cue = "Give experimental roles only in the declared course sources table."
                    self.assertEqual(table_cue in task, value is not None)
                    self.assert_task_course_outline(out, job_manifest)
                    self.assert_task_scope_notes(out, job_manifest)
                    if name == "partial":
                        self.assertNotIn("course_sources_display", structure)
                        self.assertNotIn("`/chemical_interpretation/L1/course_explanation`", task)
                        self.assertNotIn(course["electron_pair_movement"], task)
                        continue
                    display = structure["course_sources_display"]
                    row = next(item for item in display["rows"] if item["id"] == "L1")
                    if value is None:
                        self.assertEqual(display["schema"], "course-sources-table-v1")
                        self.assertEqual(len(row["table_cells"]), 3)
                    else:
                        self.assertEqual(display["schema"], "course-sources-table-v2")
                        self.assertEqual(row["table_cells"][3], value)
                        binding, = row["sources"]
                        self.assertEqual(binding["path"], path)
                        self.assertEqual({k: binding[k] for k in ("bytes", "sha256")}, job_manifest["files"][path])
                        self.assertIn("/chemical_interpretation/L1/course_explanation/experimental_roles",
                                      binding["locator"].split(", "))

    def test_relocated_pack_emits_declared_outcomes_from_the_bound_crosswalk(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            examples = root / "relocated examples"
            shutil.copytree(PROJECT / "examples/enriched", examples)
            template_file = examples / "research/facts-template.json"
            template = json.loads(template_file.read_bytes())
            template.pop("interpretation_scope", None)
            for step in ("G1", "G2", "L1", "L2", "L3"):
                template["chemical_interpretation"][step].pop("course_explanation")
            template["approach_geometry"].pop("independent_distance_probe")
            limits = template["target_physical_properties"]["interpretation_limits"]
            limits["prediction_measurement_gap_cause"]["scope"] = "gefitinib only"
            declared = [f"Fixture outcome {index}" for index in range(1, 11)]
            for row, outcome in zip(template["literature_crosswalk"], declared, strict=True):
                row.update(outcome_cell_contract="literal-outcomes-v1", outcome_cell=outcome)
            raw_match = "Fixture analogue | distinct substrate.\nKeep the original caveat."
            template["literature_crosswalk"][0]["match"] = raw_match
            raw = json.dumps(template, ensure_ascii=False).encode("utf-8")
            template_file.write_bytes(raw)
            fingerprint = {"bytes": len(raw), "sha256": sha256(raw).hexdigest()}
            pack_manifest = examples / "research/manifest.json"
            inventory = json.loads(pack_manifest.read_bytes())
            inventory["artifacts"][template_file.name].update(fingerprint)
            inventory["source_map"]["report-facts/research-facts.json"]["published"] = fingerprint
            pack_manifest.write_text(json.dumps(inventory), encoding="utf-8")

            out = root / "verified output"
            manifest = json.loads(assemble(examples, out).read_bytes())
            self.assertEqual(verify(out)["status"], "verified")
            section = "report-facts/research-sections/literature_crosswalk.json"
            self.assertIn(section, manifest["research_sections"])
            aggregate = json.loads((out / "report-facts/research-facts.json").read_bytes())["literature_crosswalk"]
            self.assertEqual(json.loads((out / section).read_bytes())["literature_crosswalk"], aggregate)
            lines = (out / manifest["literature_table_source"]).read_text(encoding="utf-8").splitlines()
            self.assertEqual(aggregate[0]["match"], raw_match)
            self.assertNotIn("Fixture analogue", "\n".join(lines))
            for line, row, outcome in zip(lines[2:], aggregate, declared, strict=True):
                self.assertEqual(table_cells(line), [row["step"], row["source_cell_display"], "",
                                                    row["conditions_cell_display"], outcome])
            task = (out / "task.md").read_text(encoding="utf-8")
            self.assertIn("literal-outcomes-v1", task)
            self.assertIn("Author the blank third cell in Korean using the JSON match field and its caveats.", task)
            self.assertNotIn("interpretation_scope", task)
            self.assertNotIn("report-facts/research-sections/interpretation_scope.json", manifest["research_sections"])
            self.assertNotIn("course_drafting_aid", task)
            research = json.loads((out / "report-facts/research-facts.json").read_bytes())
            fallback = research["target_physical_properties"]["estimates_display"]
            self.assertEqual(fallback["table_contract"], "target-epi-property-rows-v2")
            self.assertEqual(len(fallback["verification_statements"]), 4)
            self.assertEqual(research["target_physical_properties"]["interpretation_limits"], limits)
            self.assertIn("interpretation_limits.solid_form and prediction_measurement_gap_cause", task)
            self.assertIn("prediction_measurement_gap_cause.status", task)
            self.assertNotIn("course_drafting_aid", research["route_dependencies"])
            self.assertNotIn("course_sources_display", research["structure_class_facts"])
            geometry = next(row for row in research["required_method_sources"]["auxiliary_method_display"]["rows"]
                            if row["id"] == "rdkit_geometry")
            optimizer = research["approach_geometry"]["optimizer"]
            self.assertEqual(geometry["table_cells"][2], f"{optimizer['embedding']}; {optimizer['force_field']}")
            self.assertNotIn("/records", geometry["sources"][0]["locators"])
            for original, row in zip(template["literature_crosswalk"], aggregate, strict=True):
                for key, value in original.items():
                    self.assertEqual(row[key], value, key)
            expected = literature_facts(out)
            self.assertEqual(literature_row_issues(lines, expected), [])
            lines[2] = lines[2].replace(declared[0], declared[1])
            issue, = literature_row_issues(lines, expected)
            self.assertIn("literature outcome cell must match", issue)

    def test_representative_selectivity_matches_one_experiment_with_bound_references(self):
        template = json.loads((PROJECT / "examples/enriched/research/facts-template.json").read_bytes())
        assessment = template["supplementary_assessment"]
        source = assessment["sources"]
        selectivity = assessment["criteria"]["selectivity"]
        exact, = selectivity["observations"]
        scope = selectivity["check_scope"]
        different_case = scope["separate_measurements"][0]["source_record"]
        unrelated = {**exact, "source_record": different_case}
        with_other = {**selectivity, "observations": [unrelated, exact]}
        before = deepcopy(with_other)
        self.assertEqual(representative_selectivity_case(with_other, source),
                         representative_selectivity_case(selectivity, source))
        self.assertEqual(with_other, before)
        self.assertIsNotNone(representative_selectivity_case(selectivity, source))

        for observations in ([], [unrelated], [exact, exact],
                             [{**exact, "source_record": exact["source_record"] + " "}],
                             [{**exact, "report_step": "G3"}],
                             [{**exact, "references": []}],
                             [{**exact, "quantitative_product_ratio_reported": True}]):
            with self.subTest(observations=observations):
                self.assertIsNone(representative_selectivity_case({**selectivity, "observations": observations}, source))
        self.assertIsNone(representative_selectivity_case({}, source))
        self.assertIsNone(representative_selectivity_case(selectivity, {}))
        gap = {**scope["measurement_gap"], "numerator_product": scope["target_product"]["source_label"]}
        self.assertIsNone(representative_selectivity_case(
            {**selectivity, "check_scope": {**scope, "measurement_gap": gap}}, source
        ))

    def test_selectivity_projection_requires_a_matching_bound_proposal(self):
        template = json.loads((PROJECT / "examples/enriched/research/facts-template.json").read_bytes())
        assessment = template["supplementary_assessment"]
        original = assessment["criteria"]["selectivity"]
        sources = assessment["sources"]
        representative = representative_selectivity_case(original, sources)
        self.assertIsNotNone(representative)
        expected = deepcopy(original)
        expected["representative_case"] = representative
        expected["check_scope"].pop("separate_measurements")
        projected = deepcopy(original)
        project_selectivity_assessment(projected, sources)
        self.assertEqual(projected, expected)

        for changes in ({"source_record": "Different experiment"}, {"measurement": "isolated_yield"},
                        {"numerator_product": "14"}, {"denominator_product": "14\u2032"},
                        {"evidence_references": []}, {"status": "observed"}):
            with self.subTest(changes=changes):
                unmatched = deepcopy(original)
                unmatched["proposed_check"].update(changes)
                projected = deepcopy(unmatched)
                project_selectivity_assessment(projected, sources)
                self.assertEqual(projected, {**unmatched, "representative_case": representative})

        no_proposal = deepcopy(original)
        no_proposal.pop("proposed_check")
        projected = deepcopy(no_proposal)
        project_selectivity_assessment(projected, sources)
        self.assertEqual(projected, {**no_proposal, "representative_case": representative})
        unbound = deepcopy(original)
        project_selectivity_assessment(unbound, {})
        self.assertEqual(unbound, original)

    def test_relocated_packs_prepare_complete_job_and_reject_tampering(self):
        with TemporaryDirectory(prefix="enriched-examples-test-") as directory:
            root = Path(directory)
            examples = root / "relocated packs"
            shutil.copytree(PROJECT / "examples/enriched", examples)
            out = root / "fresh jobs" / "enriched"

            manifest_path = assemble(examples, out)

            self.assertEqual(verify(out)["status"], "verified")
            manifest = json.loads(manifest_path.read_bytes())
            images, diagnostic = required_images(out, manifest, ())
            self.assertFalse(diagnostic)
            self.assertEqual(len(images), 7)
            all_images = required_images(out, manifest, (), include_all_supplements=True)[0]
            self.assertEqual(len(all_images), 9)
            research = json.loads((out / "report-facts/research-facts.json").read_bytes())
            self.assertEqual(len(research["sources"]), 18)
            for entry in research["sources"].values():
                self.assertEqual(entry["sha256"], manifest["files"][entry["path"]]["sha256"])
            reconstructed = {}
            task = (out / "task.md").read_text(encoding="utf-8")
            self.assertIn("Read every research section listed below in full before drafting", task)
            sections = manifest["research_sections"]
            self.assertEqual(manifest["reading_contract"], "research-sections-v2")
            self.assertEqual(len(sections), len(set(sections)))
            for path in sections:
                self.assertTrue(path.startswith("report-facts/research-sections/"))
                self.assertIn(f"`{path}`", task)
                raw_section = (out / path).read_bytes()
                self.assertEqual(manifest["files"][path]["bytes"], len(raw_section))
                self.assertLess(len(raw_section), 20_000)
                self.assertEqual(raw_section.count(b"\n"), 1, path)
                section = json.loads(raw_section)
                self.assertEqual(len(section), 1)
                key, value = next(iter(section.items()))
                if key == "chemical_reference":
                    self.assertTrue(path.startswith("report-facts/research-sections/chemical_reference/"))
                    groups = reconstructed.setdefault(key, {})
                    self.assertFalse(groups.keys() & value.keys())
                    groups.update(value)
                else:
                    self.assertNotIn(key, reconstructed)
                    reconstructed[key] = value
            self.assertEqual(reconstructed, research)
            table_path = manifest["literature_table_source"]
            self.assertEqual(table_path, "report-facts/literature-table-source.md")
            self.assertNotIn(table_path, sections)
            self.assertIn(f"`{table_path}`", task)
            self.assertIn("fifth cell", task)
            crosswalk = "report-facts/research-sections/literature_crosswalk.json"
            self.assertIn(crosswalk, sections)
            self.assertIn(f"`{crosswalk}`", task)
            table_bytes = (out / table_path).read_bytes()
            self.assertEqual(manifest["files"][table_path],
                             {"bytes": len(table_bytes), "sha256": sha256(table_bytes).hexdigest()})
            table_lines = table_bytes.decode("utf-8").splitlines()
            self.assertEqual(len(table_lines), 12)
            self.assertEqual(len(reconstructed["literature_crosswalk"]), 10)
            originals = json.loads((examples / "research/facts-template.json").read_bytes())["literature_crosswalk"]
            display_changes = {"locator": 0, "conditions_cell": 0}
            for original, row in zip(originals, reconstructed["literature_crosswalk"], strict=True):
                for key, value in original.items():
                    self.assertEqual(row[key], value, key)
                self.assertEqual(row["display_cell_contract"], "literature-whitespace-display-v1")
                self.assertEqual(row["source_cell"], f"[원문]({row['url']}) {row['locator']}")
                self.assertEqual(row["source_cell_display"], f"[원문]({row['url']}) {row['locator_display']}")
                for key in display_changes:
                    displayed = row[f"{key}_display"]
                    self.assertEqual("".join(row[key].split()), "".join(displayed.split()), key)
                    display_changes[key] += row[key] != displayed
            self.assertEqual(display_changes, {"locator": 9, "conditions_cell": 6})
            knesl, = (row for row in reconstructed["literature_crosswalk"] if row["locator"].startswith("Knesl"))
            self.assertEqual(knesl["locator_display"], "Knesl et al. Molecules 2006 11(4), 286–297, compound 3, p 296")
            self.assertEqual(knesl["conditions_cell_display"], "DMF; K2CO3, 80 °C, 12 h, Ar")
            for line, row in zip(table_lines[2:], reconstructed["literature_crosswalk"], strict=True):
                outcome = row.get("outcome_cell", "") if "outcome_cell_contract" in row else ""
                self.assertEqual(table_cells(line), [row["step"], row["source_cell_display"], "",
                                                    row["conditions_cell_display"], outcome.strip()])
            expected_literature = literature_facts(out)
            self.assertEqual(literature_row_issues(table_lines, expected_literature), [])
            changed_lines = table_lines.copy()
            changed_lines[2] = changed_lines[2].replace("2-propanol under reflux", "changed conditions")
            issues = literature_row_issues(changed_lines, expected_literature)
            self.assertEqual(len(issues), 1)
            self.assertIn("literature conditions cell must match", issues[0])
            original_classes = json.loads((examples / "research/facts-template.json").read_bytes())["structure_class_facts"]["structure_classes"]
            original_electrophile = next(row for row in original_classes if row.get("step") == "G2")
            projected_electrophile = next(row for row in research["structure_class_facts"]["structure_classes"] if row.get("step") == "G2")
            self.assertEqual(original_electrophile["carbon_carbon_double_bond_count"], 0)
            self.assertNotIn("carbon_carbon_double_bond_count", projected_electrophile)
            for field in ("smiles", "name", "electrophile_class", "reacting_carbon"):
                self.assertEqual(projected_electrophile[field], original_electrophile[field])
            original_assessment = json.loads((examples / "research/facts-template.json").read_bytes())["supplementary_assessment"]["criteria"]
            projected_assessment = research["supplementary_assessment"]["criteria"]
            self.assertEqual(research["supplementary_assessment"]["closing_layout_contract"],
                             "assessment-table-single-sentence-v1")
            selectivity = projected_assessment["selectivity"]
            original_selectivity = deepcopy(original_assessment["selectivity"])
            separate = original_selectivity["check_scope"].pop("separate_measurements")
            self.assertEqual(len(separate), 3)
            self.assertEqual({key: value for key, value in selectivity.items() if key != "representative_case"},
                             original_selectivity)
            representative = selectivity["representative_case"]
            scope = selectivity["check_scope"]
            gap = scope["measurement_gap"]
            observation, = selectivity["observations"]
            self.assertEqual(representative, {
                "report_step": scope["report_step"],
                "source_record": gap["source_record"],
                "observed_measurement": {key: observation[key] for key in (
                    "method", "evidence_kind", "assigned_major_product", "references",
                )},
                "measurement_gap": {key: gap[key] for key in ("measurement", "status", "references")},
                "product_pair": {
                    "numerator_product": scope["competing_product"],
                    "denominator_product": scope["target_product"],
                    "reference": scope["product_identity_reference"],
                },
            })
            self.assertEqual(representative["source_record"], "Sousa Table II.4 entry 1")
            assessment_source = research["supplementary_assessment"]["sources"]["g2_literature"]
            raw_source = (out / assessment_source["path"]).read_bytes()
            self.assertEqual(raw_source, (examples / "research/literature/gefitinib-selectivity-case.md").read_bytes())
            self.assertEqual(assessment_source["sha256"], sha256(raw_source).hexdigest())
            self.assertEqual(assessment_source["sha256"], manifest["files"][assessment_source["path"]]["sha256"])
            self.assertEqual([ref["locator"] for ref in representative["measurement_gap"]["references"]],
                             ["line 14", "line 15"])
            self.assertEqual(representative["product_pair"]["reference"],
                             {"source_id": "g2_literature", "locator": "line 9"})
            self.assertEqual(projected_assessment["purification_burden"]["evidence_selection"], "representative_not_exhaustive")
            self.assertEqual(projected_assessment["purification_burden"]["operations"], original_assessment["purification_burden"]["operations"])
            self.assertEqual(set(projected_assessment["model_applicability"]["actual_outputs"]), {"Yield_BERT"})
            self.assertEqual(len(original_assessment["model_applicability"]["actual_outputs"]), 4)
            self.assertEqual(projected_assessment["model_applicability"]["actual_outputs"]["Yield_BERT"], original_assessment["model_applicability"]["actual_outputs"]["Yield_BERT"])
            control = research["physical_control"]
            original_control = json.loads((examples / "research/facts-template.json").read_bytes())["physical_control"]
            self.assertEqual({key: value for key, value in control.items() if key != "comparison_display"},
                             original_control)
            display = control["comparison_display"]
            self.assertEqual(display["table_contract"], "physical-control-rows-v1")
            self.assertEqual(reconstructed["physical_control"], control)
            self.assertEqual(display["rows"], [
                ["acetic anhydride\u00b7\uc815\uc0c1 BP", "52.62 \u00b0C", "\uc57d 139 \u00b0C",
                 f"[\uc6d0\ubb38]({control['normal_bp_c']['url']})"],
                ["acetic anhydride\u00b725\u00b0C \uc99d\uae30\uc555", "264.18 mmHg", "\uc57d 5 mmHg",
                 f"[\uc6d0\ubb38]({control['vp_mmhg_at25c']['url']})"],
            ])
            self.assertIn("physical_control.comparison_display", task)
            target_physical = research["target_physical_properties"]
            estimates = target_physical["estimates_display"]
            self.assertEqual(reconstructed["target_physical_properties"], target_physical)
            self.assertEqual(estimates["table_contract"], "target-epi-property-rows-v4")
            self.assertEqual(estimates["rows"], [
                ["gefitinib", "238.70", "555.87", "5.05e-12"],
                ["linezolid", "221.70", "519.49", "6.92e-11"],
            ])
            self.assertEqual(estimates["verification_statements"], [
                "검토한 근거에서 gefitinib의 정상 끓는점과 25 °C 증기압 실측값은 확인되지 않았다.",
                "검토한 근거에서 linezolid의 정상 끓는점과 25 °C 증기압 실측값은 확인되지 않았다.",
                "Windows EPA EPI Suite v4.11과의 동등성은 미검증이다.",
                "gefitinib의 녹는점과 DSC 피크에 보고된 결정형은 모두 anhydrous crystalline Form I이다. "
                "두 측정의 시료 또는 배치가 동일했는지는 검토한 근거에서 확인되지 않았다.",
                "두 표적 모두 추정 녹는점과 실측 녹는점 차이의 원인은 확인되지 않았다.",
                "SMILES만으로 얻은 추정값은 결정형을 지정하지 않는다.",
            ])
            self.assertIn("target_physical_properties.estimates_display", task)
            self.assertNotIn("target_physical_properties.interpretation_limits.solid_form", task)
            self.assertNotIn("prediction_measurement_gap_cause", task)
            self.assertIn("Place the MP/DSC verification statement beside the measured property rows.", task)
            method_sources = research["required_method_sources"]
            self.assertEqual(method_sources["schema_version"], 1)
            self.assertIn("`report-facts/research-sections/required_method_sources.json`", task)

            def pointer(value, location):
                for member in location.removeprefix("/").split("/"):
                    value = value[int(member)] if isinstance(value, list) else value[member]
                return value

            original_l2, = (row for row in original_classes if row.get("step") == "L2")
            projected_l2, = (row for row in reconstructed["structure_class_facts"]["structure_classes"]
                             if row.get("step") == "L2")
            self.assertIn("product_positions", original_l2)
            self.assertEqual({key: value for key, value in projected_l2.items() if key != "sources"},
                             {key: value for key, value in original_l2.items()
                              if key not in ("product_positions", "sources")})
            for original, rebound in zip(original_l2["sources"], projected_l2["sources"], strict=True):
                self.assertEqual({key: rebound["original_source"][key] for key in ("path", "sha256", "locator")},
                                 {key: original[key] for key in ("path", "sha256", "locator")})
                self.assertEqual(rebound.get("prior_evidence"), original.get("prior_evidence"))
                path = rebound["path"]
                raw = (out / path).read_bytes()
                self.assertEqual(rebound["sha256"], sha256(raw).hexdigest())
                self.assertEqual(rebound["sha256"], manifest["files"][path]["sha256"])
                value = pointer(json.loads(raw), rebound["locator"])
                self.assertEqual(value.rsplit(">>", 1)[-1], original_l2["product_smiles"])
            original_interpretation = json.loads((examples / "research/facts-template.json").read_bytes())[
                "chemical_interpretation"]["L2"]
            l2_interpretation = reconstructed["chemical_interpretation"]["L2"]
            self.assertEqual({key: value for key, value in l2_interpretation.items()
                              if key not in ("product_position", "source")},
                             {key: value for key, value in original_interpretation.items()
                              if key not in ("product_position", "source")})
            original_reaction_source = original_interpretation["source"]
            reaction_source = l2_interpretation["source"]
            self.assertEqual(reaction_source["original_source"], original_reaction_source)
            reaction_path = reaction_source["path"]
            reaction_bytes = (out / reaction_path).read_bytes()
            self.assertEqual(reaction_source["sha256"], sha256(reaction_bytes).hexdigest())
            self.assertEqual(reaction_source["sha256"], manifest["files"][reaction_path]["sha256"])
            self.assertEqual(reaction_source["locator"], "/selected_route/steps/1/reaction_smiles")
            reaction = pointer(json.loads(reaction_bytes), reaction_source["locator"])
            self.assertEqual(reaction.rsplit(">>", 1)[-1], original_l2["product_smiles"])
            if "product_position" in original_interpretation:
                original_position = original_interpretation["product_position"]
                position = l2_interpretation["product_position"]
                self.assertEqual({key: value for key, value in position.items() if key != "sources"},
                                 {key: value for key, value in original_position.items() if key != "sources"})
                for source, original in zip(position["sources"], original_position["sources"], strict=True):
                    self.assertEqual(source.get("original_source", source), original)
                    self.assertEqual(source["sha256"], manifest["files"][source["path"]]["sha256"])
            self.assertEqual(l2_interpretation["leaving_atom"], "F para to Br")
            self.assertEqual(l2_interpretation["retained"], ["Br", "other F"])

            def pinned_json(source):
                path = source["path"]
                self.assertEqual(source["sha256"], manifest["files"][path]["sha256"])
                data = json.loads((out / path).read_bytes())
                for location in source["locators"]:
                    self.assertIsNotNone(pointer(data, location), (path, location))
                return data

            scope_path = "report-facts/research-sections/interpretation_scope.json"
            self.assertIn(scope_path, sections)
            self.assertIn(f"Reread `{scope_path}` in full before the closing assessment.", task)
            original_scope = json.loads((examples / "research/facts-template.json").read_bytes())["interpretation_scope"]
            scope = reconstructed["interpretation_scope"]
            self.assertEqual(scope["schema"], "interpretation-scope-table-v1")
            self.assertIs(scope["advisory"], True)
            self.assertEqual(scope["headers"], original_scope["headers"])
            self.assertEqual([row["id"] for row in scope["rows"]], [
                "geometry_distance", "historical_harness_scope", "route_stock_scope", "yield_validation_scope",
            ])
            for row, original in zip(scope["rows"], original_scope["rows"], strict=True):
                self.assertEqual({key: value for key, value in row.items() if key != "sources"},
                                 {key: value for key, value in original.items() if key != "sources"})
                self.assertEqual(len(row["table_cells"]), 3)
                self.assertTrue(row["sources"])
                for source, original_source in zip(row["sources"], original["sources"], strict=True):
                    self.assertEqual(source.get("original_source", source), original_source)
                    path, location = source["path"], source["locator"]
                    raw_source = (out / path).read_bytes()
                    self.assertEqual(manifest["files"][path], {"bytes": len(raw_source), "sha256": source["sha256"]})
                    self.assertEqual(sha256(raw_source).hexdigest(), source["sha256"])
                    if location.startswith("line "):
                        self.assertTrue(raw_source.decode("utf-8").splitlines()[int(location.removeprefix("line ")) - 1].strip())
                    else:
                        self.assertIsNotNone(pointer(json.loads(raw_source), location), (path, location))
                if comparison := row.get("comparison_fact_locator"):
                    self.assertIsNotNone(pointer(research, comparison))

            identity = method_sources["target_identity_display"]
            self.assertEqual(identity["headers"],
                             ["\ud45c\uc801", "\uc774\uc131\uc9c8\uccb4 SMILES", "InChIKey", "\uae30\ub85d\ub41c \uc785\uccb4\ud654\ud559", "\uc785\ub825 \uad6c\uc870 \ud615\ud0dc"])
            self.assertEqual([row["target"] for row in identity["rows"]], ["gefitinib", "linezolid"])
            self.assertEqual(reconstructed["required_method_sources"]["target_identity_display"], identity)
            self.assertIn("required_method_sources.target_identity_display", task)
            for row, stereo, form in zip(identity["rows"], ("\uae30\ub85d\ub41c \uc6d0\uc790 \uc785\uccb4\uc911\uc2ec \uc5c6\uc74c", "\uc6d0\uc790 \uc778\ub371\uc2a4 5: S"),
                                          ("neutral free base", "neutral (S) API"), strict=True):
                target = row["target"]
                graph, center, form_source = (row["sources"][key] for key in ("identity", "stereochemistry", "form"))
                context = pinned_json(graph)["target"]
                figure = pinned_json(center)["target"]
                physical_source = pinned_json(form_source)["target_physical_properties"][target]
                self.assertEqual(graph["path"], manifest["targets"][target]["context"])
                self.assertEqual(graph["locators"],
                                 ["/target/name", "/target/validated/canonical_isomeric_smiles", "/target/validated/inchi_key"])
                self.assertEqual(center["path"], manifest["targets"][target]["figure_manifest"])
                self.assertEqual(center["locators"], ["/target/inchikey", "/target/chiral_centers"])
                self.assertEqual(form_source["locators"], [
                    f"/target_physical_properties/{target}/inchikey",
                    f"/target_physical_properties/{target}/estimated_structure_form",
                ])
                self.assertEqual(figure["inchikey"], context["validated"]["inchi_key"])
                self.assertEqual(physical_source["inchikey"], context["validated"]["inchi_key"])
                self.assertEqual(physical_source["estimated_structure_form"], form)
                self.assertEqual(row["table_cells"], [
                    context["name"], f"\x60{context['validated']['canonical_isomeric_smiles']}\x60",
                    context["validated"]["inchi_key"], stereo, form,
                ])

            geometry_method = method_sources["methods"]["rdkit_geometry"]
            probe = pinned_json(geometry_method["source"])
            self.assertEqual(geometry_method["version"], probe["rdkit_version"])
            self.assertEqual(geometry_method["recorded_raw_method"], probe["method"])
            geometry_structure = geometry_method["input_structure"]
            self.assertEqual((geometry_structure["smiles"], geometry_structure["inchikey"]),
                             (probe["smiles"], probe["inchikey"]))
            self.assertEqual(geometry_structure["source"]["locators"], ["/smiles", "/inchikey"])
            self.assertEqual(pinned_json(geometry_structure["source"]), probe)
            self.assertEqual((out / geometry_method["source"]["path"]).read_bytes(),
                             (examples / "research/geometry/accessibility-probe.json").read_bytes())
            optimizer = research["approach_geometry"]["optimizer"]
            self.assertEqual(optimizer["max_iterations_per_conformer"], 1000)
            self.assertIs(optimizer["actual_iterations_recorded"], False)
            self.assertEqual(
                geometry_method["method"],
                f"{optimizer['embedding']} conformer generation, seed {optimizer['seed']}; "
                f"{optimizer['force_field']} optimization, maximum "
                f"{optimizer['max_iterations_per_conformer']:,} optimization iterations per conformer; "
                f"{optimizer['molecular_form']}. Actual iteration counts were not recorded.",
            )
            method_source = geometry_method["method_source"]
            self.assertEqual(method_source, {
                "path": optimizer["source"]["path"], "sha256": optimizer["source"]["sha256"],
                "locators": [optimizer["source"]["locator"]],
            })
            note = (out / method_source["path"]).read_bytes()
            self.assertEqual(sha256(note).hexdigest(), method_source["sha256"])
            self.assertEqual(method_source["sha256"], manifest["files"][method_source["path"]]["sha256"])
            rebound = research["sources"]["approach_geometry"]
            self.assertEqual(rebound["path"], method_source["path"])
            self.assertEqual(rebound["sha256"], method_source["sha256"])
            pack_manifest = json.loads((examples / "research/manifest.json").read_bytes())
            note_artifact = pack_manifest["artifacts"]["geometry/approach.md"]
            self.assertEqual(rebound["original_source"]["sha256"], note_artifact["original"]["sha256"])
            line, = method_source["locators"]
            self.assertEqual(line, note_artifact["rdkit_optimizer_clarification"]["published_locator"])
            excerpt = note.decode("utf-8").splitlines()[int(line.removeprefix("line ")) - 1]
            self.assertIn("energies = AllChem.MMFFOptimizeMoleculeConfs(mol, numThreads=1, maxIters=1000)", excerpt)
            self.assertIn(note_artifact["rdkit_optimizer_clarification"]["original"]["sha256"], excerpt)
            legacy_geometry = research["approach_geometry"].copy()
            del legacy_geometry["optimizer"]
            legacy_methods = required_method_sources(out, {**research, "approach_geometry": legacy_geometry},
                                                    manifest["writer_indexes"], manifest["files"])
            legacy_method = legacy_methods["methods"]["rdkit_geometry"]
            self.assertEqual(legacy_method["method"], probe["method"])
            self.assertEqual(legacy_method["recorded_raw_method"], probe["method"])
            self.assertNotIn("method_source", legacy_method)
            mopac = method_sources["methods"]["mopac"]
            pka = pinned_json(mopac["source"])
            self.assertEqual(mopac["version"], pka["method"]["version"])
            self.assertEqual(mopac["partial_charge_unit"], pka["partial_charges"]["units"])
            mopac_structure = mopac["input_structure"]
            self.assertEqual({key: mopac_structure[key] for key in ("smiles", "inchikey")},
                             {key: pka["structure"][key] for key in ("smiles", "inchikey")})
            self.assertEqual(mopac_structure["source"]["locators"], ["/structure/smiles", "/structure/inchikey"])
            self.assertEqual(pinned_json(mopac_structure["source"]), pka)
            self.assertNotEqual(mopac_structure["inchikey"], geometry_structure["inchikey"])
            self.assertNotIn("target_identity_display", legacy_methods)
            for field in ("hamiltonian", "solvent_model", "dielectric"):
                self.assertEqual(mopac[field], pka["pka"][field])
            preparation_path = "targets/gefitinib/research/mopac/preparation.json"
            preparation_bytes = (out / preparation_path).read_bytes()
            saved_preparation = json.loads(preparation_bytes)
            selected_id = saved_preparation["selected_conformer"]
            selected_index, = (i for i, row in enumerate(saved_preparation["mmff_results"])
                               if row["id"] == selected_id)
            source = {
                "path": preparation_path,
                "sha256": sha256(preparation_bytes).hexdigest(),
                "locators": ["/rdkit_version", "/embedded", "/selected_conformer", f"/mmff_results/{selected_index}"],
            }
            self.assertEqual(source["sha256"], manifest["files"][preparation_path]["sha256"])
            self.assertEqual((saved_preparation["rdkit_version"], saved_preparation["embedded"], selected_id),
                             ("2026.03.6", 5, 1))
            self.assertEqual(pointer(saved_preparation, source["locators"][-1])["id"], 1)
            self.assertEqual(mopac["preparation"], {
                "tool": "RDKit", "version": saved_preparation["rdkit_version"], "method": "MMFF",
                "embedded": saved_preparation["embedded"], "selected_conformer": selected_id, "source": source,
            })
            self.assertEqual(reconstructed["required_method_sources"]["methods"]["mopac"], mopac)
            self.assertEqual(mopac["hamiltonian"], "PM6")

            legacy_inventory = manifest["files"].copy()
            legacy_inventory.pop(preparation_path)
            no_preparation = required_method_sources(out, research, manifest["writer_indexes"], legacy_inventory)
            self.assertEqual(no_preparation["methods"]["mopac"],
                             {key: value for key, value in mopac.items() if key != "preparation"})

            bad_inventory = {**manifest["files"], preparation_path: {
                **manifest["files"][preparation_path], "sha256": "0" * 64,
            }}
            with self.assertRaisesRegex(ValueError, "preparation.json: published fingerprint mismatch"):
                required_method_sources(out, research, manifest["writer_indexes"], bad_inventory)
            epi = method_sources["methods"]["epi"]
            display = method_sources["auxiliary_method_display"]
            self.assertEqual(display["schema"], "auxiliary-method-table-v1")
            self.assertEqual(display["headers"], ["분석 역할", "도구·버전", "방법"])
            self.assertEqual(reconstructed["required_method_sources"]["auxiliary_method_display"], display)
            self.assertIn("required_method_sources.auxiliary_method_display", task)
            rows = {row["id"]: row for row in display["rows"]}
            self.assertEqual(list(rows), ["mopac", "mopac_preparation", "epi", "rdkit_geometry", "renderer"])
            self.assertEqual(rows["mopac"]["table_cells"][1:], [f"MOPAC {pka['method']['version']}",
                                                               "PM6; aqueous COSMO"])
            self.assertEqual(rows["mopac_preparation"]["table_cells"][1:],
                             [f"RDKit {saved_preparation['rdkit_version']}", f"MMFF; selected conformer {selected_id}"])
            self.assertEqual(rows["mopac"]["sources"], [{**mopac["source"], "locators": [
                "/method/version", "/pka/hamiltonian", "/pka/solvent_model",
            ]}])
            self.assertEqual(rows["mopac_preparation"]["sources"], [{**mopac["preparation"]["source"], "locators": [
                "/rdkit_version", "/selected_conformer", f"/mmff_results/{selected_index}",
            ]}])
            self.assertNotIn("mopac_preparation", {row["id"] for row in no_preparation["auxiliary_method_display"]["rows"]})
            self.assertEqual(rows["epi"]["sources"], [epi["source"]])
            self.assertEqual(rows["rdkit_geometry"]["sources"], [
                {**geometry_method["source"], "locators": [*geometry_method["source"]["locators"], "/records"]},
                method_source,
            ])
            computed = [record["conformer"] for record in probe["records"]]
            self.assertEqual(rows["rdkit_geometry"]["table_cells"][2],
                             f"{optimizer['embedding']}; {optimizer['force_field']}; 독립 거리 프로브 계산: "
                             f"배좌 {len(computed)}개 (ID {', '.join(map(str, computed))})")
            self.assertEqual(computed, [0, 1, 2, 3, 4])
            wrong_geometry = deepcopy(research["approach_geometry"])
            wrong_geometry["independent_distance_probe"]["computed_conformer_ids"].reverse()
            with self.assertRaisesRegex(ValueError, "scope does not match pinned records"):
                required_method_sources(out, {**research, "approach_geometry": wrong_geometry},
                                        manifest["writer_indexes"], manifest["files"])
            renderer_source, = rows["renderer"]["sources"]
            self.assertEqual(renderer_source["locators"], ["/application", "/geometry_operation"])
            native = pinned_json(renderer_source)
            self.assertEqual(rows["renderer"]["table_cells"][1:], [native["application"], native["geometry_operation"]])
            self.assertEqual((out / renderer_source["path"]).read_bytes(),
                             (examples / "research/geometry/native-image-export.json").read_bytes())
            for row in rows.values():
                self.assertEqual(len(row["table_cells"]), len(display["headers"]))
                for ref in row["sources"]:
                    raw = (out / ref["path"]).read_bytes()
                    self.assertEqual(manifest["files"][ref["path"]], {"bytes": len(raw), "sha256": sha256(raw).hexdigest()})
                    self.assertEqual(ref["sha256"], sha256(raw).hexdigest())
                    for location in ref["locators"]:
                        if location.startswith("/"):
                            self.assertIsNotNone(pointer(json.loads(raw), location))
            altered = deepcopy(research["structure_class_facts"]["geometry_provenance"])
            altered["ds_application"] = "Mismatched renderer version"
            with self.assertRaisesRegex(ValueError, "Renderer application or method source mismatch"):
                required_method_sources(out, {**research, "structure_class_facts": {"geometry_provenance": altered}},
                                        manifest["writer_indexes"], manifest["files"])
            physical = pinned_json(epi["source"])["target_physical_properties"]
            expected_cli = {field: physical["method"][field] for field in ("tool", "version", "module")}
            physical_path = "targets/gefitinib/research/epi/target-physical-facts.json"
            expected_cli["source"] = {
                "path": physical_path,
                "sha256": manifest["files"][physical_path]["sha256"],
                "locators": ["/target_physical_properties/method"],
            }
            # Exercise older or contradictory form evidence and absent method identifiers
            # in the relocated scratch job with matching alternate inventory fingerprints.
            original_payloads = {}
            alternate_inventory = manifest["files"].copy()
            alternate_payloads = {
                physical_path: json.loads((out / physical_path).read_bytes()),
                mopac_structure["source"]["path"]: json.loads((out / mopac_structure["source"]["path"]).read_bytes()),
                geometry_structure["source"]["path"]: json.loads((out / geometry_structure["source"]["path"]).read_bytes()),
            }
            legacy_figure = manifest["targets"]["gefitinib"]["figure_manifest"]
            alternate_payloads[legacy_figure] = json.loads((out / legacy_figure).read_bytes())
            alternate_payloads[legacy_figure]["target"]["chiral_centers"] = None
            forms = alternate_payloads[physical_path]["target_physical_properties"]
            forms["gefitinib"].pop("estimated_structure_form")
            forms["linezolid"]["inchikey"] = forms["gefitinib"]["inchikey"]
            sparse_mp = forms["gefitinib"]["literature"]["melting_point"]
            sparse_mp.pop("method")
            sparse_mp["solid_form"] = None
            alternate_payloads[mopac_structure["source"]["path"]]["structure"] = None
            alternate_payloads[geometry_structure["source"]["path"]].pop("inchikey")
            try:
                for name, payload in alternate_payloads.items():
                    file = out / name
                    original_payloads[file] = file.read_bytes()
                    raw = json.dumps(payload).encode("utf-8")
                    file.write_bytes(raw)
                    alternate_inventory[name] = {"bytes": len(raw), "sha256": sha256(raw).hexdigest()}
                alternate = required_method_sources(out, research, manifest["writer_indexes"], alternate_inventory,
                                                    targets=manifest["targets"])
                sparse_measurement = alternate["measured_melting_points"][0]
                self.assertNotIn("method", sparse_measurement)
                self.assertIsNone(sparse_measurement["solid_form"])
                self.assertEqual(sparse_measurement["source"]["sha256"], alternate_inventory[physical_path]["sha256"])
                self.assertEqual(alternate["measured_property_display"]["rows"][0][3], "결정형 미기록 · 측정법 미기록")
                for row in alternate["target_identity_display"]["rows"]:
                    self.assertEqual(row["table_cells"][-1], "\ubbf8\uae30\ub85d")
                    self.assertNotIn("form", row["sources"])
                legacy_identity = alternate["target_identity_display"]["rows"][0]
                self.assertEqual(legacy_identity["table_cells"][-2], "\ubbf8\uae30\ub85d")
                self.assertNotIn("stereochemistry", legacy_identity["sources"])
                self.assertNotIn("input_structure", alternate["methods"]["mopac"])
                self.assertNotIn("inchikey", alternate["methods"]["rdkit_geometry"]["input_structure"])
                self.assertEqual(alternate["methods"]["rdkit_geometry"]["input_structure"]["source"]["locators"],
                                 ["/smiles"])
            finally:
                for file, raw in original_payloads.items():
                    file.write_bytes(raw)
            eq = research["target_physical_properties"]["method"]["equivalence"]
            self.assertEqual(epi, {**expected_cli, "equivalence": eq})
            self.assertEqual(reconstructed["required_method_sources"]["methods"]["epi"], epi)
            self.assertEqual({key: value for key, value in eq.items() if key != "source"}, {
                "reference_implementation": "EPA EPI Suite for Windows",
                "reference_version": "4.11",
                "status": "unverified",
            })
            binding = eq["source"]
            self.assertEqual(binding["path"], "targets/gefitinib/research/literature/property-comparison.md")
            self.assertEqual(binding["locator"], "line 40")
            self.assertEqual(binding["sha256"], manifest["files"][binding["path"]]["sha256"])
            comparison_note = (out / binding["path"]).read_bytes()
            self.assertEqual(binding["sha256"], sha256(comparison_note).hexdigest())
            self.assertIn("4.11", comparison_note.decode("utf-8").splitlines()[39])
            original_eq = json.loads((examples / "research/facts-template.json").read_bytes())[
                "target_physical_properties"]["method"]["equivalence"]
            self.assertEqual(binding["original_source"], original_eq["source"])

            old_physical = research["target_physical_properties"].copy()
            old_physical["method"] = {key: value for key, value in old_physical["method"].items() if key != "equivalence"}
            old_methods = required_method_sources(out, {**research, "target_physical_properties": old_physical},
                                                  manifest["writer_indexes"], manifest["files"])
            self.assertEqual(old_methods["methods"]["epi"], expected_cli)
            for record in method_sources["measured_melting_points"]:
                measurement = pointer(pinned_json(record["source"]), record["source"]["locators"][0])
                for field in ("primary_url", "primary_locator", "range_c", "method"):
                    self.assertEqual(record[field], measurement[field])
                for field in ("solid_form", "sample_description", "additional_dsc_peak_c",
                              "additional_dsc_conditions", "additional_dsc_locator"):
                    if field in measurement:
                        self.assertEqual(record[field], measurement[field])
                    else:
                        self.assertNotIn(field, record)
            self.assertEqual({record["target"] for record in method_sources["measured_melting_points"]}, {"gefitinib", "linezolid"})
            display = method_sources["measured_property_display"]
            self.assertEqual(display["table_contract"], "measured-target-property-rows-v1")
            self.assertEqual(display["headers"], ["물질", "측정 항목", "실측값·단위", "형태·측정 조건", "출처"])
            gefitinib_mp, gefitinib_dsc, linezolid_mp = display["rows"]
            self.assertEqual(gefitinib_mp[:4], ["gefitinib", "MP", "193–195 °C",
                                              "anhydrous crystalline Form I · Buchi melting-point apparatus"])
            self.assertEqual(gefitinib_dsc[:4], ["gefitinib", "DSC 피크", "194.2 °C",
                                               "anhydrous crystalline Form I · DSC · sealed aluminum pan, 10 °C/min, nitrogen"])
            self.assertEqual(linezolid_mp[:4], ["linezolid", "MP", "181.5–182.5 °C",
                                              "결정형 미지정 · 측정법 미지정 · off-white solid"])
            gefitinib, linezolid = method_sources["measured_melting_points"]
            for row, record, locator_key in ((gefitinib_mp, gefitinib, "primary_locator"),
                                             (gefitinib_dsc, gefitinib, "additional_dsc_locator"),
                                             (linezolid_mp, linezolid, "primary_locator")):
                self.assertEqual(row[-1], f"[원문]({record['primary_url']}) {record[locator_key]}")
            self.assertEqual(reconstructed["required_method_sources"]["measured_property_display"], display)
            self.assertIn("required_method_sources.measured_property_display", task)
            self.assertEqual({(row["model"], row["url"]) for row in method_sources["models"]},
                             {(row["model"], row["url"]) for row in research["chemical_reference"]["model_repositories"]})
            for model in method_sources["models"]:
                self.assertEqual(len(model["recorded_versions"]), 1 if model["model"] == "DRFP" else 2)
                for citation in model["repository_sources"]:
                    self.assertEqual(citation["sha256"], manifest["files"][citation["path"]]["sha256"])
                    content = (out / citation["path"]).read_text(encoding="utf-8").splitlines()
                    self.assertIn(model["url"], content[int(citation["locators"][0].removeprefix("line ")) - 1])
                for version in model["recorded_versions"]:
                    source = version["source"]
                    self.assertEqual(version["value"], pointer(pinned_json(source), source["locators"][0]))

            checkpoint_fields = {
                "Parrot": ("weight_file_sha256",),
                "ASKCOS v2 context recommender": ("checkpoint_id",),
                "Yield-BERT (rxn_yields checkpoint)": ("checkpoint_directory", "checkpoint_repository_revision",
                                                       "weight_file_sha256"),
            }
            checkpoint_models = {row["model"]: row["checkpoint_identity"] for row in method_sources["models"]
                                 if "checkpoint_identity" in row}
            self.assertEqual(set(checkpoint_models), set(checkpoint_fields))
            self.assertEqual(checkpoint_models, {
                row["model"]: row["checkpoint_identity"] for row in research["chemical_reference"]["model_repositories"]
                if "checkpoint_identity" in row
            })
            for model, checkpoint in checkpoint_models.items():
                source = checkpoint["source"]
                locators = source["locator"].split(", ")
                data = pinned_json({**source, "locators": locators})
                self.assertEqual([checkpoint[key] for key in checkpoint_fields[model]],
                                 [pointer(data, locator) for locator in locators])

            probe = research["approach_geometry"]["independent_distance_probe"]
            probe_json, comparison_note = probe["sources"]
            probe_data = pinned_json({**probe_json, "locators": probe_json["locator"].split(", ")})
            self.assertIn(probe["molecular_form"], probe_data["method"])
            self.assertEqual([row["conformer"] for row in probe_data["records"]],
                             probe["computed_conformer_ids"])
            drfp = research["drfp_split"]
            fit_source = drfp["fit_policy_source"]
            fit_data = pinned_json({**fit_source, "locators": [fit_source["locator"]]})
            self.assertEqual(pointer(fit_data, fit_source["locator"]), drfp["fit_policy"])
            dataset = drfp["dataset_source_revision"]
            for source, line, snippet in (
                (comparison_note, 7, "Conformer 3 gave about 1.70"),
                (dataset["dataset_path_source"], 3, dataset["path_in_repository"]),
            ):
                self.assertEqual(source["sha256"], manifest["files"][source["path"]]["sha256"])
                self.assertEqual(source["locator"], f"line {line}")
                self.assertIn(snippet, (out / source["path"]).read_text(encoding="utf-8").splitlines()[line - 1])

            expected_artifacts = {(row["target"], row[model]["source"]["path"], row[model]["source"]["sha256"])
                                  for row in research["required_model_results"]["rows"] for model in ("parrot", "askcos")}
            self.assertEqual(len(method_sources["condition_artifacts"]), 4)
            self.assertEqual({(row["target"], row["path"], row["sha256"]) for row in method_sources["condition_artifacts"]},
                             expected_artifacts)
            geometry = research["approach_geometry"]
            self.assertEqual(geometry["conformer_distance_rows"], [
                {"conformer_id": 3, "nearest_other_heavy_atom_angstrom": 1.703648},
                {"conformer_id": 4, "nearest_other_heavy_atom_angstrom": 2.808593},
            ])
            self.assertIn("opposite chlorine", geometry["virtual_point_formula"])
            for route in research["chemical_reference"]["route_search"]:
                self.assertNotIn("max_depth", route)
                context = json.loads((out / f"targets/{route['target']}/context/solar-context.json").read_bytes())
                self.assertEqual(route["selected_route_result"]["reaction_count"], len(context["selected_route"]["steps"]))
                self.assertEqual(route["max_transforms"], 6)
            projected = research["required_model_results"]["rows"]
            self.assertEqual(research["required_model_results"]["layout_contract"], "condition-tables-only-v1")
            yield_input = reconstructed["yield_input_distinction"]
            self.assertEqual(yield_input["current_yield_scope_display"]["schema"], "current-yield-scope-table-v2")
            self.assertEqual(yield_input["uspto_control_display"]["schema"], "uspto-control-table-v2")
            self.assertEqual(yield_input["drfp_control_display"]["schema"], "drfp-control-table-v2")
            course_display = reconstructed["structure_class_facts"]["course_sources_display"]
            self.assertEqual(course_display["schema"], "course-sources-table-v2")
            self.assertEqual(course_display["headers"], ["단계", "근거 수준", "원문", "문헌 실험의 역할"])
            for row in course_display["rows"]:
                explanation = reconstructed["chemical_interpretation"][row["id"]]["course_explanation"]
                self.assertEqual(row["table_cells"][3], explanation["experimental_roles"])
            order_probe = yield_input["order_probe_display"]
            self.assertEqual(order_probe, {
                "table_contract": "yield-order-probe-rows-v1",
                "headers": ["단계", "원순서 수율 %", "역순서 수율 %", "현재값과 일치"],
                "rows": [
                    ["G1", "62.21", "60.09", "역순서"], ["G2", "49.71", "40.22", "역순서"],
                    ["L1", "68.12", "59.83", "원순서"], ["L2", "62.91", "58.83", "원순서"],
                    ["L3", "51.33", "47.52", "원순서"],
                ],
            })
            self.assertIn("yield_input_distinction.order_probe_display", task)
            yield_display = yield_input["current_yield_display"]
            self.assertEqual(yield_display["table_contract"], "current-yield-rows-v1")
            self.assertIn("yield_input_distinction.current_yield_display", task)
            expected_percentages = ["60.09", "40.22", "68.12", "62.91", "51.33"]
            for record, route_row, cells, percent in zip(yield_input["current_yield_rows"], projected,
                                                         yield_display["rows"], expected_percentages, strict=True):
                step = route_row["report_step"]
                self.assertEqual((record["target"], record["step_id"]), (route_row["target"], route_row["step_id"]))
                self.assertEqual(cells, [step, percent, "완료", "미지원", "미확인", "부재"])
                self.assertEqual(record["current_generic_percent"], yield_input["current_generic_percent"][step])
                source = record["sources"]["writer_facts"]
                writer = pinned_json(source)
                execution, evidence, diagnostic = (pointer(writer, locator) for locator in source["locators"])
                self.assertEqual((record["yield_execution_status"], record["yield_evidence"]), (execution, evidence))
                raw_source = record["sources"]["raw_prediction"]
                locator = raw_source["locator"].removeprefix("#")
                prediction = pointer(pinned_json({**raw_source, "locators": [locator]}), locator)
                self.assertEqual((prediction["target"], prediction["step_id"]),
                                 (record["target"], record["step_id"].split(":", 1)[1]))
                self.assertEqual(prediction["diagnostic"], diagnostic["diagnostic"])
                self.assertEqual(prediction["applicability"], record["applicability"])
                self.assertEqual(prediction["validated_yield_percent"], record["validated_yield_percent"])
                self.assertEqual(prediction["status"], "exploratory")
                self.assertNotIn("status", record)
            comparison_facts = research["chemical_interpretation"].get("candidate_precedent_comparison")
            if comparison_facts and "display_table" in comparison_facts:
                matrix = comparison_facts["display_table"]
                self.assertEqual(matrix["table_contract"], "candidate-precedent-five-column-v1")
                self.assertEqual(len(matrix["rows"]), len(comparison_facts["pairs"]))
                for row in matrix["rows"]:
                    expected_source = pointer(research, row["precedent_pointer"])["source_cell_display"]
                    self.assertEqual(row["table_cells"][1], expected_source)
            self.assertEqual(len(projected), 5)
            route = research["route_dependencies"]
            graph = {row["report_step"]: row["depends_on"] for row in route["steps"]}
            self.assertEqual(graph, {"G1": [], "G2": ["G1"], "L1": [], "L2": [], "L3": ["L1", "L2"]})
            course = route["course_drafting_aid"]
            course_path = course["source"]["path"]
            course_doc = json.loads((out / course_path).read_bytes())
            self.assertEqual(course["source"], {"path": course_path, **manifest["files"][course_path]})
            self.assertEqual([row["step"] for row in course["rows"]], list(graph))
            for row in course["rows"]:
                self.assertEqual(row["evidence"], pointer(course_doc, row["locator"]))
                self.assertEqual(row["evidence"], json.loads((examples / "research/facts-template.json").read_bytes())[
                    "chemical_interpretation"][row["step"]]["course_explanation"])
            partial = {"L2": course_doc["chemical_interpretation"]["L2"]}
            aid = course_drafting_aid(partial, route["steps"], section_format="compact")
            self.assertEqual([row["step"] for row in aid["rows"]], ["L2"])

            captions = route["figure_captions"]
            self.assertEqual(len(captions), 9)
            self.assertEqual({row["image"] for row in captions}, set(all_images))
            self.assertEqual([row["alt"] for row in captions], ["게피티닙 표적 구조", "리네졸리드 표적 구조",
                             *(f"{step} 반응" for step in graph),
                             "G2 기하 그림 (CPK, 배좌 4)", "G2 기하 그림 (Stick, 배좌 4)"])
            for row in captions:
                linking_record = row["sources"][0]
                self.assertEqual(row["caption"], f"{row['alt']}. 출처: {linking_record['path']}.")
                self.assertEqual(pointer(pinned_json(linking_record), linking_record["locators"][-1]
                                         if linking_record["path"].endswith("/figures/manifest.json")
                                         else linking_record["locators"][0]),
                                 manifest["files"][row["image"]]["sha256"])
                for ref in row["sources"]:
                    pinned_json(ref)
                    self.assertEqual(ref["bytes"], manifest["files"][ref["path"]]["bytes"])
            invalid_inventory = deepcopy(manifest["files"])
            invalid_inventory[captions[-1]["image"]]["sha256"] = "0" * 64
            with self.assertRaisesRegex(ValueError, "Caption native export mismatch"):
                figure_captions(out, manifest["targets"], invalid_inventory, research, section_format="compact")

            score_limit = research["required_model_results"]["capability_score_limit"]
            self.assertEqual(score_limit, "점수로 모델 간 순위나 반응 성공 확률을 판단할 수 없다.")
            self.assertIn("required_model_results.capability_score_limit in the existing interpretation-limit column", task)
            self.assertIn("The current-match column compares output values.", task)
            self.assertIn("bound target-local context/raw/yield/input.json, not numerical agreement", task)
            for row in projected:
                slot_cells = "; ".join(row["table_cells"]["parrot"][2:4])
                rendered_slots = dict(re.findall(r"(solvent[12]|catalyst1|reagent[12]): (`[^`]+`|null)", slot_cells))
                self.assertEqual(set(rendered_slots), {"solvent1", "solvent2", "catalyst1", "reagent1", "reagent2"})
                for slot, rendered in rendered_slots.items():
                    self.assertEqual(None if rendered == "null" else rendered[1:-1], row["parrot"].get(slot) or None)
                self.assertEqual(re.findall(r"`([^`]+)`", row["table_cells"]["askcos"][2]),
                                 row["askcos"]["component_smiles"])
                facts = json.loads((out / manifest["writer_indexes"][row["target"]]).read_bytes())
                step = next(item for item in facts["steps"] if item["step_id"] == row["step_id"])
                labels = {item["step_id"]: f"{row['target'][0].upper()}{item['forward_order']}" for item in facts["steps"]}
                self.assertEqual(row["depends_on"], [labels[item] for item in step["depends_on"]])
                for model in ("parrot", "askcos"):
                    candidate = dict(row[model])
                    source = candidate.pop("source")
                    expected = step[model]["top_three"][0]
                    if model == "askcos":
                        expected = expected["report_display"]
                    self.assertEqual(candidate, expected)
                    self.assertEqual(source["path"], f"targets/{row['target']}/{step[model]['source']}")
                    self.assertEqual({k: source[k] for k in ("sha256", "bytes")}, manifest["files"][source["path"]])
                    if model == "parrot":
                        import csv
                        lines = (out / source["path"]).read_text(encoding="utf-8-sig").splitlines()
                        cells = next(csv.reader([lines[candidate["source_csv_line"] - 1]]))
                        self.assertEqual(cells[1], "top-1")
                        self.assertEqual(cells[-1], candidate["beam_score"])
            # Exercise actual inline parsing: charged SMILES must not become links,
            # while bracketed patent locators stay outside real primary hyperlinks.
            fragments = []
            for model, header in (
                ("parrot", "단계 | 점수 | 용매 | 촉매·시약 슬롯 | 출처"),
                ("askcos", "단계 | 점수 | 역할 미확정 성분 | 온도 °C/K | 출처"),
            ):
                fragments += [f"## {model}", "", f"| {header} |", "| --- | --- | --- | --- | --- |"]
                fragments += ["| " + " | ".join(row["table_cells"][model]) + " |" for row in projected]
                fragments.append("")
            fragments += ["## Literature", "", *table_lines]
            for row in research["literature_crosswalk"]:
                self.assertEqual(row["conditions_cell_contract"], "literal-conditions-v1")
                expected = "; ".join(row[key] for key in ("reaction_solvent", "conditions") if key in row)
                self.assertEqual(row["conditions_cell"], expected)
            l2_precedent, = (row for row in research["literature_crosswalk"] if row["step"] == "L2")
            self.assertEqual(l2_precedent["yield_percent"], 77)
            self.assertEqual(l2_precedent["measurement_scope"],
                             "isolated yield of difluorobenzoic-acid analogue; separate from 29h starting-material disappearance")
            review_path = "targets/gefitinib/research/literature/target-literature-review.md"
            review = (out / review_path).read_bytes()
            self.assertEqual(sha256(review).hexdigest(), manifest["files"][review_path]["sha256"])
            example = review.decode("utf-8").splitlines()[71]
            for term in ("Ex. 16", "29", "77%", "172.5 g"):
                self.assertIn(term, example)
            comparison = research["harness_comparison"]
            self.assertEqual(comparison["table_contract"], "harness-comparison-three-column-v1")
            self.assertEqual({row["metric"] for row in comparison["coverage_rows"]}, comparison["coverage"].keys())
            for row in comparison["coverage_rows"]:
                counts = comparison["coverage"][row["metric"]]
                self.assertEqual(row["table_cells"][1:], [f"{counts[key]} / {counts['total']}" for key in ("openCode", "pi")])
            for header, rows in (("항목", comparison["table_rows"]),
                                 ("커버리지 항목", [row["table_cells"] for row in comparison["coverage_rows"]])):
                fragments += ["", f"| {header} | OpenCode | Pi |", "| --- | --- | --- |"]
                fragments += ["| " + " | ".join(map(str, row)) + " |" for row in rows]
            text = "\n".join(fragments) + "\n"
            self.assertEqual(condition_row_issues(text, research["required_model_results"]), [])
            self.assertEqual(literature_row_issues(text.splitlines(), literature_facts(out)), [])
            self.assertEqual(harness_row_issues(text.splitlines(), harness_facts(out)), [])
            document = markdown_document(text, out / "report.md", draft=False)
            self.assertEqual(len(document.tables), 5)
            self.assertEqual(len(document.element.xpath(".//w:hyperlink")), 10)
            self.assertFalse((out / "report.md").exists())
            (out / table_path).write_bytes(table_bytes.replace(b"reflux", b"REFLUX", 1))
            with self.assertRaisesRegex(ValueError, "literature-table-source.md.*SHA-256 mismatch"):
                verify(out)

            raw = examples / "research/facts-template.json"
            raw.write_bytes(raw.read_bytes() + b"\n")
            rejected = root / "rejected"
            with self.assertRaisesRegex(ValueError, "published fingerprint mismatch"):
                assemble(examples, rejected)
            self.assertFalse(rejected.exists())

    def test_relocated_pack_rejects_a_mismatched_interpretation_scope_source(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            examples = root / "relocated scope pack"
            shutil.copytree(PROJECT / "examples/enriched", examples)
            template = examples / "research/facts-template.json"
            facts = json.loads(template.read_bytes())
            source = facts["interpretation_scope"]["rows"][0]["sources"][1]
            source["sha256"] = "0" * 64
            raw = json.dumps(facts, ensure_ascii=False).encode("utf-8")
            template.write_bytes(raw)
            fingerprint = {"bytes": len(raw), "sha256": sha256(raw).hexdigest()}
            pack_manifest = examples / "research/manifest.json"
            inventory = json.loads(pack_manifest.read_bytes())
            inventory["artifacts"][template.name].update(fingerprint)
            inventory["source_map"]["report-facts/research-facts.json"]["published"] = fingerprint
            pack_manifest.write_text(json.dumps(inventory), encoding="utf-8")

            out = root / "rejected scope job"
            with self.assertRaisesRegex(ValueError, "original source SHA-256 mismatch"):
                assemble(examples, out)
            self.assertFalse(out.exists())


if __name__ == "__main__":
    unittest.main()
