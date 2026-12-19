from hashlib import sha256
import json
import os
from pathlib import Path
from shutil import copyfile
import subprocess
import sys
import tempfile
import unittest

from scripts.check_report import ASSESSMENT_CLOSING_ERROR, CONDITION_SECTION_LIST_ERROR, CURRENT_YIELD_ERROR, MEASURED_PROPERTY_ERROR
from scripts.check_report import ASSESSMENT_CLOSING_CONTRACT, ASSESSMENT_HEADERS, ENRICHED_DISPLAY_ERROR, ENRICHED_DISPLAYS
from scripts.check_report import ORDER_PROBE_ERROR, TARGET_EPI_ERROR, order_probe_display, target_epi_display

PROJECT = Path(__file__).resolve().parents[1]
HARNESS = PROJECT / "harnesses/pi"
SECTIONS = "report-facts/research-sections/"


class PiVerifierTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        root = Path(directory.name)
        self.job = root / "job"
        self.job.mkdir()
        self.helper = root / "verifier/verify_job.py"
        public = self.helper.parent / "public"
        public.mkdir(parents=True)
        copyfile(HARNESS / "verifier/verify_job.py", self.helper)
        copyfile(HARNESS / "verifier/public/__init__.py", public / "__init__.py")
        for name in ("check_report.py", "export_report.py", "condition_display.py", "prepare_combined_solar_job.py",
                     "prepare_solar_job.py", "validate_evidence.py", "verify_solar_inputs.py"):
            copyfile(PROJECT / "scripts" / name, public / name)

    def make_job(self, report, *, additional_files=None, **sections):
        figures = "figures/manifest.json"
        files = {"SKILL.md": b"# Offline fixture\n", figures: b'{"target":null,"steps":[],"outputs":{}}'}
        files.update(additional_files or {})
        research_sections = []
        for key, facts in sections.items():
            path = f"{SECTIONS}{key}.json"
            research_sections.append(path)
            files[path] = json.dumps({key: facts}).encode()
        for path, data in files.items():
            target = self.job / path
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)
        manifest = {"format": "solar-report-job", "schema_version": 1, "status": "prepared",
                    "skill": "SKILL.md", "figure_manifest": figures, "research_sections": research_sections,
                    "files": {name: {"bytes": len(data), "sha256": sha256(data).hexdigest()}
                              for name, data in files.items()}}
        (self.job / "job-manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
        (self.job / "report.md").write_text(report, encoding="utf-8")

    def check_failure(self, *, require_checker_details=True):
        before = {p: p.read_bytes() for p in self.job.rglob("*") if p.is_file()}
        command = [sys.executable, "-I", "-B", "-X", "utf8", HARNESS / "verifier-entry.py",
                   self.helper, "check", "--word-profile", "unused", "unused", "unused"]
        # A fixture accidentally passing Markdown validation still cannot get to Word.
        env = {key: os.environ[key] for key in ("SystemRoot", "WINDIR") if key in os.environ}
        env["TEMP"] = str(self.job)
        result = subprocess.run(command, cwd=self.job, env=env, capture_output=True, timeout=30)
        self.assertEqual(result.stderr, b"")
        self.assertEqual(result.returncode, 1, result.stdout)
        self.assertLess(len(result.stdout), 24 * 1024)
        self.assertEqual(before, {p: p.read_bytes() for p in self.job.rglob("*") if p.is_file()})
        record = json.loads(result.stdout)
        self.assertEqual(record["status"], "fail")
        if require_checker_details:
            self.assertIn("checker_details", record)
        return record

    def test_pdf_page_limit_is_bound_to_a_successful_render(self):
        self.make_job("# Report\n\nOffline layout fixture.\n")
        worker = """
import hashlib, json, os, sys
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, sys.argv[1])
import verify_job
from pypdf import PdfWriter

case = sys.argv[2]
sys.argv = ["verify_job.py", "check", "--word-profile", "unused", "unused", "unused"]
def render(docx, pdf, profile):
    if case == "markdown":
        raise AssertionError("Markdown failures must stop before rendering")
    if case == "word":
        raise verify_job.RetryableWordError("offline Word fixture failed")
    if case == "unreadable":
        pdf.write_bytes(b"not a PDF")
    else:
        writer = PdfWriter()
        for _ in range(20 if case == "pass" else 0 if case == "zero" else 21):
            writer.add_blank_page(width=72, height=72)
        with pdf.open("wb") as stream:
            writer.write(stream)
    if case == "changed-docx":
        docx.write_bytes(b"changed after rendering")
    Path(os.environ["TEMP"], "artifact-pins.json").write_text(json.dumps({
        "docx_sha256": hashlib.sha256(docx.read_bytes()).hexdigest(),
        "pdf_sha256": hashlib.sha256(pdf.read_bytes()).hexdigest(),
    }))
    return 1234

with patch.object(verify_job, "word_pdf", render), patch.object(verify_job, "check_markdown") as markdown:
    markdown.return_value = (0, {})
    if case == "markdown":
        markdown.side_effect = verify_job.MarkdownCheckError({"status": "fail", "error": "offline Markdown failure"})
    sys.exit(verify_job.main())
"""
        scratch = self.job.parent
        pins = scratch / "artifact-pins.json"
        report = self.job / "report.md"
        manifest = self.job / "job-manifest.json"
        before = {path: path.read_bytes() for path in (report, manifest)}
        for case in ("overflow", "pass", "zero", "unreadable", "changed-docx", "word", "markdown"):
            with self.subTest(case=case):
                pins.unlink(missing_ok=True)
                result = subprocess.run([sys.executable, "-I", "-B", "-X", "utf8", "-c", worker,
                                         str(self.helper.parent), case],
                                        cwd=self.job, env={**os.environ, "TEMP": str(scratch)},
                                        capture_output=True, encoding="utf-8", timeout=30)
                self.assertEqual(result.returncode, {"pass": 0, "word": 75}.get(case, 1), result.stderr)
                record = json.loads(result.stdout)
                self.assertEqual(before, {path: path.read_bytes() for path in before})
                if case == "overflow":
                    self.assertEqual(record, {
                        "status": "fail", "checker_code": "pdf_page_limit_exceeded",
                        "error": "PDF has 21 pages. The limit is 20.",
                        "pdf_pages": 21, "max_pdf_pages": 20,
                        "report_sha256": sha256(before[report]).hexdigest(),
                        "job_manifest_sha256": sha256(before[manifest]).hexdigest(),
                        **json.loads(pins.read_bytes()),
                    })
                elif case == "pass":
                    self.assertEqual((record["status"], record["pdf_pages"], record["max_pdf_pages"]), ("pass", 20, 20))
                else:
                    self.assertNotIn("checker_code", record)
                    self.assertNotIn("pdf_pages", record)
                    if case in ("word", "markdown"):
                        self.assertFalse(pins.exists())

    def test_declared_sdf_destinations_receive_bound_image_repair(self):
        paths = [f"targets/{name}/figures/target.sdf" for name in ("gefitinib", "linezolid")]
        report = "# Report\n\n" + "\n\n".join(f"![Structure]({path})" for path in paths) + "\n"
        self.make_job(report, additional_files={path: b"fixture structure" for path in paths})
        result = self.check_failure()
        self.assertEqual(result, {
            "status": "fail", "error": "Declared SDF files are structure inputs, not images. Use the declared PNG or JPEG images.",
            "checker_code": "declared_sdf_as_markdown_image", "checker_details": {"declared_sdf_image_paths": paths},
            "checker_details_truncated_count": 0,
            "report_sha256": sha256((self.job / "report.md").read_bytes()).hexdigest(),
            "job_manifest_sha256": sha256((self.job / "job-manifest.json").read_bytes()).hexdigest(),
        })

    def test_sdf_image_repair_never_attests_mixed_or_unverified_destinations(self):
        sdf = "figures/target.sdf"
        for other in ("C:/fixture/target.sdf", "../target.sdf", "https://example.invalid/target.sdf",
                      "file:///fixture/target.sdf", "figures/undeclared.sdf", "figures/undeclared.png",
                      "figures/target.txt", "figures/CON.sdf", "figures/target"):
            with self.subTest(other=other):
                self.make_job(f"# Report\n\n![SDF]({sdf})\n\n![Mixed]({other})\n",
                              additional_files={sdf: b"fixture structure", "figures/target.txt": b"fixture text"})
                result = self.check_failure(require_checker_details=False)
                self.assertNotIn("checker_code", result)
                self.assertNotIn("declared_sdf_image_paths", result.get("checker_details", {}))
        self.make_job(f"# Report\n\n![SDF]({sdf})\n\nInline ![Mixed](https://example.invalid/image.png).\n",
                      additional_files={sdf: b"fixture structure"})
        self.assertNotIn("checker_code", self.check_failure(require_checker_details=False))
        (self.job / sdf).write_bytes(b"tampered")
        self.assertNotIn("checker_code", self.check_failure(require_checker_details=False))

    def test_delivers_citation_lines_and_syntax_locations(self):
        self.make_job("# Report\n\n" + "\n" * 162
                      + "[CN102850288A Example1 [0021–0022]](https://example.org/patent#page=6) and ``invalid``.\n\n"
                      + "A reference call [^note] remains.\n")
        result = self.check_failure()
        self.assertIn("Use clickable", result["error"])
        self.assertEqual(result["checker_details"], {"coded_link_lines": [165],
                         "syntax_lines": {"backticks": [165], "reference_markers": [167]}})
        self.assertEqual(result["checker_details_truncated_count"], 0)

    def test_asterisk_formula_reports_the_exact_source_line_and_fixed_hint(self):
        text = "# Report\n" + "\n" * 109 + "| Item | Formula |\n| --- | --- |\n| X | 2*3 |\n"
        self.make_job(text)
        result = self.check_failure()
        self.assertEqual(result["error"], "line 113, column 2: unsupported inline Markdown near '*'. "
                         "Use the Unicode multiplication sign × or wrap the entire formula in single backticks.")
        self.assertNotIn("2*3", json.dumps(result))
        self.assertNotIn("checker_code", result)

        for formula in ("`2*3`", "2 × 3"):
            with self.subTest(formula=formula):
                self.make_job(text.replace("2*3", formula))
                self.assertEqual(self.check_failure(require_checker_details=False), {
                    "status": "fail", "error": "Verifier TEMP must be outside the job directory",
                })

    def test_indentation_and_hard_break_share_a_stable_checker_code(self):
        for line in ("    test-secret-draft", "test-secret-draft  ", "test-secret-draft\\"):
            with self.subTest(line=line):
                self.make_job("# Report\n" + "\n" * 291 + line + "\n")
                result = self.check_failure()
                self.assertEqual(result["error"], "line 293: unsupported indentation or Markdown hard line break")
                self.assertEqual(result["checker_details"], {})
                self.assertEqual(result["checker_code"], "markdown_indentation_or_hard_line_break")
                self.assertNotIn("test-secret-draft", json.dumps(result))

    def test_malformed_table_code_requires_current_render_failure_at_the_same_line(self):
        draft = "# Report\n\n| A | B |\n| --- | --- |\n| test-secret-draft |\n"
        error = "line 5: malformed table row or missing blank line after table"
        self.make_job(draft)
        result = self.check_failure()
        self.assertEqual(result, {"status": "fail", "error": error, "checker_details": {},
                                  "checker_details_truncated_count": 0,
                                  "checker_code": "markdown_malformed_table_row"})
        self.assertNotIn("test-secret-draft", json.dumps(result))

        checker = self.helper.parent / "public/check_report.py"
        for text, payload in (
            (draft.replace("test-secret-draft |", "value | value |"), {"error": error}),
            (draft, {"error": error.replace("line 5", "line 4")}),
            (draft, {"error": error, "coded_link_lines": [5]}),
            (draft, {"error": error + " and supplied content"}),
        ):
            self.make_job(text)
            forged = {"status": "fail", **payload}
            with checker.open("a", encoding="utf-8") as stream:
                stream.write(f"\n\ndef main(args):\n    print(json.dumps({forged!r}))\n    return 1\n")
            self.assertNotIn("checker_code", self.check_failure())

    def test_condition_section_layout_forwards_only_lines_from_current_verified_report(self):
        report = (
            "# Report\n\n- Allowed summary\n\n## 3. 합성 조건\n\n"
            "### Parrot rank 1\n\n| Step | Score | Solvent | Reagent | Source |\n"
            "| --- | --- | --- | --- | --- |\n| G1 | -0.500 | — | — | CSV line 2 |\n\n"
            "### ASKCOS rank 1\n\n| Step | Score | Component | Temperature C/K | Source |\n"
            "| --- | --- | --- | --- | --- |\n| G1 | 0.125 | — | 25.00 / 298.15 | #/0/candidates/0 |\n\n"
            "- test-secret-draft\n\n## Discussion\n\n1. Allowed limitation\n"
        )
        facts = {"table_contract": "rank-one-five-column-v1",
            "rows": [{"report_step": "G1", "parrot": {"beam_score": "-0.500", "source_csv_line": 2},
                      "askcos": {"score": 0.125, "component_smiles": [], "temperature_c": 25.0,
                                 "temperature_k": 298.15, "source_locator": "#/0/candidates/0"}}]}
        self.make_job(report, required_model_results=facts)
        result = self.check_failure()
        self.assertEqual(result["checker_details"], {"condition_section_list_lines": [19]})
        self.assertIn("Remove standalone lists", result["error"])
        self.assertNotIn("test-secret-draft", json.dumps(result))
        path = self.job / f"{SECTIONS}required_model_results.json"
        path.write_bytes(path.read_bytes() + b" ")
        refused = self.check_failure(require_checker_details=False)
        self.assertNotIn("checker_details", refused)
        self.assertEqual(refused["error"], f"{SECTIONS}required_model_results.json: byte count mismatch")

        checker = self.helper.parent / "public/check_report.py"
        for draft, lines, error in (
            (report, [19, 23], result["error"]),
            (report, [19], "Word COM export failed"),
            (report.replace("-0.500", "-0.750"), [19], result["error"]),
            (report.replace("- test-secret-draft", "  - test-secret-draft"), [19], result["error"]),
            (report.replace("- test-secret-draft\n\n", ""), [19], result["error"]),
        ):
            with self.subTest(draft=draft, lines=lines, error=error):
                self.make_job(draft, required_model_results=facts)
                payload = {"status": "fail", "error": error, "condition_section_list_lines": lines}
                with checker.open("a", encoding="utf-8") as stream:
                    stream.write(f"\n\ndef main(args):\n    print(json.dumps({payload!r}))\n    return 1\n")
                refused = self.check_failure()
                self.assertEqual(refused["checker_details"], {})
                self.assertNotIn("Remove standalone lists", refused["error"])

    def test_condition_section_layout_rejects_forged_lines_on_unrelated_checker_failure(self):
        self.make_job("# Report\n\n- test-secret-draft\n")
        checker = self.helper.parent / "public/check_report.py"
        for error in ("test-secret-checker-error", CONDITION_SECTION_LIST_ERROR):
            with self.subTest(error=error):
                payload = {"status": "fail", "error": error, "condition_section_list_lines": [3, 9000]}
                with checker.open("a", encoding="utf-8") as stream:
                    stream.write(f"\n\ndef main(args):\n    print(json.dumps({payload!r}))\n    return 1\n")
                result = self.check_failure()
                self.assertEqual(result["checker_details"], {})
                self.assertNotIn("Remove standalone lists", result["error"])
                self.assertNotIn("test-secret", json.dumps(result))

    def test_tables_only_condition_diagnostic_requires_opt_in_and_exact_recomputation(self):
        report = (
            "# Report\n\n## 3. 조건\n\n"
            "### Parrot rank 1\n\n| Step | Score | Solvent | Reagent | Source |\n"
            "| --- | --- | --- | --- | --- |\n| G1 | -0.500 | — | — | CSV line 2 |\n\n"
            "### ASKCOS rank 1\n\n| Step | Score | Component | Temperature C/K | Source |\n"
            "| --- | --- | --- | --- | --- |\n| G1 | 0.125 | — | 25.00 / 298.15 | #/0/candidates/0 |\n\n"
            "Some test-secret-draft text.\n\n"
            "### Capabilities\n\n| 모델 | 제공 항목 | 미제공·미확정 항목 | 해석 한계 |\n"
            "| --- | --- | --- | --- |\n| Parrot | Fields | None | Scope |\n"
            "| ASKCOS | Fields | None | Scope |\n"
        )
        layout = "condition-tables-only-v1"
        facts = {"table_contract": "rank-one-five-column-v1", "layout_contract": layout, "rows": [{
            "report_step": "G1", "parrot": {"beam_score": "-0.500", "source_csv_line": 2},
            "askcos": {"score": 0.125, "component_smiles": [], "temperature_c": 25.0,
                       "temperature_k": 298.15, "source_locator": "#/0/candidates/0"},
        }]}
        field = "condition_section_layout_lines"
        self.make_job(report, required_model_results=facts)
        result = self.check_failure()
        self.assertEqual(result["checker_details"], {field: [17]})
        self.assertEqual(result["error"], "Keep the two rank-one tables followed by one capability table in the condition section. "
                         "Cite raw artifacts in Methods. Follow the declared layout for interpretation and avoid repeating candidate or capability information.")
        self.assertNotIn("test-secret-draft", json.dumps(result))
        path = self.job / f"{SECTIONS}required_model_results.json"
        path.write_bytes(path.read_bytes() + b" ")
        self.assertEqual(self.check_failure(require_checker_details=False)["error"],
                         f"{SECTIONS}required_model_results.json: byte count mismatch")
        checker = self.helper.parent / "public/check_report.py"
        for mode, draft, lines, error in (
            ("legacy", report, [17], result["error"]),
            (layout, report, [17, 19], result["error"]),
            (layout, report.replace("-0.500", "-0.750"), [17], result["error"]),
            (layout, report.replace("\n\nSome", "\nSome"), [17], result["error"]),
            (layout, report, [17], "Word COM export failed"),
            (layout, report, [17], "Keep the two rank-one tables followed by one capability table in the condition section. "
             "Move raw artifact citations to Methods and source-supported interpretation to Literature."),
            (layout, report, [17], result["error"] + " Altered."),
        ):
            with self.subTest(mode=mode, lines=lines, error=error):
                self.make_job(draft, required_model_results={**facts, "layout_contract": mode})
                payload = {"status": "fail", "error": error, field: lines}
                with checker.open("a", encoding="utf-8") as stream:
                    stream.write(f"\n\ndef main(args):\n    print(json.dumps({payload!r}))\n    return 1\n")
                refused = self.check_failure()
                self.assertEqual(refused["checker_details"], {})
                self.assertNotIn("Keep the two rank-one tables", refused["error"])

    def test_candidate_precedent_matrix_forwards_only_recomputed_typed_issues(self):
        url = "https://example.org/precedent"
        source = f"[원문]({url}) Example 1"
        crosswalk = [{"step": "G2", "locator": "Example 1", "url": url}]
        parrot_source = {"path": "data/conditions.csv", "sha256": sha256(b"conditions").hexdigest()}
        model_results = {"table_contract": "rank-one-five-column-v1", "rows": [{
            "report_step": "G2",
            "parrot": {"rank": 1, "source": parrot_source, "beam_score": "-0.500", "source_csv_line": 17},
            "askcos": {"rank": 1, "score": 0.125, "component_smiles": [], "temperature_c": 25.0,
                       "temperature_k": 298.15, "source_locator": "#/0/candidates/0"},
        }]}
        headers = ["단계·후보", "문헌·위치", "성분 대조", "온도 대조", "비교 한계"]
        cells = ["G2 · Parrot 1순위 · CSV line 17", source, "정체성 미해결", "비교 불가", "미배정"]
        interpretation = {"candidate_precedent_comparison": {
            "pairs": [{"step": "G2", "model": "Parrot", "rank": 1, "precedent_id": "example",
                       "candidate_ref": {"source_id": "parrot", "locator": "CSV line 17"}}],
            "sources": {"parrot": parrot_source},
            "precedents": {"example": {"crosswalk_pointer": "/literature_crosswalk/0"}},
            "display_table": {"table_contract": "candidate-precedent-five-column-v1", "headers": headers,
                              "rows": [{"pair_pointer": "/pairs/0", "precedent_pointer": "/literature_crosswalk/0",
                                        "table_cells": cells}]},
        }}
        clean = ("# Report\n\n## Parrot rank 1\n\n| Step | Score | Solvent | Reagent | Source |\n"
                 "| --- | --- | --- | --- | --- |\n| G2 | -0.500 | — | — | CSV line 17 |\n\n"
                 "## ASKCOS rank 1\n\n| Step | Score | Component | Temperature C/K | Source |\n"
                 "| --- | --- | --- | --- | --- |\n| G2 | 0.125 | — | 25.00 / 298.15 | #/0/candidates/0 |\n\n"
                 "## Literature\n\n| 단계 | 원문·위치 | 기질 관계 | 조건 | 결과·측정 범위 |\n"
                 "| --- | --- | --- | --- | --- |\n"
                 f"| G2 | {source} | Related | Recorded | Result |\n\n"
                 + "| " + " | ".join(headers) + " |\n| --- | --- | --- | --- | --- |\n"
                 + "| " + " | ".join(cells) + " |\n")
        report = clean.replace("정체성 미해결", "test-secret-draft")
        self.make_job(report, chemical_interpretation=interpretation, literature_crosswalk=crosswalk,
                      required_model_results=model_results)
        field = "candidate_precedent_issues"
        record = self.check_failure()
        issue = {"code": "cell_mismatch", "line": len(report.splitlines()), "row": 1, "column": 3}
        self.assertEqual(record["checker_details"], {field: [issue]})
        self.assertNotIn("test-secret-draft", json.dumps(record))
        checker = self.helper.parent / "public/check_report.py"
        for draft, error, diagnostic in (
            (clean, record["error"], issue),
            (report, record["error"], {**issue, "column": 4}),
            (report, record["error"], {**issue, "row": True}),
            (report, "Word COM export failed", issue),
        ):
            with self.subTest(error=error, diagnostic=diagnostic):
                self.make_job(draft, chemical_interpretation=interpretation, literature_crosswalk=crosswalk,
                              required_model_results=model_results)
                payload = {"status": "fail", "error": error, field: [diagnostic]}
                with checker.open("a", encoding="utf-8") as stream:
                    stream.write(f"\n\ndef main(args):\n    print(json.dumps({payload!r}))\n    return 1\n")
                self.assertEqual(self.check_failure()["checker_details"], {})

        copyfile(PROJECT / "scripts/check_report.py", checker)
        layout_field = "candidate_precedent_layout_issues"
        layout_message = "Keep the declared candidate comparison matrix as the only content in its own subsection."
        heading = "### Candidate comparison\n\n"
        matrix_start = clean.index("| " + headers[0])
        layout_report = clean[:matrix_start] + heading + clean[matrix_start:] + "\n- test-secret-layout.\n"
        layout_issue = {"code": "extra_subsection_block", "line": len(layout_report.splitlines())}
        display = interpretation["candidate_precedent_comparison"]["display_table"]
        display["layout_contract"] = "candidate-precedent-table-only-v1"
        self.make_job(layout_report, chemical_interpretation=interpretation, literature_crosswalk=crosswalk,
                      required_model_results=model_results)
        record = self.check_failure()
        self.assertEqual(record["checker_details"], {layout_field: [layout_issue]})
        self.assertEqual(record["error"], layout_message)
        self.assertNotIn("test-secret-layout", json.dumps(record))
        for contract, issue in (
            (None, layout_issue),
            ("candidate-precedent-table-only-v1", {**layout_issue, "line": layout_issue["line"] - 1}),
            ("candidate-precedent-table-only-v1", {**layout_issue, "code": "missing_subsection"}),
        ):
            display.pop("layout_contract", None)
            if contract is not None:
                display["layout_contract"] = contract
            self.make_job(layout_report, chemical_interpretation=interpretation, literature_crosswalk=crosswalk,
                          required_model_results=model_results)
            payload = {"status": "fail", "error": layout_message, layout_field: [issue]}
            with checker.open("a", encoding="utf-8") as stream:
                stream.write(f"\n\ndef main(args):\n    print(json.dumps({payload!r}))\n    return 1\n")
            self.assertEqual(self.check_failure()["checker_details"], {})

        copyfile(PROJECT / "scripts/check_report.py", checker)
        chapter_field = "literature_chapter_layout_issues"
        chapter_message = "Keep the Literature chapter to headings, the declared crosswalk, and the declared candidate comparison matrix."
        chapter_report = (clean[:matrix_start] + heading + clean[matrix_start:]
                          + "\n### Interpretation\n\nA private candidate recap.\n")
        chapter_issue = {"code": "extra_chapter_block", "line": len(chapter_report.splitlines())}
        display["literature_layout_contract"] = "literature-tables-only-v1"
        self.make_job(chapter_report, chemical_interpretation=interpretation, literature_crosswalk=crosswalk,
                      required_model_results=model_results)
        record = self.check_failure()
        self.assertEqual(record["error"], chapter_message)
        self.assertEqual(record["checker_details"], {chapter_field: [chapter_issue]})
        self.assertNotIn("private candidate recap", json.dumps(record))
        for contract, draft, issue in (
            (None, chapter_report, chapter_issue),
            ("literature-tables-only-v1", chapter_report, {**chapter_issue, "line": chapter_issue["line"] - 1}),
            ("literature-tables-only-v1", chapter_report, {**chapter_issue, "code": "missing_chapter"}),
            ("literature-tables-only-v1", chapter_report.replace("Example 1 | Related", "Example 2 | Related"), chapter_issue),
        ):
            display.pop("literature_layout_contract", None)
            if contract is not None:
                display["literature_layout_contract"] = contract
            self.make_job(draft, chemical_interpretation=interpretation, literature_crosswalk=crosswalk,
                          required_model_results=model_results)
            payload = {"status": "fail", "error": chapter_message, chapter_field: [issue]}
            with checker.open("a", encoding="utf-8") as stream:
                stream.write(f"\n\ndef main(args):\n    print(json.dumps({payload!r}))\n    return 1\n")
            self.assertEqual(self.check_failure()["checker_details"], {})

    def test_assessment_closing_layout_forwards_only_current_pinned_typed_issues(self):
        labels = {"selectivity": "선택성", "route_efficiency": "경로 효율성",
                  "purification_burden": "정제 부담", "model_applicability": "모델 적용 범위"}
        assessment = {"criteria": {key: {"label": value} for key, value in labels.items()}}
        opted = {**assessment, "closing_layout_contract": "assessment-table-single-sentence-v1"}
        base = ("# Report\n\n| 보조 항목 | 추가한 이유 | 근거와 판단의 한계 | 합성 전 확인사항 |\n"
                "| --- | --- | --- | --- |\n"
                + "".join(f"| {label} | Rationale | Evidence | Check |\n" for label in labels.values())
                + "\n")
        clean = base + "One closing sentence.\n"
        draft = base + "A private recap. One closing sentence.\n"
        field = "assessment_closing_issues"
        message = ASSESSMENT_CLOSING_ERROR
        issue = {"code": "closing_sentence", "line": len(draft.splitlines())}
        self.make_job(draft, supplementary_assessment=opted)
        result = self.check_failure()
        self.assertEqual(result["checker_details"], {field: [issue]})
        self.assertEqual(result["error"], message)
        self.assertNotIn("private recap", json.dumps(result))

        placeholder = clean.replace("| Check |", "| — |", 1)
        self.make_job(placeholder, supplementary_assessment=opted)
        self.assertEqual(self.check_failure()["checker_details"], {
            field: [{"code": "missing_pre_synthesis_check", "line": 5, "column": 4}],
        })
        self.make_job(draft, supplementary_assessment=opted)

        pinned = self.job / f"{SECTIONS}supplementary_assessment.json"
        pinned.write_bytes(pinned.read_bytes() + b" ")
        self.assertEqual(self.check_failure(require_checker_details=False)["error"],
                         f"{SECTIONS}supplementary_assessment.json: byte count mismatch")

        checker = self.helper.parent / "public/check_report.py"
        for facts, text, supplied in (
            (assessment, draft, issue),
            (opted, clean, issue),
            (opted, draft, {**issue, "line": issue["line"] - 1}),
            (opted, draft, {**issue, "code": "extra_closing_block"}),
        ):
            with self.subTest(supplied=supplied, opted=facts is opted, clean=text == clean):
                self.make_job(text, supplementary_assessment=facts)
                payload = {"status": "fail", "error": message, field: [supplied]}
                with checker.open("a", encoding="utf-8") as stream:
                    stream.write(f"\n\ndef main(args):\n    print(json.dumps({payload!r}))\n    return 1\n")
                self.assertEqual(self.check_failure()["checker_details"], {})

    def test_physical_control_rows_forward_only_current_pinned_typed_issues(self):
        field = "physical_control_row_issues"
        message = "Use each declared physical control row once in the four-column property comparison table. Preserve its values, units and source destination."
        control = {
            "substance": "acetic anhydride",
            "normal_bp_c": {"epi_estimate": 52.618, "literature_approx": 139, "url": "https://example.org/nist"},
            "vp_mmhg_at25c": {"epi_estimate": 264.176, "literature_approx": 5, "url": "https://example.org/osha"},
        }
        headers = ["\ubb3c\uc9c8\u00b7\ud56d\ubaa9", "\ucd94\uc815\uac12\u00b7\ub2e8\uc704", "\uc2e4\uce21\uac12\u00b7\ub2e8\uc704", "\uc6d0 \ucd9c\ucc98"]
        cells = [
            ["acetic anhydride\u00b7\uc815\uc0c1 BP", "52.62 \u00b0C", "\uc57d 139 \u00b0C", "[\uc6d0\ubb38](https://example.org/nist)"],
            ["acetic anhydride\u00b725\u00b0C \uc99d\uae30\uc555", "264.18 mmHg", "\uc57d 5 mmHg", "[\uc6d0\ubb38](https://example.org/osha)"],
        ]
        display = {"table_contract": "physical-control-rows-v1", "headers": headers, "rows": cells}
        opted = {**control, "comparison_display": display}
        draft = "# Report\n\n| " + " | ".join(headers) + " |\n| --- | --- | --- | --- |\n| MP | 1 | 2 | Example |\n"
        clean = draft + "".join("| " + " | ".join(row) + " |\n" for row in cells)
        issues = [{"code": "missing_row", "row": i} for i in (1, 2)]
        self.make_job(draft, physical_control=opted)
        result = self.check_failure()
        self.assertEqual(result["error"], message)
        self.assertEqual(result["checker_details"], {field: issues})
        self.assertNotIn("example.org", json.dumps(result))

        table_header = "| " + " | ".join(headers) + " |\n| --- | --- | --- | --- |\n"
        bp, vp = ("| " + " | ".join(row) + " |\n" for row in cells)
        split = draft + bp + "\n## Another chapter\n\n" + table_header + vp
        split_issue = {"code": "split_table", "row": 2, "line": len(split.splitlines())}
        self.make_job(split, physical_control=opted)
        self.assertEqual(self.check_failure()["checker_details"], {field: [split_issue]})

        pinned = self.job / f"{SECTIONS}physical_control.json"
        pinned.write_bytes(pinned.read_bytes() + b" ")
        self.assertEqual(self.check_failure(require_checker_details=False)["error"],
                         f"{SECTIONS}physical_control.json: byte count mismatch")

        checker = self.helper.parent / "public/check_report.py"
        for facts, text, forged in (
            (control, draft, issues),
            (opted, clean, issues),
            (opted, draft, [{"code": "missing_row", "row": True}, issues[1]]),
            (opted, draft, issues[:1]),
            (opted, split, [{**split_issue, "line": split_issue["line"] - 1}]),
            (opted, clean, [split_issue]),
        ):
            with self.subTest(forged=forged, opted=facts is opted, clean=text == clean):
                self.make_job(text, physical_control=facts)
                payload = {"status": "fail", "error": message, field: forged}
                with checker.open("a", encoding="utf-8") as stream:
                    stream.write(f"\n\ndef main(args):\n    print(json.dumps({payload!r}))\n    return 1\n")
                self.assertEqual(self.check_failure()["checker_details"], {})

    def test_current_yield_issues_forward_only_after_recalculation(self):
        headers = ["단계", "탐색값 %", "원시 실행 상태", "근거 상태", "단계 적용성", "검증 수율"]
        row = ["A1", "0.00", "완료", "미지원", "미확인", "부재"]
        facts = {"current_yield_rows": [{"report_step": "A1", "current_generic_percent": 0,
                                        "yield_execution_status": "completed", "yield_evidence": "unsupported",
                                        "applicability": "unknown", "validated_yield_percent": None}],
                 "current_yield_display": {"table_contract": "current-yield-rows-v1", "headers": headers, "rows": [row]}}
        draft = "# Report\n\n" + "".join("| " + " | ".join(cells) + " |\n" for cells in [headers, ["---"] * 6, row])
        draft = draft.replace("미지원", "private-draft-value")
        self.make_job(draft, yield_input_distinction=facts)
        field = "current_yield_row_issues"
        issue = {"code": "cell_mismatch", "line": 5, "row": 1, "column": 4, "expected": "미지원"}
        result = self.check_failure()
        self.assertEqual(result["error"], CURRENT_YIELD_ERROR)
        self.assertEqual(result["checker_details"], {field: [issue]})
        self.assertNotIn("private-draft-value", json.dumps(result))

        checker = self.helper.parent / "public/check_report.py"
        forged = {"status": "fail", "error": CURRENT_YIELD_ERROR, field: [{**issue, "expected": "forged-value"}]}
        with checker.open("a", encoding="utf-8") as stream:
            stream.write(f"\n\ndef main(args):\n    print(json.dumps({forged!r}))\n    return 1\n")
        result = self.check_failure()
        self.assertEqual(result["checker_details"], {})
        self.assertNotIn("forged-value", json.dumps(result))

    def test_order_probe_issues_forward_only_after_pinned_recalculation(self):
        maps = {"current_generic_percent": {"A1": 0}, "probe_original_percent": {"A1": 0},
                "probe_reversed_percent": {"A1": 12.25}, "current_matches_probe": {"A1": "original"}}
        display = order_probe_display(maps)
        facts = {**maps, "order_probe_display": display}
        draft = "# Report\n\n" + "".join("| " + " | ".join(cells) + " |\n" for cells in (
            display["headers"], ["---"] * 4, ["A1", "0.00", "private-draft-value", "원순서"],
        ))
        field = "order_probe_row_issues"
        issue = {"code": "cell_mismatch", "line": 5, "row": 1, "column": 3, "expected": "12.25"}
        self.make_job(draft, yield_input_distinction=facts)
        result = self.check_failure()
        self.assertEqual(result["error"], ORDER_PROBE_ERROR)
        self.assertEqual(result["checker_details"], {field: [issue]})
        self.assertNotIn("private-draft-value", json.dumps(result))

        section = self.job / f"{SECTIONS}yield_input_distinction.json"
        section.write_bytes(section.read_bytes() + b" ")
        self.assertIn("byte count mismatch", self.check_failure(require_checker_details=False)["error"])

        checker = self.helper.parent / "public/check_report.py"
        for declared, issues, extra in (
            (maps, [issue], {}),
            (facts, [{**issue, "expected": "forged-value"}], {}),
            (facts, [{**issue, "line": 4}], {}),
            (facts, [issue], {"coded_link_lines": [5]}),
        ):
            with self.subTest(issues=issues, mixed=bool(extra), opted=declared is facts):
                self.make_job(draft, yield_input_distinction=declared)
                forged = {"status": "fail", "error": ORDER_PROBE_ERROR, field: issues, **extra}
                with checker.open("a", encoding="utf-8") as stream:
                    stream.write(f"\n\ndef main(args):\n    print(json.dumps({forged!r}))\n    return 1\n")
                result = self.check_failure()
                self.assertEqual(result["checker_details"], {})
                self.assertNotIn("forged-value", json.dumps(result))

    def test_enriched_display_projection_recomputes_and_binds_only_current_typed_issues(self):
        field = "enriched_display_issues"
        error = "Use the declared enriched evidence display facts in the assigned tables and selectivity cell."
        draft = "# Report\n\nOmitted required cells.\n"
        source = f"{SECTIONS}fixture-display.json"
        issue = {"display": "course_sources", "code": "cell_mismatch", "line": 3, "row": 1, "column": 3}
        role_issue = {**issue, "column": 4}
        checker = self.helper.parent / "public/check_report.py"
        original = checker.read_text(encoding="utf-8")

        def run(reported, recomputed=None, **extra):
            self.make_job(draft, additional_files={source: json.dumps(recomputed).encode()})
            result = {"status": "fail", "error": error, field: reported, **extra}
            checker.write_text(original + f"""

def enriched_display_diagnostic(root, lines):
    if lines != ['# Report', '', 'Omitted required cells.']:
        return []
    return json.loads((root / {source!r}).read_bytes())

def main(args):
    print(json.dumps({result!r}))
    return 1
""", encoding="utf-8")
            return self.check_failure()

        truncated = [{"display": "drfp_control", "code": "unexpected_row", "line": n} for n in range(3, 24)]
        for issues in ([issue], [role_issue], truncated):
            with self.subTest(count=len(issues)):
                result = run(issues, issues)
                self.assertEqual(result, {
                    "status": "fail", "error": error, "checker_code": "declared_enriched_display",
                    "checker_details": {field: issues[:20]}, "checker_details_truncated_count": max(0, len(issues) - 20),
                    "report_sha256": sha256((self.job / "report.md").read_bytes()).hexdigest(),
                    "job_manifest_sha256": sha256((self.job / "job-manifest.json").read_bytes()).hexdigest(),
                })
        for reported, computed, extra in (
            ([issue], [], {}),
            ([{**issue, "line": 4}], [issue], {}),
            (truncated[:20], truncated, {}),
            (truncated[:2][::-1], truncated[:2], {}),
            ([{**issue, "expected": "private-value"}], [{**issue, "expected": "private-value"}], {}),
            ([{**issue, "line": True}], [{**issue, "line": True}], {}),
            ([issue], [issue], {"coded_link_lines": [3]}),
            ([role_issue], [role_issue], {"coded_link_lines": [3]}),
            ([{**role_issue, "display": "drfp_control"}], [{**role_issue, "display": "drfp_control"}], {}),
            ([issue], [issue], {"error": "line 3: Invalid Markdown link URL"}),
        ):
            with self.subTest(reported=reported, extra=extra):
                rejected = run(reported, computed, **extra)
                self.assertEqual(rejected["checker_details"], {})
                self.assertNotIn("checker_code", rejected)
                self.assertNotIn("private-value", json.dumps(rejected))
        run([issue], [issue])
        (self.job / source).write_bytes(b"tampered")
        rejected = self.check_failure(require_checker_details=False)
        self.assertIn("byte count mismatch", rejected["error"])
        self.assertNotIn("checker_code", rejected)

    def test_enriched_display_projection_with_public_checker(self):
        source = "research/display-source.json"
        payload = b"{}"
        pin = {"path": source, "bytes": len(payload), "sha256": sha256(payload).hexdigest(), "locator": "/fixture"}
        displays = {}
        for name, (schema, heading, headers, row_ids) in ENRICHED_DISPLAYS.items():
            rows = []
            for row_id in row_ids:
                if name == "course_sources":
                    links = "[Source](https://example.org/primary)"
                    if row_id == "G2":
                        links += " and [Experiment](https://example.org/experiment)"
                    cells = [row_id, "Proposed explanation", links]
                else:
                    cells = [row_id, "Declared record"]
                rows.append({"id": row_id, "table_cells": cells, "sources": [pin]})
            displays[f"{name}_display"] = {"schema": schema, "heading": heading, "headers": list(headers), "rows": rows}
        assessment = {"closing_layout_contract": ASSESSMENT_CLOSING_CONTRACT, "criteria": {"selectivity": {
            "label": "Selectivity",
            "proposed_check": {"status": "future_proposal", "sample_basis": "reaction_mixture_before_workup",
                               "numerator_product": "14′", "denominator_product": "14",
                               "denominator_product_identity": "gefitinib"},
            "representative_case": {"product_pair": {
                "numerator_product": {"source_label": "14′"},
                "denominator_product": {"source_label": "14", "identity": "gefitinib"},
            }},
        }, "route_efficiency": {"label": "Route efficiency"},
            "purification_burden": {"label": "Purification burden"},
            "model_applicability": {"label": "Model applicability"},
        }}
        closing_rows = [
            ["Selectivity", "Summary", "Evidence", "14/14′"],
            ["Route efficiency", "Summary", "Evidence", "Verify starting material availability"],
            ["Purification burden", "Summary", "Evidence", "Check solvent recovery"],
            ["Model applicability", "Summary", "Evidence", "Compare existing experimental outcomes"],
        ]

        def draft_with(rows):
            table = "".join("| " + " | ".join(cells) + " |\n"
                            for cells in (ASSESSMENT_HEADERS, ["---"] * 4, *rows))
            return "# Report\n\n" + table + "\nThis report presents the recorded evidence.\n"

        draft = draft_with(closing_rows)
        present = {"structure_class_facts": {"course_sources_display": displays["course_sources_display"]},
                   "yield_input_distinction": {name: value for name, value in displays.items()
                                               if name != "course_sources_display"}}
        self.make_job(draft, additional_files={source: payload}, supplementary_assessment=assessment, **present)
        result = self.check_failure()
        self.assertEqual(result["checker_code"], "declared_enriched_display")
        self.assertEqual(result["error"], ENRICHED_DISPLAY_ERROR)
        self.assertEqual(result["checker_details"], {"enriched_display_issues": [
            *({"display": name, "code": "missing_table"} for name in ENRICHED_DISPLAYS),
            {"display": "selectivity_ratio", "code": "ratio_mismatch", "line": 5, "column": 4},
        ]})
        self.assertEqual(result["report_sha256"], sha256((self.job / "report.md").read_bytes()).hexdigest())
        self.assertEqual(result["job_manifest_sha256"], sha256((self.job / "job-manifest.json").read_bytes()).hexdigest())
        self.assertEqual(result["checker_details_truncated_count"], 0)

        self.make_job(draft_with(closing_rows[:-1]), additional_files={source: payload},
                      supplementary_assessment=assessment, **present)
        rejected = self.check_failure()
        self.assertEqual(rejected["checker_details"], {
            "assessment_closing_issues": [{"code": "assessment_rows", "line": 3}],
        })
        self.assertNotIn("checker_code", rejected)

        course_path = f"{SECTIONS}chemical_interpretation.json"
        roles = {row["id"]: {"course_explanation": {"experimental_roles": f"Recorded roles for {row['id']}."}}
                 for row in displays["course_sources_display"]["rows"]}
        course_raw = json.dumps({"chemical_interpretation": roles}).encode()
        course_pin = {"path": course_path, "bytes": len(course_raw), "sha256": sha256(course_raw).hexdigest()}
        course = displays["course_sources_display"]
        course["schema"] = "course-sources-table-v2"
        course["headers"].append("문헌 실험의 역할")
        for row in course["rows"]:
            step = row["id"]
            row["table_cells"].append(roles[step]["course_explanation"]["experimental_roles"])
            row["sources"] = [{**course_pin, "locator": ", ".join(
                f"/chemical_interpretation/{step}/course_explanation/{key}"
                for key in ("evidence_level", "primary_urls", "experimental_roles"))}]
        body = ["# Report", ""]
        for name, display in displays.items():
            body.extend([f"### {display['heading']}", ""])
            header = display["headers"]
            body.extend("| " + " | ".join(cells) + " |" for cells in
                        [header, ["---"] * len(header), *(row["table_cells"] for row in display["rows"])])
            body.append("")
        line = next(index for index, value in enumerate(body, 1) if "Recorded roles for G1." in value)
        body[line - 1] = body[line - 1].replace("Recorded roles for G1.", "Changed experimental role.")
        closing_rows[0][-1] = "후처리 전 반응 혼합물에서 14′/14 (gefitinib)를 정량한다."
        text = "\n".join(body) + "\n## Closing\n\n" + draft_with(closing_rows).removeprefix("# Report\n\n")
        self.make_job(text, additional_files={source: payload, course_path: course_raw},
                      supplementary_assessment=assessment, **present)
        result = self.check_failure()
        self.assertEqual(result["checker_code"], "declared_enriched_display")
        self.assertEqual(result["checker_details"], {"enriched_display_issues": [
            {"display": "course_sources", "code": "cell_mismatch", "line": line, "row": 1, "column": 4},
        ]})
        self.assertEqual(result["checker_details_truncated_count"], 0)

    def test_target_epi_issues_forward_only_from_the_current_pinned_display(self):
        properties = {
            "alpha": {"epi_estimates": {"melting_point_c": 93, "normal_boiling_point_c": 300,
                                         "vapor_pressure_mmhg_at_25_c": 0.005},
                      "literature": {"normal_boiling_point_status": "unverified",
                                     "vapor_pressure_at_25_c_status": "unverified"}},
            "method": {"equivalence": {"reference_implementation": "EPA EPI Suite for Windows",
                                       "reference_version": "4.11", "status": "unverified"}},
        }
        display = target_epi_display(properties)
        facts = {**properties, "estimates_display": display}
        row = display["rows"][0].copy()
        row[3] = "1.00e-2"
        table = "".join("| " + " | ".join(cells) + " |\n" for cells in [display["headers"], ["---"] * 4, row])
        report = "# Report\n\n" + table + "\n" + display["verification_statements"][0] + "\n"
        issues = [{"code": "cell_mismatch", "line": 5, "row": 1, "column": 4},
                  {"code": "missing_verification_statement", "row": 2}]
        field = "target_epi_row_issues"
        self.make_job(report, target_physical_properties=facts)
        present = self.check_failure()
        self.assertEqual(present["error"], TARGET_EPI_ERROR)
        self.assertEqual(present["checker_details"], {field: issues})
        self.assertNotIn("1.00e-2", json.dumps(present))
        section = self.job / f"{SECTIONS}target_physical_properties.json"
        section.write_bytes(section.read_bytes() + b" ")
        self.assertEqual(self.check_failure(require_checker_details=False)["error"],
                         f"{SECTIONS}target_physical_properties.json: byte count mismatch")

        checker = self.helper.parent / "public/check_report.py"
        for declared, raw in ((properties, issues), (facts, issues[:1]),
                              (facts, [{**issues[0], "column": 3}, issues[1]])):
            self.make_job(report, target_physical_properties=declared)
            forged = {"status": "fail", "error": TARGET_EPI_ERROR, field: raw}
            with checker.open("a", encoding="utf-8") as stream:
                stream.write(f"\n\ndef main(args):\n    print(json.dumps({forged!r}))\n    return 1\n")
            self.assertEqual(self.check_failure()["checker_details"], {})

    def test_measured_property_issues_forward_only_after_recalculation(self):
        field = "measured_property_row_issues"
        url = "https://example.org/patent"
        measurement = {"target": "alpha", "range_c": [193, 195], "primary_url": url,
                       "primary_locator": "Example 2", "method": "unspecified"}
        headers = ["물질", "측정 항목", "실측값·단위", "형태·측정 조건", "출처"]
        cells = ["alpha", "MP", "193–195 °C", "결정형 미기록 · 측정법 미지정", f"[원문]({url}) Example 2"]
        display = {"table_contract": "measured-target-property-rows-v1", "headers": headers, "rows": [cells]}
        methods = {"condition_artifacts": [], "measured_melting_points": [measurement],
                   "measured_property_display": display}
        report = ("# Report\n\n| " + " | ".join(headers) + " |\n| --- | --- | --- | --- | --- |\n| "
                  + " | ".join(cells) + " |\n").replace("결정형 미기록", "test-secret-form")
        issue = {"code": "cell_mismatch", "row": 1, "line": 5, "column": 4}
        self.make_job(report, required_method_sources=methods)
        result = self.check_failure()
        self.assertEqual(result["error"], MEASURED_PROPERTY_ERROR)
        self.assertEqual(result["checker_details"], {field: [issue]})
        self.assertNotIn("test-secret-form", json.dumps(result))
        self.assertNotIn(url, json.dumps(result))

        translated = report.replace("| alpha |", "| 알파 |")
        self.make_job(translated, required_method_sources=methods)
        result = self.check_failure()
        missing = {"code": "missing_row", "row": 1, "expected_identity": {"target": "alpha", "measurement": "MP"}}
        self.assertEqual(result["error"], MEASURED_PROPERTY_ERROR)
        self.assertEqual(result["checker_details"], {field: [missing]})
        self.assertNotIn("알파", json.dumps(result, ensure_ascii=False))
        self.assertNotIn(url, json.dumps(result))

        checker = self.helper.parent / "public/check_report.py"
        for draft, forged_issue in (
            (report, {**issue, "column": 5}),
            (translated, {**missing, "expected_identity": {"target": "forged-target", "measurement": "MP"}}),
        ):
            with self.subTest(forged_issue=forged_issue):
                self.make_job(draft, required_method_sources=methods)
                forged = {"status": "fail", "error": MEASURED_PROPERTY_ERROR, field: [forged_issue]}
                with checker.open("a", encoding="utf-8") as stream:
                    stream.write(f"\n\ndef main(args):\n    print(json.dumps({forged!r}))\n    return 1\n")
                refused = self.check_failure()
                self.assertEqual(refused["checker_details"], {})
                self.assertNotIn("forged-target", json.dumps(refused))

    def test_asterisk_caption_and_literal_hints_do_not_echo_report_text(self):
        cases = (
            ("*Figure 1. test-secret-caption.*",
             "Single-asterisk emphasis is unsupported. Use a plain caption or **bold**."),
            ("Literal *test-secret-marker.", "For a literal asterisk, use single backticks."),
        )
        for line, hint in cases:
            with self.subTest(hint=hint):
                self.make_job("# Report\n" + "\n" * 20 + line + "\n")
                result = self.check_failure()
                self.assertEqual(result["error"], "line 22: unsupported inline Markdown near '*'. " + hint)
                self.assertNotIn("test-secret-", json.dumps(result))

    def test_asterisk_hints_require_an_exact_match_and_keep_legacy_support(self):
        self.make_job("# Report\n\nFixture.\n")
        checker = self.helper.parent / "public/check_report.py"
        base = "line 3: unsupported inline Markdown near '*'"
        for emitted, expected in (
            (base, base + ". Wrap the entire formula in single backticks or use the Unicode multiplication sign ×."),
            (base + ". For a literal asterisk, use single backticks. test-secret-suffix",
             "line 3: unsupported inline Markdown. Use supported inline syntax and single-backtick code spans."),
        ):
            with self.subTest(emitted=emitted):
                failure = {"status": "fail", "error": emitted}
                checker.write_text(f"import json\n\ndef main(args):\n    print(json.dumps({failure!r}))\n    return 1\n",
                                   encoding="utf-8")
                result = self.check_failure()
                self.assertEqual(result["error"], expected)
                self.assertNotIn("test-secret-suffix", json.dumps(result))

    def test_inline_parser_patterns_never_echo_untrusted_excerpts(self):
        for excerpt in ("$test-secret-pattern$", "_test-secret-pattern_"):
            with self.subTest(excerpt=excerpt):
                self.make_job(f"# Report\n\nUnknown inline pattern {excerpt}.\n")
                result = self.check_failure()
                self.assertEqual(result["error"],
                                 "line 3: unsupported inline Markdown. Use supported inline syntax and single-backtick code spans.")
                self.assertNotIn("test-secret-pattern", json.dumps(result))

    def test_invalid_link_port_does_not_echo_the_parser_exception(self):
        self.make_job("# Report\n\n[Reference](https://example.org:review-secret-port/paper)\n")
        result = self.check_failure()
        self.assertTrue(result["error"].startswith("line 3: Invalid Markdown link URL."))
        self.assertNotIn("review-secret-port", json.dumps(result))

        self.make_job("# Report\n\n[Reference](https://review-secret-user@example.org/paper)\n")
        result = self.check_failure()
        self.assertTrue(result["error"].startswith("line 3: Invalid Markdown link URL."))
        self.assertNotIn("review-secret-user", json.dumps(result))

    def test_invalid_link_diagnostic_uses_the_table_data_row_and_suggests_code(self):
        smiles = "CCCC[N+](CCCC)(CCCC)CCCC.[I-]"
        self.make_job("# Report\n" + "\n" * 90
                      + "| Step | Component | Source |\n| --- | --- | --- |\n"
                      + "| G1 | `CCO` | — |\n"
                      + f"| G2 | {smiles} | [Reference](https://example.org/evidence) |\n")
        result = self.check_failure()
        self.assertTrue(result["error"].startswith("line 95, column 2: Invalid Markdown link URL."))
        self.assertIn("Wrap literal chemical strings in single backticks.", result["error"])
        self.assertNotIn(smiles, json.dumps(result))

    def test_delivers_model_details_without_echoing_an_authored_component(self):
        facts = {"table_contract": "rank-one-five-column-v1", "rows": [{"report_step": "G1",
                 "parrot": {"beam_score": "-0.49027", "solvent1": "CCO", "source_csv_line": 2},
                 "askcos": {"score": 0.3, "component_smiles": ["CCO"], "temperature_c": 50.61,
                            "temperature_k": 323.76, "source_locator": "#/0/candidates/0"}}]}
        self.make_job("# Report\n\n## Parrot rank 1\n\n| Step | Score | Solvent | Reagent | Source |\n"
                      "| --- | --- | --- | --- | --- |\n"
                      "| G1 | -0.100 | CCO, `test-secret-component` | — | CSV line 15 |\n",
                      required_model_results=facts)
        result = self.check_failure()
        self.assertIn("rank-one condition", result["error"])
        rows = result["checker_details"]["condition_row_issues"]
        self.assertTrue(any(row.startswith("Line 7, parrot G1:") and "CSV line 2" in row for row in rows))
        self.assertTrue(any("unexpected component" in row for row in rows))
        self.assertNotIn("test-secret-component", json.dumps(result))

    def test_delivers_missing_condition_artifact_paths_from_the_job_inventory(self):
        paths = [f"targets/{target}/context/raw/{artifact}" for target in ("alpha", "beta")
                 for artifact in ("condition/conditions.csv", "askcos/results.json")]
        self.make_job("# Report\n\nNo raw artifact paths are cited.\n",
                      additional_files={path: b"fixture" for path in paths},
                      required_method_sources={"condition_artifacts": [
                          {"path": path} for path in [*paths, "test-secret-undeclared.json"]
                      ]})
        result = self.check_failure()
        self.assertIn("exact job-relative paths", result["error"])
        self.assertEqual(result["checker_details"], {"missing_condition_artifact_paths": paths})
        self.assertEqual(result["checker_details_truncated_count"], 0)
        self.assertNotIn("test-secret-undeclared", json.dumps(result))

    def test_delivers_exact_missing_model_repository_urls_from_verified_index(self):
        cited = "https://example.org/models/cited"
        missing = ["https://example.org/models/one", "https://example.org/models/two"]
        authored = "https://example.org/wrong?token=test-secret-authored"
        self.make_job(f"# Report\n\n[Route tool]({cited}) and [Wrong repository]({authored}).\n",
                      required_method_sources={"condition_artifacts": [], "models": [
                          {"model": f"Model {index}", "url": url}
                          for index, url in enumerate([cited, *missing])
                      ]})
        result = self.check_failure()
        self.assertIn("clickable", result["error"])
        self.assertIn("exact destinations", result["error"])
        self.assertEqual(result["checker_details"], {"missing_model_repository_links": missing})
        self.assertEqual(result["checker_details_truncated_count"], 0)
        self.assertNotIn(authored, json.dumps(result))

        index = self.job / SECTIONS / "required_method_sources.json"
        index.write_bytes(index.read_bytes() + b" ")
        invalid = self.check_failure(require_checker_details=False)
        self.assertIn("byte count mismatch", invalid["error"])
        self.assertNotIn("checker_details", invalid)
        self.assertTrue(all(url not in json.dumps(invalid) for url in missing))

    def test_filters_unpinned_model_repository_diagnostics_and_bounds_exact_urls(self):
        allowed = [f"https://example.org/models/{index}" for index in range(9)]
        long_url = "https://example.org/" + "x" * 320
        untrusted = "https://example.org/test-secret-unpinned"
        self.make_job("# Report\n\nMissing model repositories.\n",
                      required_method_sources={"condition_artifacts": [], "models": [
                          {"model": f"Model {index}", "url": url}
                          for index, url in enumerate([*allowed, long_url])
                      ]})
        # Preserve the real pinned index loader but simulate an untrusted checker diagnostic.
        checker = self.helper.parent / "public/check_report.py"
        diagnostic = {"status": "fail", "error": untrusted,
                      "missing_model_repository_links": [untrusted, long_url, *allowed, {"url": allowed[0]}]}
        with checker.open("a", encoding="utf-8") as stream:
            stream.write(f"\n\ndef main(args):\n    print(json.dumps({diagnostic!r}))\n    return 1\n")
        result = self.check_failure()
        self.assertEqual(result["checker_details"], {"missing_model_repository_links": allowed[:8]})
        self.assertEqual(result["checker_details_truncated_count"], 2)
        self.assertNotIn(untrusted, json.dumps(result))

    def test_delivers_writer_instruction_line_diagnostics_without_authored_text(self):
        self.make_job("# Report\n\n"
                      "조건표는 table_cells를 그대로 옮긴다. test-secret-draft\n\n"
                      "수율을 확정하지 않는다.\n\n"
                      "선택성 행에 모든 단계의 위치·입체 정보를 다시 모으지 않는다.\n",
                      supplementary_assessment={})
        result = self.check_failure()
        self.assertEqual(result["checker_details"], {"writer_instruction_lines": [3, 7]})
        self.assertIn("drafting instructions", result["error"])
        self.assertIn("scientific finding or limitation", result["error"])
        self.assertNotIn("test-secret-draft", json.dumps(result))

    def test_delivers_literature_lines_and_pinned_values_without_echoing_authored_values(self):
        pinned_url = "https://example.org/patent#page=6"
        self.make_job("# Report\n\n| Step | Source | 기질 관계 | 조건 | 결과·측정 범위 |\n"
                      "| --- | --- | --- | --- | --- |\n"
                      "| L2 | [원문](https://example.org?token=test-secret-url) test-secret-locator | same | test | outcome |\n",
                      literature_crosswalk=[{"step": "L3", "locator": "Example [21–22]", "url": pinned_url}])
        result = self.check_failure()
        self.assertIn("literature crosswalk", result["error"])
        rows = result["checker_details"]["literature_crosswalk_issues"]
        self.assertIn("Line 5: undeclared literature step, locator or URL combination.", rows)
        self.assertIn(f"Missing literature crosswalk row for L3: Example [21–22] ({pinned_url}).", rows)
        self.assertNotIn("test-secret-", json.dumps(result))

    def test_delivers_pinned_literature_conditions_and_omits_authored_values(self):
        url = "https://example.org/patent"
        facts = [{"step": "G2", "locator": "Example 5", "url": url,
                  "conditions_cell_contract": "literal-conditions-v1", "conditions_cell": "DMF, 85 C, 6 h"}]
        text = ("# Report\n\n| Step | Source | 기질 관계 | 조건 | 결과·측정 범위 |\n"
                "| --- | --- | --- | --- | --- |\n"
                f"| G2 | [원문]({url}) Example 5 | same | test-secret-condition | outcome |\n")
        self.make_job(text, literature_crosswalk=facts)
        record = self.check_failure()
        self.assertEqual(record["checker_details"]["literature_crosswalk_issues"], [
            "Line 5: literature conditions cell must match 'DMF, 85 C, 6 h' (G2).",
        ])
        self.assertNotIn("test-secret-condition", json.dumps(record))
        self.make_job(text.replace("| G2 |", "| G2: conditions cell must match test-secret-step |"), literature_crosswalk=facts)
        self.assertNotIn("test-secret-step", json.dumps(self.check_failure()))

    def test_delivers_source_bound_literature_outcome_without_echoing_authored_text(self):
        url = "https://example.org/patent"
        expected = "Isolated yield 87%; HPLC purity >96%"
        self.make_job(
            "# Report\n\n| Step | Source | 기질 관계 | 조건 | 결과·측정 범위 |\n"
            "| --- | --- | --- | --- | --- |\n"
            f"| G2 | [원문]({url}) Example 5 | same | test | test-secret-authored-outcome |\n",
            literature_crosswalk=[{"step": "G2", "locator": "Example 5", "url": url,
                                   "outcome_cell_contract": "literal-outcomes-v1", "outcome_cell": expected}],
        )
        result = self.check_failure()
        self.assertTrue(result["error"].startswith("Required literature crosswalk rows differ from declared facts."))
        self.assertEqual(result["checker_details"], {"literature_crosswalk_issues": [
            f"Line 5: literature outcome cell must match {expected!r} (G2).",
        ]})
        self.assertEqual(result["checker_details_truncated_count"], 0)
        self.assertNotIn("test-secret-authored-outcome", json.dumps(result))

    def test_outcome_diagnostics_require_the_same_declared_row_and_an_actual_mismatch(self):
        url = "https://example.org/patent"
        first = "Isolated yield 87%"
        second = "Recovered-powder HPLC composition 30%"
        legacy = "Legacy outcome"
        crosswalk = [
            {"step": "G2", "locator": f"Example {number}", "url": url, **fields}
            for number, fields in [
                (5, {"outcome_cell_contract": "literal-outcomes-v1", "outcome_cell": first}),
                (6, {"outcome_cell_contract": "literal-outcomes-v1", "outcome_cell": second}),
                (7, {"outcome_cell": legacy}),
            ]
        ]
        text = ("# Report\n\n| Step | Source | 기질 관계 | 조건 | 결과·측정 범위 |\n"
                "| --- | --- | --- | --- | --- |\n"
                f"| G2 | [원문]({url}) Example 5 | same | test | test-secret-authored |\n"
                f"| G2 | [원문]({url}) Example 6 | same | test | {second} |\n"
                f"| G2 | [원문]({url}) Example 7 | same | test | legacy prose |\n")
        self.make_job(text, literature_crosswalk=crosswalk)
        actual = f"Line 5: literature outcome cell must match {first!r} (G2)."
        diagnostic = {"status": "fail", "error": "test-secret-checker-error",
                      "condition_row_issues": [actual], "literature_crosswalk_issues": [
            f"Line 5: literature outcome cell must match {second!r} (G2).",
            f"Line 6: literature outcome cell must match {second!r} (G2).",
            f"Line 7: literature outcome cell must match {legacy!r} (G2).",
            f"Line 5: literature outcome cell must match 'test-secret-unpinned' (G2).",
            actual + " test-secret-suffix",
            actual,
        ]}
        checker = self.helper.parent / "public/check_report.py"
        with checker.open("a", encoding="utf-8") as stream:
            stream.write(f"\n\ndef main(args):\n    print(json.dumps({diagnostic!r}))\n    return 1\n")
        result = self.check_failure()
        self.assertEqual(result["checker_details"], {"literature_crosswalk_issues": [actual]})
        self.assertNotIn("test-secret-", json.dumps(result))

        self.make_job(text.replace("test-secret-authored", first), literature_crosswalk=crosswalk)
        result = self.check_failure()
        self.assertEqual(result["checker_details"], {})
        self.assertNotIn("literature crosswalk", result["error"])
        self.assertNotIn("test-secret-", json.dumps(result))

    def test_delivers_harness_row_and_pinned_denominator(self):
        comparison = {"table_contract": "harness-comparison-three-column-v1", "table_rows": [["Pages", 14, 15]],
                      "coverage": {"literature": {"openCode": 10, "pi": 10, "total": 10}},
                      "coverage_rows": [{"metric": "literature", "table_cells": ["Literature", "10 / 10", "10 / 10"]}]}
        self.make_job("# Report\n\n| 항목 | OpenCode | Pi |\n| --- | --- | --- |\n| Pages | 14 | 15 |\n\n"
                      "| 커버리지 항목 | OpenCode | Pi |\n| --- | --- | --- |\n| Literature | 10 / 10 | 10 / 1",
                      harness_comparison=comparison)
        record = self.check_failure()
        self.assertIn("harness comparison", record["error"])
        self.assertEqual(record["checker_details"]["harness_table_issues"], [
            "Line 9, harness coverage Literature: expected OpenCode '10 / 10' and Pi '10 / 10'.",
        ])

    def test_reserves_slots_when_both_harness_tables_are_missing(self):
        comparison = {
            "table_contract": "harness-comparison-three-column-v1",
            "table_rows": [[f"Summary {i}", i, i] for i in range(8)],
            "coverage": {f"metric_{i}": {"openCode": i, "pi": i, "total": 10} for i in range(10)},
            "coverage_rows": [{"metric": f"metric_{i}", "table_cells": [f"Coverage {i}", f"{i} / 10", f"{i} / 10"]}
                              for i in range(10)],
        }
        self.make_job("# Report\n\nBoth comparison tables are absent.\n", harness_comparison=comparison)
        result = self.check_failure()
        issues = result["checker_details"]["harness_table_issues"]
        self.assertEqual(issues, [f"Missing harness summary row: Summary {i}." for i in range(4)]
                         + [f"Missing harness coverage row: Coverage {i}." for i in range(4)])
        self.assertEqual(result["checker_details_truncated_count"], 10)

    def test_caps_forwarded_line_counts_and_long_row_details(self):
        self.make_job("# Report\n\n" + "https://example.org/citation\n" * 80)
        result = self.check_failure()
        self.assertEqual(result["checker_details"]["coded_link_lines"], list(range(3, 35)))
        self.assertEqual(result["checker_details_truncated_count"], 48)

        self.make_job("# Report\n\nMissing literature table.\n", literature_crosswalk=[
            {"step": "L3", "locator": f"Example {index:02} " + "한" * 4000, "url": "https://example.org"}
            for index in range(12)
        ])
        result = self.check_failure()
        rows = result["checker_details"]["literature_crosswalk_issues"]
        self.assertEqual(len(rows), 8)
        self.assertTrue(all(row.endswith("…") and len(row.encode("utf-8")) <= 320 for row in rows))
        self.assertEqual(result["checker_details_truncated_count"], 12)

    def test_keeps_pinned_corrections_when_all_ten_literature_rows_are_wrong(self):
        template = PROJECT / "examples/enriched/research/facts-template.json"
        facts = json.loads(template.read_bytes())["literature_crosswalk"]
        self.assertEqual(len(facts), 10)
        table = "| Step | Source | 기질 관계 | 조건 | 결과·측정 범위 |\n| --- | --- | --- | --- | --- |\n"
        table += "".join(f"| {row['step']} | [원문](https://example.org/wrong) Wrong locator | same | test | outcome |\n"
                         for row in facts)
        self.make_job("# Report\n\n" + table, literature_crosswalk=facts)
        result = self.check_failure()
        rows = result["checker_details"]["literature_crosswalk_issues"]
        pinned = {f"Missing literature crosswalk row for {row['step']}: {row['locator']} ({row['url']})." for row in facts}
        self.assertEqual(len(rows), 8)
        self.assertEqual(len(set(rows) & pinned), 4)
        self.assertEqual(sum(row.startswith("Line ") for row in rows), 4)
        self.assertEqual(result["checker_details_truncated_count"], 12)


if __name__ == "__main__":
    unittest.main()
