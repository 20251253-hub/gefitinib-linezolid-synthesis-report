import base64
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from docx import Document
from docx.oxml.ns import qn
from pypdf import PdfWriter

from scripts.export_report import PI_GENERATION_SCHEMA, ExportError, check_pdf_pages, export_pdf, markdown_document, verify_manifest


SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "export_report.py"
PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+a6v0AAAAASUVORK5CYII="
)
REPLACEMENT_PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAIAAAABCAIAAAB7QOjdAAAADUlEQVR4nGP4z8AARAAI/gH/xp559wAAAABJRU5ErkJggg=="
)
MARKDOWN = """# 출력 검증

입력 **원문** 8.167과 [근거 문서](https://example.org/evidence(a))입니다.

| 항목 | 값 |
| --- | ---: |
| 조건 \\| 후보 | 8.167 |

![구조 도식](<figure 1.png>)
"""


class ReportExportTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.base = Path(directory.name)
        self.markdown = self.base / "report.md"
        self.markdown.write_text(MARKDOWN, encoding="utf-8")
        self.output = self.base / "report.docx"
        self.manifest = self.base / "generation.json"
        self.transcript = self.base / "transcript.jsonl"
        self.transcript.write_bytes(b'{"fixture": "synthetic transcript"}\n')
        self.image = self.base / "figure 1.png"
        self.image.write_bytes(PNG)
        self.record = {
            "model": "upstage/solar-pro4-260806",
            "markdown_sha256": hashlib.sha256(self.markdown.read_bytes()).hexdigest(),
            "transcript_path": self.transcript.name,
            "transcript_sha256": hashlib.sha256(self.transcript.read_bytes()).hexdigest(),
        }

    def invoke(self, *arguments):
        return subprocess.run(
            [sys.executable, "-B", str(SCRIPT), "--markdown", str(self.markdown),
             "--output", str(self.output), *arguments],
            capture_output=True, text=True, check=False,
        )

    def final(self):
        self.manifest.write_text(json.dumps(self.record), encoding="utf-8")
        return self.invoke("--generation-manifest", str(self.manifest))

    def assert_refused(self, result, message):
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn(message, result.stderr)
        self.assertFalse(self.output.exists())

    def test_valid_final_preserves_document_content_and_layout(self):
        result = self.final()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("Manifest hashes and recorded model identifier checked", result.stdout)
        doc = Document(self.output)
        section = doc.sections[0]
        self.assertAlmostEqual(section.page_width.mm, 210, places=1)
        self.assertAlmostEqual(section.page_height.mm, 297, places=1)
        self.assertEqual(doc.styles["Normal"].element.rPr.rFonts.get(qn("w:eastAsia")), "Malgun Gothic")
        self.assertEqual(doc.paragraphs[0].style.name, "Heading 1")
        self.assertEqual(doc.paragraphs[0].text, "출력 검증")
        self.assertTrue(next(run for run in doc.paragraphs[1].runs if run.text == "원문").bold)
        self.assertIn("8.167", doc.paragraphs[1].text)
        link, = doc.paragraphs[1].hyperlinks
        self.assertEqual(link.text, "근거 문서")
        self.assertEqual(link.url, "https://example.org/evidence(a)")
        self.assertEqual(doc.tables[0].cell(1, 0).text, "조건 | 후보")
        self.assertEqual(doc.tables[0].cell(1, 1).text, "8.167")
        for row in doc.tables[0].rows:
            self.assertIsNotNone(row._tr.trPr.find(qn("w:cantSplit")))
        self.assertIsNotNone(doc.tables[0].rows[0]._tr.trPr.find(qn("w:tblHeader")))
        for cell in doc.tables[0].rows[0].cells:
            self.assertTrue(cell.paragraphs[0].paragraph_format.keep_with_next)
        for cell in doc.tables[0].rows[1].cells:
            self.assertIsNot(cell.paragraphs[0].paragraph_format.keep_with_next, True)
        self.assertEqual(len(doc.inline_shapes), 1)
        self.assertTrue(doc.paragraphs[-1].paragraph_format.keep_with_next)
        self.assertEqual(doc.inline_shapes[0]._inline.docPr.get("descr"), "구조 도식")
        self.assertNotIn("DRAFT", section.header.paragraphs[0].text)
        self.assertIn('w:instr=" PAGE "', section.footer.paragraphs[0]._p.xml)

    def test_raw_github_image_address_resolves_to_the_job_file(self):
        """The writer addresses figures by raw URL so they render on the
        repository page. The export reads the same bytes from the job."""
        figures = self.base / "targets" / "gefitinib" / "figures"
        figures.mkdir(parents=True)
        (figures / "target.png").write_bytes(PNG)
        address = ("https://raw.githubusercontent.com/owner/repo/main/job/"
                   "targets/gefitinib/figures/target.png")
        self.markdown.write_text(f"![표적 구조]({address})\n", encoding="utf-8")
        self.assertEqual(self.invoke("--draft").returncode, 0)
        self.assertEqual(len(Document(self.output).inline_shapes), 1)

    def test_bound_export_binds_the_resolved_job_path_not_the_url(self):
        figures = self.base / "targets" / "gefitinib" / "figures"
        figures.mkdir(parents=True)
        (figures / "target.png").write_bytes(PNG)
        relative = "targets/gefitinib/figures/target.png"
        address = f"https://raw.githubusercontent.com/owner/repo/main/job/{relative}"
        self.markdown.write_text(f"![표적 구조]({address})\n", encoding="utf-8")
        self.record["schema"] = "solar-writer-generation-v1"
        self.record["markdown_sha256"] = hashlib.sha256(self.markdown.read_bytes()).hexdigest()
        self.record["image_sha256"] = {relative: hashlib.sha256(PNG).hexdigest()}
        self.assertEqual(self.final().returncode, 0)
        self.assertEqual(len(Document(self.output).inline_shapes), 1)

    def test_image_address_outside_the_job_prefix_is_still_refused(self):
        self.markdown.write_text("![표적](https://example.org/figure.png)\n", encoding="utf-8")
        self.assert_refused(self.invoke("--draft"), "Image must be a local file path")

    def test_only_image_immediately_after_table_gets_space_before(self):
        table = "| Item | Value |\n| --- | --- |\n| A | B |"
        text = (
            f"{table}\n\n![After table](<figure 1.png>)\n\n"
            "![After image](<figure 1.png>)\n\n"
            f"{table}\n\nIntervening paragraph\n\n"
            "![After paragraph](<figure 1.png>)\n"
        )
        markdown_document(text, self.markdown, draft=False).save(self.output)
        doc = Document(self.output)
        after_table, after_image, intervening, after_paragraph = doc.paragraphs
        self.assertIs(after_table._p.getprevious(), doc.tables[0]._tbl)
        self.assertIs(after_image._p.getprevious(), after_table._p)
        self.assertIs(intervening._p.getprevious(), doc.tables[1]._tbl)
        self.assertIs(after_paragraph._p.getprevious(), intervening._p)
        spacing = after_table._p.pPr.find(qn("w:spacing"))
        self.assertIsNotNone(spacing)
        self.assertEqual(spacing.get(qn("w:before")), "80")
        self.assertIsNone(after_image.paragraph_format.space_before)
        self.assertIsNone(after_paragraph.paragraph_format.space_before)
        self.assertEqual(len({(shape.width, shape.height) for shape in doc.inline_shapes}), 1)
        self.assertEqual([shape._inline.docPr.get("descr") for shape in doc.inline_shapes],
                         ["After table", "After image", "After paragraph"])

    def test_adjacent_tables_keep_separate_grids_and_repeating_headers(self):
        text = "| Predicted | MP |\n| --- | --- |\n| A | 200 |\n\n" \
               "| Measured | Method | Value |\n| --- | --- | --- |\n| A | MP | 190 |\n"
        doc = markdown_document(text, self.markdown, False)
        doc.save(self.output)
        saved = Document(self.output)
        self.assertEqual(len(saved.tables), 2)
        first, second = saved.tables
        self.assertEqual([cell.text for cell in first.rows[0].cells], ["Predicted", "MP"])
        self.assertEqual([cell.text for cell in second.rows[0].cells], ["Measured", "Method", "Value"])
        gap = first._tbl.getnext()
        self.assertEqual(gap.tag, qn("w:p"))
        self.assertIs(gap.getnext(), second._tbl)
        self.assertEqual("".join(gap.itertext()), "")
        for table in saved.tables:
            self.assertIsNotNone(table.rows[0]._tr.trPr.find(qn("w:tblHeader")))
        self.assertEqual([cell.text for cell in second.rows[1].cells], ["A", "MP", "190"])

        separated = markdown_document(text.replace("\n\n| Measured", "\n\nExisting text\n\n| Measured"),
                                      self.markdown, False)
        between = separated.tables[0]._tbl.getnext()
        self.assertEqual(between.tag, qn("w:p"))
        self.assertIs(between.getnext(), separated.tables[1]._tbl)
        self.assertIn("Existing text", "".join(between.itertext()))

    def test_closing_assessment_body_can_split_with_repeating_header(self):
        long_text = "기록된 실험 조건과 한계를 비교한다. " * 75 + "마지막 문장을 유지한다."
        text = (
            "## 방법\n\n"
            "| 항목 | 근거 | 한계 | 확인 |\n"
            "| --- | --- | --- | --- |\n"
            f"| 모델 | 입력 | {long_text} | 범위 |\n\n"
            "## 7. 종합 평가\n\n"
            "| 보조 항목 | 추가한 이유 | 근거와 판단의 한계 | 합성 전 확인사항 |\n"
            "| --- | --- | --- | --- |\n"
            "| 선택성 | 비교 | 검증 전 | 측정 |\n"
            "| 경로 효율성 | 비교 | 검증 전 | 측정 |\n"
            "| 정제 부담 | 비교 | 검증 전 | 측정 |\n"
            f"| 모델 적용 범위 | 평가 | {long_text} | 검증 |\n"
        )
        markdown_document(text, self.markdown, draft=False).save(self.output)
        routine, assessment = Document(self.output).tables
        for row in routine.rows:
            self.assertIsNotNone(row._tr.trPr.find(qn("w:cantSplit")))
        header = assessment.rows[0]
        self.assertIsNotNone(header._tr.trPr.find(qn("w:tblHeader")))
        self.assertIsNotNone(header._tr.trPr.find(qn("w:cantSplit")))
        for row in assessment.rows[1:]:
            self.assertIsNone(row._tr.trPr.find(qn("w:cantSplit")))
            self.assertIsNone(row._tr.trPr.find(qn("w:tblHeader")))
            self.assertTrue(all(cell.paragraphs[0].paragraph_format.keep_with_next is not True
                                for cell in row.cells))
        self.assertEqual(assessment.cell(4, 2).text, long_text)
        self.assertEqual(routine.cell(1, 2).text, long_text)

    def test_unsupported_inline_hints_distinguish_emphasis_and_multiplication(self):
        cases = (
            ("*Figure 1. Target structure.*", "Single-asterisk emphasis is unsupported.",
             "Use a plain caption or **bold**.", "multiplication"),
            ("Point = 3 angstrom * (C2 - Cl1).", "Use the Unicode multiplication sign ×",
             "wrap the entire formula in single backticks", "caption"),
            ("Rate = 2*3*4.", "Use the Unicode multiplication sign ×",
             "wrap the entire formula in single backticks", "caption"),
            ("An unpaired *marker.", "unsupported inline Markdown near '*'",
             "For a literal asterisk, use single backticks.", "formula"),
            ("An unsupported ~~strike~~.", "unsupported inline Markdown near '~~'", None, "caption"),
        )
        for source, expected, hint, unrelated in cases:
            with self.subTest(source=source):
                with self.assertRaises(ExportError) as error:
                    markdown_document(f"# Title\n\n{source}\n", self.markdown, draft=False)
                message = str(error.exception)
                self.assertIn("line 3:", message)
                self.assertIn(expected, message)
                if hint:
                    self.assertIn(hint, message)
                self.assertNotIn(unrelated, message)

    def test_suggested_inline_replacements_render(self):
        source = "# Title\n\nFigure 1. Target structure.\n\n**Figure 2.** Target structure.\n\nRate = `2*3` = 2 × 3."
        document = markdown_document(source, self.markdown, draft=False)
        self.assertEqual(document.paragraphs[1].text, "Figure 1. Target structure.")
        self.assertTrue(document.paragraphs[2].runs[0].bold)
        self.assertEqual(document.paragraphs[3].text, "Rate = 2*3 = 2 × 3.")

    def test_draft_has_repeating_header_label(self):
        result = self.invoke("--draft")
        self.assertEqual(result.returncode, 0, result.stderr)
        header = Document(self.output).sections[0].header.paragraphs[0].text
        self.assertIn("DRAFT", header)
        self.assertIn("Solar 최종본 아님", header)

    def test_refuses_other_model_even_with_matching_hashes(self):
        self.record["model"] = "upstage/solar-pro3"
        self.assert_refused(self.final(), "accepted Solar Pro 4 identifier")

    def test_refuses_changed_markdown(self):
        self.markdown.write_bytes(self.markdown.read_bytes() + b"\nChanged after generation.")
        self.assert_refused(self.final(), "Markdown SHA-256 mismatch")

    def test_bound_final_refuses_replacement_image_and_accepts_original_bytes(self):
        self.record["schema"] = "solar-writer-generation-v1"
        self.record["image_sha256"] = {self.image.name: hashlib.sha256(PNG).hexdigest()}
        self.image.write_bytes(REPLACEMENT_PNG)
        self.assert_refused(self.final(), "image SHA-256 mismatch")
        self.image.write_bytes(PNG)
        result = self.final()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(len(Document(self.output).inline_shapes), 1)

    def test_writer_manifest_requires_exact_image_inventory(self):
        self.record["schema"] = "solar-writer-generation-v1"
        self.assert_refused(self.final(), "image_sha256 must map image paths")
        self.record["image_sha256"] = {}
        self.assert_refused(self.final(), "image paths do not match the Markdown")

    def pi_fixture(self):
        for folder in ("job", "sessions", "evidence"):
            (self.base / folder).mkdir()
        self.markdown = self.markdown.rename(self.base / "job/report.md")
        self.image = self.image.rename(self.base / "job" / self.image.name)
        self.transcript = self.transcript.rename(self.base / "sessions/session.jsonl")
        events = self.base / "evidence/events.jsonl"
        events.write_bytes(b'{"type":"session","id":"synthetic"}\n')
        job_manifest = self.base / "job/job-manifest.json"
        job_manifest.write_bytes(b'{"fixture":true}\n')
        self.record.update(
            schema=PI_GENERATION_SCHEMA, harness="pi", model="solar-pro4", provider="upstage-direct",
            api="openai-completions", thinking="high", transcript_path="sessions/session.jsonl",
            events_sha256=hashlib.sha256(events.read_bytes()).hexdigest(),
            job_manifest_sha256=hashlib.sha256(job_manifest.read_bytes()).hexdigest(),
            image_sha256={self.image.name: hashlib.sha256(PNG).hexdigest()},
        )
        return events, job_manifest

    def test_pi_export_binds_all_run_artifacts_and_exports_docx_offline(self):
        events, job_manifest = self.pi_fixture()
        for path, replacement, message in (
            (self.markdown, b"changed", "Markdown SHA-256 mismatch"),
            (self.transcript, b"changed", "transcript is empty or has a SHA-256 mismatch"),
            (events, b"changed", "Pi event log is empty or has a SHA-256 mismatch"),
            (job_manifest, b"changed", "Pi job manifest is empty or has a SHA-256 mismatch"),
            (self.image, REPLACEMENT_PNG, "image SHA-256 mismatch"),
        ):
            with self.subTest(path=path.name):
                original = path.read_bytes()
                path.write_bytes(replacement)
                self.assert_refused(self.final(), message)
                path.write_bytes(original)
        result = self.final()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(len(Document(self.output).inline_shapes), 1)

    def test_pi_export_requires_pi_identity_schema_and_image_binding(self):
        self.pi_fixture()
        self.record["provider"] = "upstage"
        self.assert_refused(self.final(), "Invalid Pi generation model")
        self.record["provider"] = "upstage-direct"
        del self.record["schema"]
        self.assert_refused(self.final(), "Pi generation requires its dedicated manifest schema")
        self.record["schema"] = PI_GENERATION_SCHEMA
        del self.record["image_sha256"]
        self.assert_refused(self.final(), "image_sha256 must map image paths")

    def test_pi_refuses_out_of_scope_transcript_before_reading_it(self):
        self.pi_fixture()
        read = Path.read_bytes
        for name in ("other/session.jsonl", "sessions/nested/session.jsonl", "sessions/../other/session.jsonl"):
            with self.subTest(name=name):
                outside = (self.base / name).resolve()
                outside.parent.mkdir(parents=True, exist_ok=True)
                outside.write_bytes(self.transcript.read_bytes())
                self.record["transcript_path"] = name
                self.manifest.write_text(json.dumps(self.record), encoding="utf-8")

                def guarded_read(path):
                    self.assertNotEqual(path, outside, "Read a transcript outside the Pi sessions directory")
                    return read(path)

                with patch.object(Path, "read_bytes", guarded_read):
                    with self.assertRaisesRegex(ExportError, "session JSONL in the run"):
                        verify_manifest(self.manifest.resolve(), self.markdown.resolve(), self.markdown.read_bytes())

    def test_refuses_changed_or_missing_transcript(self):
        self.transcript.write_bytes(b"changed")
        self.assert_refused(self.final(), "transcript is empty or has a SHA-256 mismatch")
        self.transcript.unlink()
        self.assert_refused(self.final(), "transcript.jsonl")

    def test_refuses_missing_image_in_draft_or_final(self):
        self.image.unlink()
        self.assert_refused(self.invoke("--draft"), "image does not exist")
        self.assert_refused(self.final(), "image does not exist")

    def test_refuses_unsupported_blocks_and_inconsistent_table(self):
        cases = (
            ("~~~\nuntouched data\n~~~", "unsupported Markdown block"),
            ("\x60\x60\x60\nuntouched data\n\x60\x60\x60", "Fenced code is unsupported"),
            ("원문에 \x60중요한\n코드\x60 포함", "single backticks"),
            ("원문에 \x60\x60중요한 코드\x60\x60 포함", "single backticks"),
            ("- Parent\n  - Child", "nested or indented lists"),
            ("1. Parent\n    2. Child", "nested or indented lists"),
            ("1. - Same-line nested item", "nested or indented lists"),
            ("- First line\ncontinued text", "one source line"),
            ("| A | B |\n| --- | --- |\n| 0 |", "malformed table row"),
            ("| A | B |\n| --- | --- |\n| 0 | 1 |\nambiguous continuation", "missing blank line"),
            ("| A | B |\n| --- | --- |\n| 0 | 1 |\n\n| 2 | 3 |", "malformed table"),
        )
        for fragment, message in cases:
            with self.subTest(fragment=fragment):
                self.markdown.write_text(fragment, encoding="utf-8")
                self.assert_refused(self.invoke("--draft"), message)

    def test_inline_literal_preserves_chemical_text_and_adjacent_links(self):
        smiles = r"[Cu]I.N[C@H](C)/C=C\C"
        literal = f"\x60{smiles}\x60"
        self.markdown.write_text(
            "# Structures\n\n"
            f"[Left](https://example.org/left){literal}[Right](https://example.org/right) "
            f"then \x60{smiles}  _*\x60.\n\n"
            "| Name | Text |\n| --- | --- |\n| CXSMILES | \x60C |$label$|\x60 |\n",
            encoding="utf-8",
        )
        result = self.invoke("--draft")
        self.assertEqual(result.returncode, 0, result.stderr)
        doc = Document(self.output)
        paragraph = doc.paragraphs[1]
        self.assertEqual(paragraph.text, f"Left{smiles}Right then {smiles}  _*.")
        literal_runs = [run for run in paragraph.runs if run.font.name == "Consolas"]
        self.assertEqual([run.text for run in literal_runs], [smiles, f"{smiles}  _*"])
        self.assertEqual([(link.text, link.url) for link in paragraph.hyperlinks], [
            ("Left", "https://example.org/left"), ("Right", "https://example.org/right"),
        ])
        self.assertEqual(doc.tables[0].cell(1, 1).text, "C |$label$|")

    def test_table_inline_errors_use_physical_row_and_column(self):
        smiles = "CCCC[N+](CCCC)(CCCC)CCCC.[I-]"
        source = "https://example.org/evidence#page=6"
        report = ("# Report\n" + "\n" * 90
                  + "| Step | Component | Source |\n| --- | --- | --- |\n"
                  + "| G1 | `CCO` | — |\n"
                  + f"| G2 | {smiles} | [Reference]({source}) |\n")
        self.markdown.write_text(report, encoding="utf-8")
        result = self.invoke("--draft")
        self.assert_refused(result, "line 95, column 2: expected an HTTP(S) link")
        self.assertNotIn(smiles, result.stderr)

        bad_header = report.replace("| Component |", "| [Reference](https://example.org:review-secret-port/paper) |")
        self.markdown.write_text(bad_header, encoding="utf-8")
        result = self.invoke("--draft")
        self.assert_refused(result, "line 92, column 2: expected an HTTP(S) link")
        self.assertNotIn("review-secret-port", result.stderr)

        self.markdown.write_text(report.replace(smiles, f"`{smiles}`"), encoding="utf-8")
        result = self.invoke("--draft")
        self.assertEqual(result.returncode, 0, result.stderr)
        table = Document(self.output).tables[0]
        runs = table.cell(2, 1).paragraphs[0].runs
        self.assertEqual([(run.text, run.font.name) for run in runs], [(smiles, "Consolas")])
        links = table.cell(2, 2).paragraphs[0].hyperlinks
        self.assertEqual([(link.text, link.url) for link in links], [("Reference", source)])

    def test_flat_lists_preserve_markers_text_and_authored_numbers(self):
        self.markdown.write_text(
            "# References\n\n"
            "- [First](https://example.org/first) \x60[Cu]I\x60\n"
            "+  Second\n"
            "* Third\n\n"
            "7. Seventh\n"
            "03) Third **as authored**\n"
            "7. Repeated number\n\n"
            "A separate paragraph.\n",
            encoding="utf-8",
        )
        result = self.invoke("--draft")
        self.assertEqual(result.returncode, 0, result.stderr)
        doc = Document(self.output)
        items = doc.paragraphs[1:-1]
        self.assertEqual([p.text for p in items], [
            "- First [Cu]I", "+  Second", "* Third", "7. Seventh",
            "03) Third as authored", "7. Repeated number",
        ])
        self.assertTrue(all(p.style.name == "List Paragraph" for p in items))
        self.assertEqual(items[0].hyperlinks[0].url, "https://example.org/first")
        self.assertEqual(doc.paragraphs[-1].text, "A separate paragraph.")

    def test_scientific_tables_allocate_space_without_changing_cells(self):
        headers = [
            "단계 | 점수 | 용매 | 촉매·시약 슬롯 | 출처",
            "단계 | 점수 | 역할 미확정 성분 | 온도 °C/K | 출처",
            "단계 | 원문·위치 | 기질 관계 | 조건 | 결과·측정 범위",
            "A | B | C | D | E",
            "Step | Source | Method | Value | Notes",
        ]
        self.markdown.write_text("\n\n".join(
            f"| {header} |\n| --- | --- | --- | --- | --- |\n| G1 | 0.384785 | `CCO` | value | source |"
            for header in headers), encoding="utf-8")
        result = self.invoke("--draft")
        self.assertEqual(result.returncode, 0, result.stderr)
        doc = Document(self.output)
        available = doc.sections[0].page_width.twips - doc.sections[0].left_margin.twips - doc.sections[0].right_margin.twips
        sizes = [[column.width.twips for column in table.columns] for table in doc.tables]
        self.assertTrue(all(sum(widths) == available for widths in sizes))
        self.assertGreater(sizes[0][3], sizes[0][2])
        self.assertGreater(sizes[1][2], sizes[1][3])
        self.assertTrue(all(widths[0] < min(widths[1:]) for widths in sizes[:3]))
        # Tables the profiles do not name are sized from what their cells hold,
        # so a step label no longer claims as much width as a long value.
        for widths in sizes[3:]:
            self.assertGreater(widths[1], widths[0])
            self.assertGreater(max(widths) - min(widths), 4)
        for table in doc.tables:
            self.assertEqual([cell.text for cell in table.rows[1].cells], ["G1", "0.384785", "CCO", "value", "source"])

    def test_pdf_page_limit_accepts_twenty_and_refuses_twenty_one(self):
        pdf = self.base / "page-count.pdf"
        writer = PdfWriter()
        for _ in range(20):
            writer.add_blank_page(width=595, height=842)
        writer.write(pdf)
        self.assertEqual(check_pdf_pages(pdf), 20)
        writer.add_blank_page(width=595, height=842)
        writer.write(pdf)
        with self.assertRaisesRegex(ExportError, "21 pages"):
            check_pdf_pages(pdf)

    def test_pdf_refuses_docx_mutation_before_publishing(self):
        self.output.write_bytes(b"fixture DOCX bytes")
        pdf = self.base / "report.pdf"

        def convert(args, *, check):
            docx = Path(args[args.index("-Docx") + 1])
            docx.write_bytes(b"changed during conversion")
            writer = PdfWriter()
            writer.add_blank_page(width=595, height=842)
            writer.write(Path(args[args.index("-Pdf") + 1]))
            return subprocess.CompletedProcess(args, 0)

        with patch("scripts.export_report.subprocess.run", convert):
            with self.assertRaisesRegex(ExportError, "DOCX changed during PDF conversion"):
                export_pdf(self.output, pdf)
        self.assertFalse(pdf.exists())
        self.assertEqual(self.output.read_bytes(), b"fixture DOCX bytes")

    def test_pdf_converts_exact_staged_docx_and_binds_published_docx(self):
        original = b"fixture DOCX bytes"
        digest = hashlib.sha256(original).hexdigest()
        pdf = self.base / "report.pdf"
        self.output.write_bytes(b"changed before converter")
        with patch("scripts.export_report.subprocess.run") as convert:
            with self.assertRaisesRegex(ExportError, "DOCX changed before PDF conversion"):
                export_pdf(self.output, pdf, expected_docx_sha256=digest)
            convert.assert_not_called()

        for change_published in (True, False):
            with self.subTest(change_published=change_published):
                self.output.write_bytes(original)

                def convert(args, *, check):
                    staged = Path(args[args.index("-Docx") + 1])
                    self.assertNotEqual(staged, self.output)
                    self.assertEqual(staged.read_bytes(), original)
                    if change_published:
                        self.output.write_bytes(b"changed during converter")
                    writer = PdfWriter()
                    writer.add_blank_page(width=595, height=842)
                    writer.write(Path(args[args.index("-Pdf") + 1]))
                    return subprocess.CompletedProcess(args, 0)

                with patch("scripts.export_report.subprocess.run", convert):
                    if change_published:
                        with self.assertRaisesRegex(ExportError, "DOCX changed during PDF conversion"):
                            export_pdf(self.output, pdf, expected_docx_sha256=digest)
                        self.assertFalse(pdf.exists())
                    else:
                        self.assertEqual(export_pdf(self.output, pdf, expected_docx_sha256=digest), 1)
                        self.assertEqual(check_pdf_pages(pdf), 1)
