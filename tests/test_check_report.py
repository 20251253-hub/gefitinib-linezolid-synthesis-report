import base64
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from scripts.check_report import condition_row_issues, literature_facts, measured_property_diagnostic, measured_property_display
from scripts.check_report import ENRICHED_DISPLAYS


SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "check_report.py"
LITERATURE_SECTION = "report-facts/research-sections/literature_crosswalk.json"
HARNESS_SECTION = "report-facts/research-sections/harness_comparison.json"
METHOD_SECTION = "report-facts/research-sections/required_method_sources.json"
ASSESSMENT_SECTION = "report-facts/research-sections/supplementary_assessment.json"
MODEL_REPOSITORIES = (
    ("AiZynthFinder", "https://github.com/MolecularAI/aizynthfinder"),
    ("Parrot", "https://github.com/wangxr0526/Parrot"),
    ("ASKCOS v2 context recommender", "https://gitlab.com/mlpds_mit/askcosv2/context_recommender"),
    ("Yield-BERT (rxn_yields checkpoint)", "https://github.com/rxn4chemistry/rxn_yields"),
    ("DRFP", "https://github.com/reymond-group/drfp"),
)
PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+a6v0AAAAASUVORK5CYII="
)
MARKDOWN = """# Report

A **result** with an [inline source](https://example.org/method).

| Parameter | Value |
| --- | ---: |
| pKa | 8.167 |

![Structure](<figure 1.png>)
"""


class CheckReportTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.folder = Path(directory.name)
        self.markdown = self.folder / "report.md"
        self.markdown.write_text(MARKDOWN, encoding="utf-8-sig")
        self.image = self.folder / "figure 1.png"
        self.image.write_bytes(PNG)

    def invoke(self, *arguments):
        result = subprocess.run(
            [sys.executable, str(SCRIPT), "--markdown", str(self.markdown), *arguments],
            capture_output=True, text=True, check=False,
        )
        self.assertEqual(result.stderr, "")
        return result.returncode, json.loads(result.stdout)

    def write_literature_facts(self, records, *, declared=True):
        return self.write_research_facts(LITERATURE_SECTION, {"literature_crosswalk": records}, declared=declared)


    def test_enriched_selectivity_requires_before_workup_mixture_and_future_measurement(self):
        from scripts.check_report import matches_selectivity_ratio

        for cell in (
            "후처리 전 반응 혼합물에서 14′/14를 정량한다.",
            "반응 후처리 전 혼합물에서 14′/14를 정량한다.",
            "반응 후처리 전 혼합물에서 14′/14(gefitinib) 정량 생성물 비율을 측정할 것을 제안한다. "
            "분자는 14′, 분모는 14이며 시료는 Sousa Table II.4 entry 1의 반응 후처리 전 혼합물이다. "
            "분리 수율은 다른 종점이므로 생성물 비율 검증에 사용할 수 없다.",
            "반응액을 후처리 전에 채취해 14'/14를 측정한다.",
            "작업 후처리 전 반응액을 채취한다. 분자는 14′, 분모는 14 (게피티닙)로 하여 그 비를 정량한다.",
            "Quantify 14′/14 in the reaction mixture before workup.",
            "후처리 전 반응 혼합물의 14′/14 정량을 제안한다.",
            "후처리 전 반응 혼합물에서 14′/14를 정량해 선택성을 확인한다.",
            "후처리 전 반응액에서 14′/14를 정량하여 목표·경쟁 생성물의 비를 비교한다.",
            "후처리 전 반응 혼합물에서 14′/14를 정량한다. 분자는 14′ / 분모는 14이다.",
        ):
            with self.subTest(cell=cell):
                self.assertTrue(matches_selectivity_ratio(cell, "14′", "14", "gefitinib"))
        for cell in (
            "정제한 결정에서 14′/14를 정량한다.",
            "반응 후처리 후 혼합물에서 14′/14를 정량한다.",
            "반응 후처리 전 혼합물에서 14/14′를 정량한다.",
            "반응 후처리 전 혼합물에서 14′/14를 정량하여 8:1을 얻었다.",
            "반응 후처리 전 결정에서 14′/14를 정량한다.",
            "반응 후처리 전 혼합물이 아니라 정제한 결정에서 14′/14를 정량한다.",
            "반응 후처리 전 혼합물 대신 후처리 후 혼합물에서 14′/14를 측정한다.",
            "반응 후처리 전 혼합물에서 말고 정제한 결정에서 14′/14를 정량한다.",
            "후처리 전 반응 혼합물에서 14′/14를 정량한 결과는 8:1이었다.",
            "후처리 전 반응 혼합물에서 14′/14를 정량하여 얻은 값은 8:1이었다.",
            "후처리 전 반응 혼합물에서 14′/14를 정량하여 8:1을 얻었다.",
            "후처리 전 반응 혼합물에서 14′/14를 정량해 8:1을 얻었다.",
            "후처리 전 반응 혼합물에서 14′/14를 정량하며 8:1을 얻었다.",
            "후처리 전 반응 혼합물에서 14′/14를 정량하여 8:1을 얻었다. 다른 변환을 확인한다.",
            "후처리한 반응액에서 14′/14를 정량한다.",
            "후처리 전 반응 혼합물에서 14′/14를 측정한 결과 8:1로 나타났다.",
            "후처리 전 반응 혼합물. 14′/14.",
            "We did not measure 14′/14 in the reaction mixture before workup.",
            "반응 혼합물 후처리 전 시료에서 14′과 14의 정량 생성물 비율을 측정한다. "
            "분자는 14′/14, 시료는 후처리 전 반응 혼합물로 한다.",
            "Quantify 14′/14 in the reaction mixture before workup. Numerator: 14'/14.",
        ):
            with self.subTest(cell=cell):
                self.assertFalse(matches_selectivity_ratio(cell, "14′", "14", "gefitinib"))

    def test_enriched_selectivity_requires_an_affirmative_nominal_proposal(self):
        from scripts.check_report import matches_selectivity_ratio

        mixture = "후처리 전 반응액의 14′/14"
        for cell in (
            f"{mixture} 측정 제안. 대조 시료도 필요하다.",
            f"{mixture} 정량 제안",
            f"{mixture} 분석 제안; 별도 대조군 포함.",
            f"과거 문헌은 비교 자료다. {mixture} 측정 제안.",
            f"기존 제안은 철회했다. {mixture} 측정 제안.",
            "14′/14 (gefitinib) 비율은 후처리 전 반응 혼합물에서 측정 제안. 분자 14′, 분모 14.",
            "후처리 전 반응액에서 분자 14′, 분모 14(게피티닙)의 비율 정량 제안.",
            "후처리 전 반응액에서 분모는 게피티닙(14), 분자는 14′로 하여 분석 제안.",
        ):
            with self.subTest(cell=cell):
                self.assertTrue(matches_selectivity_ratio(cell, "14′", "14", "gefitinib"))
        for cell in (
            f"{mixture} 측정 제안?",
            f"{mixture} 미측정 제안.",
            f"{mixture} 측정 제안은 하지 않는다.",
            f"{mixture} 측정 제안 없음.",
            f"{mixture} 분석 제안 철회.",
            f"{mixture} 정량 제안. 이 제안은 철회했다.",
            f"{mixture} 측정 제안. 이후 철회했다.",
            f"{mixture}에 대한 이미 철회된 정량 제안.",
            f"{mixture} 측정 제안. 이 제안은 채택하지 않았다.",
            f"{mixture}에 대한 문헌의 과거 측정 제안.",
            f"{mixture} 분석 제안. 이 제안은 과거의 기록이다.",
            f"{mixture} 측정 제안이 있었다.",
            f"{mixture} 측정 제안. 이미 측정을 완료했다.",
            "후처리 전 반응액의 14′/14를 측정한 결과 8:1이었다. 측정 제안.",
            f"{mixture} 측정 제안. 14′/14 = 1.23.",
            f"{mixture}는 미측정. 온도 측정 제안.",
            f"{mixture}는 미측정, 온도 측정 제안.",
            f"{mixture}는 미측정이며 온도 측정 제안.",
            "후처리 전 반응액은 보관했다. 정제한 결정에서 14′/14 측정 제안.",
            "후처리 전 반응액을 보관하고 정제한 결정에서 14′/14 측정 제안.",
            "후처리 후 반응액의 14′/14 분석 제안.",
            "정제한 결정에서 14′/14 분석 제안.",
            "후처리 전 반응액의 14/14′ 측정 제안.",
            "후처리 전 반응액의 14′/(14 + 14′) 측정 제안.",
        ):
            with self.subTest(cell=cell):
                self.assertFalse(matches_selectivity_ratio(cell, "14′", "14", "gefitinib"))

    def test_enriched_selectivity_short_preworkup_phrase_stays_bound_to_mixture_and_ratio(self):
        from scripts.check_report import matches_selectivity_ratio

        for ending in ("측정한다", "측정을 제안한다", "측정할 것을 제안한다", "측정 제안"):
            for proposal in (
                "후처리 전 혼합물에서 14′/14를",
                "후처리 전 혼합물의 14′/14 비율을",
                "14′/14 (gefitinib) 방향의 정량 생성물 비율을 후처리 전 혼합물에서",
            ):
                with self.subTest(proposal=proposal, ending=ending):
                    self.assertTrue(matches_selectivity_ratio(f"{proposal} {ending}.", "14′", "14", "gefitinib"))
            for proposal in (
                "후처리 후 혼합물에서 14′/14를",
                "혼합물에서 14′/14를",
                "후처리 전 결정에서 14′/14를",
                "후처리 전 정제 혼합물에서 14′/14를",
                "정제한 후처리 전 혼합물에서 14′/14를",
                "후처리 전 혼합물은 보관했다. 정제한 결정에서 14′/14를",
                "후처리 전 혼합물을 보관하고 정제한 결정에서 14′/14를",
                "후처리 전 혼합물에서 말고 정제한 결정에서 14′/14를",
                "후처리 전 혼합물에서 14′/14는 미측정이며 온도를",
                "후처리 전 혼합물에서 14/14′를",
            ):
                with self.subTest(proposal=proposal, ending=ending):
                    self.assertFalse(matches_selectivity_ratio(f"{proposal} {ending}.", "14′", "14", "gefitinib"))
        for cell in (
            "후처리 전 혼합물에서 14′/14를 측정할 계획이 없다.",
            "후처리 전 혼합물에서 14′/14를 측정했다.",
            "후처리 전 혼합물에서 14′/14를 측정 제안. 이후 철회했다.",
            "후처리 전 혼합물에서 14′/14를 측정한다. 이 제안은 철회했다.",
        ):
            with self.subTest(cell=cell):
                self.assertFalse(matches_selectivity_ratio(cell, "14′", "14", "gefitinib"))

    def test_enriched_selectivity_parenthetical_proposal_binds_ordered_ratio_and_sample(self):
        from scripts.check_report import matches_selectivity_ratio

        proposal = "14′/14 비율 측정 제안(분자 14′, 분모 14·gefitinib; 반응 혼합물, 후처리 전 시료)"
        self.assertTrue(matches_selectivity_ratio(proposal + ". 문헌값 미보고.", "14′", "14", "gefitinib"))
        for cell in (
            proposal.replace("14′/14", "14/14′"),
            proposal.replace("분자 14′, 분모 14", "분자 14, 분모 14′"),
            proposal.replace("gefitinib", "linezolid"),
            proposal.replace("반응 혼합물", "정제한 결정"),
            proposal.replace("반응 혼합물", "정제한 반응 혼합물"),
            proposal.replace("반응 혼합물", "혼합물"),
            proposal.replace("후처리 전", "후처리 후"),
            proposal.replace("; 반응 혼합물, 후처리 전 시료)", "). 반응 혼합물, 후처리 전 시료."),
            proposal.replace("측정 제안", "측정 제안 없음"),
            proposal + ". 이후 철회했다.",
            proposal + ". 이미 측정을 완료했다.",
            proposal + ". 14′/14 = 1.23.",
        ):
            with self.subTest(cell=cell):
                self.assertFalse(matches_selectivity_ratio(cell, "14′", "14", "gefitinib"))

    def test_g2_source_labels_keep_the_proposal_and_separate_experiment_distinct(self):
        from scripts.check_report import ENRICHED_DISPLAYS, enriched_table_issues

        spec = ENRICHED_DISPLAYS["course_sources"]
        first, second = "https://example.org/a", "https://example.org/b"
        expected = [{"id": "G2", "table_cells": [
            "G2", "Recorded level", f"[Sousa 그림 II.11 (제안 도식)]({first}) · [Knesl (별도 실험)]({second})",
        ]}]

        def issues(left, right):
            lines = [f"### {spec[1]}", "| 단계 | 근거 수준 | 원문 |", "| --- | --- | --- |",
                     f"| G2 | Recorded level | [{left}]({first}) · [{right}]({second}) |"]
            return enriched_table_issues(lines, [(0, 3, spec[1])], [1], "course_sources", spec, expected)

        self.assertEqual(issues("Sousa의 기전 제안", "Knesl 등의 별개 실험"), [])
        self.assertEqual(issues("Fig. II.11", "별도 실험 원문"), [])
        self.assertEqual(issues("원문 A", "원문 B"), [])
        self.assertEqual(issues("Knesl (별도 실험)", "Sousa 그림 II.11"), [
            {"display": "course_sources", "row": 1, "code": "cell_mismatch", "line": 4, "column": 3},
        ])
        self.assertTrue(issues("Knesl의 자료", "Sousa의 원문"))
        self.assertEqual(issues("Sousa 별도 실험", "Knesl 제안 도식"), [
            {"display": "course_sources", "row": 1, "code": "cell_mismatch", "line": 4, "column": 3},
        ])

    def test_enriched_prose_period_preserves_legacy_and_protected_cells(self):
        from scripts.check_report import enriched_table_issues

        # These are the authored values from 187. Each pinned value adds one final period.
        actual = {
            "current_yield_scope": {
                "submitted_form": "반응물과 생성물을 모두 포함한 반응 SMILES",
                "order_and_metadata": "제출된 성분 순서 그대로 채점. 실험 조건과 규모는 미기록. 순서 교환 대조는 별도 실행",
                "percent_scope": "무차원 정규화 출력과 별개로, 절단하지 않은 환산 백분율에만 0–100% 범위를 적용. 기록된 범위 이탈: 없음",
            },
            "uspto_control": {
                "evaluation_unit": "저장된 체크포인트를 사용한 시험 행 1건의 추론",
                "values": "라벨 64.8% · 예측 47.74% · 예측−라벨 -17.06 백분율포인트",
            },
            "drfp_control": {
                "counts": "훈련 524행 · 홀드아웃 220행 (136개 생성물 그룹)",
                "metrics": "MAE 24.7259 백분율포인트 · 훈련 평균 기준선 MAE 26.5276 백분율포인트 · R² 0.0191",
                "overlap": "훈련·홀드아웃 간 생성물 그룹 중복 0 · 훈련·홀드아웃 간 정확한 반응 중복 0",
            },
        }
        schemas = {"current_yield_scope": "current-yield-scope-table-v2", "uspto_control": "uspto-control-table-v2",
                   "drfp_control": "drfp-control-table-v2"}

        def issues(display, cells, *, schema, endings=None):
            spec = ENRICHED_DISPLAYS[display]
            endings = endings or {}
            expected = [{"id": key, "table_cells": [key, actual[display].get(key, text) + endings.get(key, ".")]}
                        for key, text in cells.items()]
            lines = [f"### {spec[1]}", "| 항목 | 기록 |", "| --- | --- |",
                     *(f"| {key} | {text} |" for key, text in cells.items())]
            return enriched_table_issues(lines, [(0, 3, spec[1])], [1], display, spec, expected,
                                         display_schema=schema)

        for display, cells in actual.items():
            with self.subTest(display=display):
                self.assertEqual(issues(display, cells, schema=ENRICHED_DISPLAYS[display][0]), [
                    {"display": display, "row": index, "code": "cell_mismatch", "line": index + 3, "column": 2}
                    for index in range(1, len(cells) + 1)
                ])
                self.assertEqual(issues(display, cells, schema=schemas[display]), [])
                self.assertEqual(issues(display, {key: text + "." for key, text in cells.items()},
                                        schema=schemas[display]), [])

        for display, row, old, new in (
            ("uspto_control", "values", "-17.06", "+17.06"),
            ("uspto_control", "values", "47.74", "47.75"),
            ("drfp_control", "metrics", "백분율포인트", "%"),
            ("current_yield_scope", "order_and_metadata", "채점.", "채점"),
            ("drfp_control", "counts", "그룹)", "그룹).."),
            ("current_yield_scope", "submitted_form", "SMILES", "`SMILES`"),
        ):
            with self.subTest(display=display, row=row, edit=new):
                cells = dict(actual[display])
                cells[row] = cells[row].replace(old, new, 1)
                self.assertNotEqual(cells[row], actual[display][row])
                [issue] = issues(display, cells, schema=schemas[display])
                self.assertEqual((issue["code"], issue["column"]), ("cell_mismatch", 2))

        display = "uspto_control"
        cells = {**actual[display], "dataset_row": "Official source row"}
        [issue] = issues(display, cells, schema=schemas[display])
        self.assertEqual((issue["row"], issue["column"]), (3, 2))
        [issue] = issues(display, {**actual[display], "values": actual[display]["values"] + "."},
                         schema=schemas[display], endings={"values": ".."})
        self.assertEqual((issue["row"], issue["column"]), (2, 2))
        for display, row, prose in (
            ("uspto_control", "scope", "공개 홀드아웃에서 추론과 환산을 확인한 단일 대조. 표적 단계의 정확도는 검증되지 않았다"),
            ("drfp_control", "fit", "생성물 연결성 단위 그룹 홀드아웃 1회. 원본 CSV의 훈련 행으로만 고정 적합 1회. "
             "튜닝·홀드아웃 재적합·표적 예측 없음"),
            ("drfp_control", "scope", "유사 골격이나 출발 물질은 분할을 가로지를 수 있다. 표적 약물의 정확도는 검증되지 않았다"),
        ):
            with self.subTest(display=display, row=row):
                actual[display][row] = prose
                self.assertEqual(len(issues(display, {row: prose}, schema=ENRICHED_DISPLAYS[display][0])), 1)
                self.assertEqual(issues(display, {row: prose}, schema=schemas[display]), [])
                self.assertEqual(len(issues(display, {row: prose.replace(".", "", 1)}, schema=schemas[display])), 1)
                del actual[display][row]

        display, row = "uspto_control", "values"
        for protected in ("47.74", "https://example.org/source", "공개 자료 https://example.org/source",
                          "grants_19", "`CC(C)O`", "CC(C)O", "공개 자료 [원문](https://example.org/source)"):
            with self.subTest(protected=protected):
                actual[display][row] = protected
                [issue] = issues(display, {row: protected}, schema=schemas[display])
                self.assertEqual((issue["code"], issue["column"]), ("cell_mismatch", 2))
                self.assertEqual(issues(display, {row: protected + "."}, schema=schemas[display]), [])

    def test_enriched_display_diagnostic_is_opt_in_and_checks_facts(self):
        from scripts.check_report import enriched_display_diagnostic

        assessed = {"criteria": {"selectivity": {"label": "선택성", "proposed_check": {
            "status": "future_proposal", "numerator_product": "14′", "denominator_product": "14",
            "denominator_product_identity": "gefitinib", "sample_basis": "reaction_mixture_before_workup",
        }, "representative_case": {"product_pair": {
            "numerator_product": {"source_label": "14′"},
            "denominator_product": {"source_label": "14", "identity": "gefitinib"},
        }}}}}
        assessed["criteria"].update({"route_efficiency": {"label": "경로 효율"},
                                     "purification_burden": {"label": "정제 부담"},
                                     "model_applicability": {"label": "모델 적용 범위"}})
        assessed["closing_layout_contract"] = "assessment-table-single-sentence-v1"
        self.write_research_facts(ASSESSMENT_SECTION, {"supplementary_assessment": assessed})
        self.assertEqual(enriched_display_diagnostic(self.folder, []), [])
        path = self.folder / ASSESSMENT_SECTION
        raw = path.read_bytes()
        pin = {"bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest()}
        source = {"path": ASSESSMENT_SECTION, **pin, "locator": "/supplementary_assessment"}
        manifest = {"research_sections": [ASSESSMENT_SECTION], "files": {ASSESSMENT_SECTION: pin}}
        contents = {"structure_class_facts": {}, "yield_input_distinction": {}}
        report = ["# Report", "", "This introduction may be revised.", ""]
        for name, (schema, heading, headers, ids) in ENRICHED_DISPLAYS.items():
            rows = []
            report.extend([f"### {heading}", "", "| " + " | ".join(headers) + " |",
                           "| " + " | ".join(["---"] * len(headers)) + " |"])
            for key in ids:
                cells = [key, "Known fact"]
                if name == "course_sources":
                    cells.append(f"[Primary](https://example.org/{key})")
                    if key == "G2":
                        cells[-1] += " · [Experiment](https://example.org/G2/experiment)"
                rows.append({"id": key, "table_cells": cells, "sources": [source]})
                report.append("| " + " | ".join(cells) + " |")
            report.append("")
            section = "structure_class_facts" if name == "course_sources" else "yield_input_distinction"
            contents[section][f"{name}_display"] = {"schema": schema, "heading": heading,
                                                      "headers": list(headers), "rows": rows}
        for section, body in contents.items():
            name = f"report-facts/research-sections/{section}.json"
            raw = json.dumps({section: body}).encode()
            (self.folder / name).write_bytes(raw)
            manifest["research_sections"].append(name)
            manifest["files"][name] = {"bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest()}
        manifest_path = self.folder / "job-manifest.json"
        manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
        report.extend(["## Closing", "", "| 보조 항목 | 추가한 이유 | 근거와 판단의 한계 | 합성 전 확인사항 |",
                       "| --- | --- | --- | --- |", "| 선택성 | Reason | Limit | 후처리 전 반응 혼합물에서 14′/14 (gefitinib)를 정량한다. |"])
        self.assertEqual(enriched_display_diagnostic(self.folder, report), [])
        self.assertEqual(enriched_display_diagnostic(self.folder, report[:-1] + [
            "| 선택성 | Reason | Limit | 후처리 전 반응액의 14′/14 분석 제안. |",
        ]), [])
        yield_path = "report-facts/research-sections/yield_input_distinction.json"
        yield_section = self.folder / yield_path
        original_yield_bytes = yield_section.read_bytes()
        original_yield_pin = manifest["files"][yield_path]
        for invalid_schema in ("uspto-control-table-v3", "drfp-control-table-v2"):
            invalid = json.loads(original_yield_bytes)
            invalid["yield_input_distinction"]["uspto_control_display"]["schema"] = invalid_schema
            altered = json.dumps(invalid).encode()
            yield_section.write_bytes(altered)
            manifest["files"][yield_path] = {"bytes": len(altered), "sha256": hashlib.sha256(altered).hexdigest()}
            manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "Invalid declared enriched display"):
                enriched_display_diagnostic(self.folder, report)
        yield_section.write_bytes(original_yield_bytes)
        manifest["files"][yield_path] = original_yield_pin
        manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
        for assertion in ("14'/14 (gefitinib)", "14′/14", "분자: 14′, 분모: 14",
                          "분모는 게피티닙(14), 분자는 14′"):
            self.assertEqual(enriched_display_diagnostic(self.folder, report[:-1] + [
                f"| 선택성 | Reason | Limit | 후처리 전 반응액에서 {assertion}을 확인하고 그 비를 정량한다. |",
            ]), [])
        for assertion in ("14′/(14 + 14′)", "14’/14", "14′/14 (linezolid)", "14′와 14의 비", "14′/14a",
                          "14′/14.5", "14′/14 (게피티닙) 비를 이미 측정했다.", "14′/14 (gefitinib) = 1.23"):
            [issue] = enriched_display_diagnostic(self.folder, report[:-1] + [
                f"| 선택성 | Reason | Limit | 후처리 전 반응액에서 {assertion}을 확인하고 그 비를 정량한다. |",
            ])
            self.assertEqual(issue["code"], "ratio_mismatch", assertion)
        changed = [line.replace(" · [Experiment](https://example.org/G2/experiment)", "")
                   .replace("14′/14", "14/14′") for line in report]
        issues = enriched_display_diagnostic(self.folder, changed)
        self.assertEqual([(item["display"], item["code"], item["column"]) for item in issues], [
            ("course_sources", "cell_mismatch", 3), ("selectivity_ratio", "ratio_mismatch", 4),
        ])
        self.assertEqual([issue["code"] for issue in enriched_display_diagnostic(self.folder, [])], ["missing_table"] * 4)
        wrong_control = [line.replace("| dataset_row | Known fact |", "| dataset_row | Wrong row |")
                         .replace("| overlap | Known fact |", "| overlap | Wrong comparator |") for line in report]
        self.assertEqual([(issue["display"], issue["row"], issue["column"])
                          for issue in enriched_display_diagnostic(self.folder, wrong_control)],
                         [("uspto_control", 2, 2), ("drfp_control", 7, 2)])
        self.markdown.write_text("\n".join(wrong_control), encoding="utf-8")
        code, result = self.invoke()
        self.assertEqual(code, 1, result)
        self.assertIn("assessment_closing_issues", result)
        self.assertNotIn("enriched_display_issues", result)
        complete_closing = ["| 경로 효율 | Reason | Limit | Check records |",
                            "| 정제 부담 | Reason | Limit | Check records |",
                            "| 모델 적용 범위 | Reason | Limit | Check records |", "",
                            "이 보고서의 작성자와 재실행 범위를 밝혔다."]
        self.markdown.write_text("\n".join(wrong_control + complete_closing), encoding="utf-8")
        code, result = self.invoke()
        self.assertEqual(code, 1, result)
        self.assertEqual(result["enriched_display_issues"], enriched_display_diagnostic(self.folder, wrong_control))
        self.assertNotIn("Wrong", json.dumps(result["enriched_display_issues"]))
        report[2] = "Additional prose remains the author's choice."
        self.assertEqual(enriched_display_diagnostic(self.folder, report), [])
        manifest["research_sections"].pop()
        manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "Incomplete declared enriched"):
            enriched_display_diagnostic(self.folder, report)
        manifest["research_sections"].append("report-facts/research-sections/yield_input_distinction.json")
        manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
        path.write_bytes(path.read_bytes() + b" ")
        with self.assertRaisesRegex(ValueError, "fingerprint mismatch"):
            enriched_display_diagnostic(self.folder, report)

    def write_research_facts(self, name, payload, *, declared=True):
        path = self.folder / name
        path.parent.mkdir(parents=True, exist_ok=True)
        raw = json.dumps(payload).encode()
        path.write_bytes(raw)
        (self.folder / "job-manifest.json").write_text(json.dumps({
            "research_sections": [name] if declared else [],
            "files": {name: {"bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest()}},
        }), encoding="utf-8")
        return path

    def test_condition_artifact_paths_require_every_exact_declared_path(self):
        paths = [f"targets/{target}/context/raw/{kind}" for target in ("alpha", "beta")
                 for kind in ("condition/conditions.csv", "askcos/results.json")]
        section = self.write_research_facts(METHOD_SECTION, {
            "required_method_sources": {"condition_artifacts": [{"path": path} for path in paths]},
        })
        manifest = self.folder / "job-manifest.json"
        pinned = {path: path.read_bytes() for path in (section, manifest)}
        missing = paths[-1]
        cited = "\n" + "\n".join(f"- `{path}`" for path in paths[:-1])
        lookalikes = (
            f"\n- `../{missing}`\n- `/prefix/{missing}`\n- `{missing}.bak`\n"
            f"- [Remote copy](https://example.org/files/{missing})\n- `{missing.upper()}`"
        )
        for extra, expected in (
            ("", paths), (cited + lookalikes, [missing]), (cited + f"\n- Evidence {missing}.", []),
        ):
            with self.subTest(missing=expected):
                raw = (MARKDOWN + extra + "\n").encode("utf-8")
                self.markdown.write_bytes(raw)
                code, record = self.invoke()
                self.assertEqual(code, int(bool(expected)), record)
                if expected:
                    self.assertEqual(record["missing_condition_artifact_paths"], expected)
                    self.assertIn("exact job-relative paths", record["error"])
                    for name in expected:
                        self.assertIn(name, record["error"])
                self.assertEqual(self.markdown.read_bytes(), raw)
                self.assertEqual({path: path.read_bytes() for path in pinned}, pinned)

    def test_condition_artifact_gate_checks_declared_fingerprint_and_path_shape(self):
        payload = {"required_method_sources": {"condition_artifacts": [{"path": "data/conditions.csv"}]}}
        section = self.write_research_facts(METHOD_SECTION, payload, declared=False)
        section.write_bytes(b"incidental and untrusted")
        self.assertEqual(self.invoke()[0], 0)
        self.write_research_facts(METHOD_SECTION, payload)
        section.write_bytes(section.read_bytes() + b" ")
        code, record = self.invoke()
        self.assertEqual(code, 1)
        self.assertIn("fingerprint mismatch", record["error"])
        for entries in ({}, [None], [{"path": "../conditions.csv"}], [{"path": "C:/conditions.csv"}],
                        [{"path": "/conditions.csv"}]):
            with self.subTest(entries=entries):
                payload["required_method_sources"]["condition_artifacts"] = entries
                self.write_research_facts(METHOD_SECTION, payload)
                code, record = self.invoke()
                self.assertEqual(code, 1)
                self.assertIn("Invalid declared condition artifact", record["error"])

    def test_condition_artifact_paths_only_count_visible_report_text(self):
        path = "targets/alpha/context/raw/condition/conditions.csv"
        self.write_research_facts(METHOD_SECTION, {
            "required_method_sources": {"condition_artifacts": [{"path": path}]},
        })
        for mention, visible in (
            (f"[Remote](<https://example.org/?e=({path})>)", False),
            (f"![{path}](<figure 1.png>)", False),
            (f"[{path}](https://example.org/source)", True),
            (f"`{path}`", True),
            (f"\x60{path}\x60\uc774\ub2e4.", True),
            (f"| Evidence |\n| --- |\n| \x60{path}\x60\uc774\ub2e4. |", True),
            (f"{path}\uc774\ub2e4.", False),
            (f"\x60../{path}\x60\uc774\ub2e4.", False),
            (f"../\x60{path}\x60\uc774\ub2e4.", False),
            (f"\x60file:///{path}\x60\uc774\ub2e4.", False),
            (f"\x60{path}.bak\x60\uc774\ub2e4.", False),
            (f"\x60{path}\x60.bak\uc774\ub2e4.", False),
            (f"\x60{path}\x60\uc774\ub2e4.bak", False),
            (f"\x60{path}\x60\uc774\ub2e4/append", False),
            (f"\x60{path.replace('conditions.csv', 'conditions-copy.csv')}\x60\uc774\ub2e4.", False),
        ):
            with self.subTest(mention=mention):
                raw = (MARKDOWN + "\n" + mention + "\n").encode("utf-8")
                self.markdown.write_bytes(raw)
                code, record = self.invoke()
                self.assertEqual(code, 0 if visible else 1, record)
                if not visible:
                    self.assertEqual(record["missing_condition_artifact_paths"], [path])
                self.assertEqual(self.markdown.read_bytes(), raw)

    def write_method_model_index(self, *, declared=True):
        return self.write_research_facts(METHOD_SECTION, {"required_method_sources": {
            "condition_artifacts": [], "models": [{"model": model, "url": url} for model, url in MODEL_REPOSITORIES],
        }}, declared=declared)

    def test_requires_clickable_exact_destinations_for_every_declared_model_repo(self):
        self.write_method_model_index()
        urls = [url for _, url in MODEL_REPOSITORIES]
        correct = [
            f"## [Route search]({urls[0]})",
            f"Use [**condition model**](<{urls[1]}>).",
            f"- [v2 FP]({urls[2]})",
            "| Model | Upstream |\n| --- | --- |\n"
            f"| Yield | [Checkpoint repository]({urls[3]}) |\n| Fingerprints | [DRFP upstream]({urls[4]}) |",
        ]
        for extra, expected in (
            ("", urls),  # The existing non-model source link does not count.
            ("\n\n".join(correct[:-1] + [
                f"[{urls[3]}](https://example.org/wrong-repository)",
                f"[Redirect](<https://example.org/?next={urls[3]}>)",
                f"[Different destination]({urls[3]}?tab=readme)",
                f"[   ]({urls[3]})",
                f"`Example: [not a link]({urls[4]})`",
            ]), urls[3:]),
            ("\n\n".join(correct), []),
        ):
            with self.subTest(missing=expected):
                raw = (MARKDOWN + "\n" + extra + "\n").encode("utf-8")
                self.markdown.write_bytes(raw)
                code, record = self.invoke()
                self.assertEqual(code, int(bool(expected)), record)
                if expected:
                    self.assertEqual(record["missing_model_repository_links"], expected)
                    self.assertIn("exact destinations", record["error"])
                    for url in expected:
                        self.assertIn(url, record["error"])
                else:
                    self.assertNotIn("missing_model_repository_links", record)
                self.assertEqual(self.markdown.read_bytes(), raw)

    def test_model_repository_links_require_visible_rendered_labels(self):
        self.write_method_model_index()
        url = MODEL_REPOSITORIES[-1][1]
        other_links = "\n\n".join(f"[{model}]({target})" for model, target in MODEL_REPOSITORIES[:-1])
        for label, visible in (
            ("\u00a0", False), ("\u200b", False), ("\u2060", False),
            ("**\u00a0\u200b\u2060**", False), ("\u2800\u3164", False),
            ("\u00a0\u200b**저장소**\u2060", True), ("\u2197", True),
        ):
            with self.subTest(label=label, visible=visible):
                self.markdown.write_text(f"{MARKDOWN}\n{other_links}\n\n[{label}]({url})\n", encoding="utf-8")
                code, record = self.invoke()
                self.assertEqual(code, 0 if visible else 1, record)
                self.assertEqual(record.get("missing_model_repository_links", []), [] if visible else [url])

    def test_model_repository_links_require_a_declared_fingerprint(self):
        section = self.write_method_model_index(declared=False)
        section.write_bytes(b"undeclared and untrusted")
        self.assertEqual(self.invoke()[0], 0)
        section = self.write_method_model_index()
        section.write_bytes(section.read_bytes() + b" ")
        code, record = self.invoke()
        self.assertEqual(code, 1)
        self.assertIn("Required method sources fingerprint mismatch", record["error"])

    def test_writer_instruction_leakage_flags_rendered_tokens_layout_and_claim_directives(self):
        self.write_research_facts(ASSESSMENT_SECTION, {"supplementary_assessment": {}})
        lines = [
            "# Report", "",
            "조건표는 `table_cells`를 그대로 옮긴다.",
            "", "선택성 **행에** 모든 단계의 위치·입체 정보를", "다시 모으지 않는다.", "",
            "| 항목 | 근거 |", "| --- | --- |",
            "| 정제 부담 | 확보한 정제법만으로 정량 비교했다고 쓰지 않는다. |", "",
            "별도 전체 열을 만들지 않는다.", "", "각 모델의 다섯 셀을 그대로 복사한다.",
        ]
        original = ("\n".join(lines) + "\n").encode("utf-8")
        self.markdown.write_bytes(original)
        code, record = self.invoke()
        self.assertEqual(code, 1, record)
        self.assertEqual(record["writer_instruction_lines"], [3, 5, 10, 12, 14])
        self.assertIn("drafting instructions", record["error"])
        self.assertIn("scientific finding or limitation", record["error"])
        self.assertEqual(self.markdown.read_bytes(), original)

    def test_writer_instruction_leakage_flags_table_authoring_and_claim_guidance(self):
        self.write_research_facts(ASSESSMENT_SECTION, {"supplementary_assessment": {}})
        lines = [
            "# Report", "",
            "각 근거 레코드를 한 행으로 옮기고, 수치의 단위를 맞춘다.", "",
            "첫 열은 해당 레코드의 step으로 쓴다.", "",
            "둘째 열은 원문 링크와 locator로 쓴다.", "",
            "마지막 열은 JSON에 있는 결과를 바탕으로 작성하며, 단위를 맞춘다.", "",
            "| 항목 | 근거 |", "| --- | --- |",
            "| 선택성 | 실제 선택성을 확인했다고 쓰지 않는다. |",
            "| 정제 부담 | 정량 지표를 입증했다고 쓰지 않는다. |",
        ]
        original = ("\n".join(lines) + "\n").encode("utf-8")
        self.markdown.write_bytes(original)
        code, record = self.invoke()
        self.assertEqual(code, 1, record)
        self.assertEqual(record["writer_instruction_lines"], [3, 5, 7, 9, 13, 14])
        self.assertIn("State the scientific finding or limitation directly", record["error"])
        self.assertNotIn("실제 선택성을 확인했다고", record["error"])
        self.assertEqual(self.markdown.read_bytes(), original)

    def test_writer_instruction_claim_directive_preserves_explicit_source_subject(self):
        self.write_research_facts(ASSESSMENT_SECTION, {"supplementary_assessment": {}})
        directive = "현재 예측 구조로 실제 선택성을 확인했다고 쓰지 않는다."
        for source in (
            "원문은 위치 선택성을 정량적으로 확인했다고 쓰지 않는다.",
            "저자가 보조 정보에 정제 부담의 차이를 입증했다고 쓰지 않는다.",
            "저자들은 보조 정보에 정제 부담의 차이를 입증했다고 쓰지 않는다.",
        ):
            with self.subTest(source=source):
                text = f"# Report\n\n{source}\n\n| 항목 | 근거 |\n| --- | --- |\n| 선택성 | {source} |\n"
                self.markdown.write_text(text, encoding="utf-8")
                self.assertEqual(self.invoke()[0], 0)

                self.markdown.write_text(text + f"| 선택성 | {directive} |\n", encoding="utf-8")
                code, record = self.invoke()
                self.assertEqual(code, 1, record)
                self.assertEqual(record["writer_instruction_lines"], [8])

                self.markdown.write_text(f"# Report\n\n{source} {directive}\n", encoding="utf-8")
                code, record = self.invoke()
                self.assertEqual(code, 1, record)
                self.assertEqual(record["writer_instruction_lines"], [3])

    def test_writer_instruction_leakage_ignores_scientific_limits_and_hidden_metadata(self):
        self.write_research_facts(ASSESSMENT_SECTION, {"supplementary_assessment": {}})
        self.markdown.write_text(
            "# Report\n\n수율을 확정하지 않는다. 정량 비교를 수행하지 않았다. "
            "재고 도달은 실험 성공이나 구매 가능성을 뜻하지 않는다. "
            "두 점수는 성공 확률로 해석할 수 없다. 이 관찰만으로 실제 선택성을 확인할 수 없다. "
            "정제 부담의 차이는 입증되지 않았다.\n\n"
            "문헌의 선택성 행에는 관찰된 위치·입체 정보가 기록되어 있다. "
            "첫 열은 단계이고 마지막 열에는 보고된 분리 수율이 표시되어 있다. "
            "JSON에 기록된 결과로부터 실제 선택성을 확인했다고 볼 수 없다. "
            "[근거](https://example.org/table_cells)\n\n"
            "![table_cells](<figure 1.png>)\n",
            encoding="utf-8",
        )
        self.assertEqual(self.invoke()[0], 0)

    def test_writer_instruction_leakage_skips_undeclared_and_diagnostic_jobs(self):
        self.markdown.write_text("# Diagnostic\n\nThe missing field table_cells caused a diagnostic error.\n\n"
                                 "첫 열은 해당 레코드의 step으로 쓴다. 실제 선택성을 확인했다고 쓰지 않는다.\n",
                                 encoding="utf-8")
        self.assertEqual(self.invoke()[0], 0)
        self.write_research_facts(ASSESSMENT_SECTION, {"supplementary_assessment": {}}, declared=False)
        self.assertEqual(self.invoke()[0], 0)
        self.write_research_facts(ASSESSMENT_SECTION, {"supplementary_assessment": {}})
        path = self.folder / "job-manifest.json"
        manifest = json.loads(path.read_bytes())
        manifest["job_mode"] = "diagnostic_only"
        path.write_text(json.dumps(manifest), encoding="utf-8")
        self.assertEqual(self.invoke()[0], 0)

    def test_assessment_closing_layout_requires_the_terminal_table_and_one_sentence(self):
        labels = {"selectivity": "선택성", "route_efficiency": "경로 효율성",
                  "purification_burden": "정제 부담", "model_applicability": "모델 적용 범위"}
        assessment = {"criteria": {key: {"label": value} for key, value in labels.items()}}
        contract = "assessment-table-single-sentence-v1"
        field = "assessment_closing_issues"
        intro = "# Report\n\n## 7. 종합 평가\n\n"
        header = "| 보조 항목 | 추가한 이유 | 근거와 판단의 한계 | 합성 전 확인사항 |\n| --- | --- | --- | --- |\n"
        rows = [f"| {label} | Rationale | Evidence | Proposed check |\n" for label in labels.values()]
        table = header + "".join(rows)
        base = intro + table + "\n"
        close = "이 보고서의 작성자와 재실행 범위를 밝혔다.\n"
        recap = "첫째 내용을 되풀이한다. 둘째 내용을 되풀이한다. " + close

        self.write_research_facts(ASSESSMENT_SECTION, {"supplementary_assessment": assessment})
        self.markdown.write_text(base + recap, encoding="utf-8")
        self.assertEqual(self.invoke()[0], 0)
        pinned = self.write_research_facts(ASSESSMENT_SECTION, {"supplementary_assessment": {
            **assessment, "closing_layout_contract": contract,
        }})
        for closer in (
            close,
            "작성과 검증 범위는 v4.11, ID AB.12, 2.5 및 Fig. 2를 포함한다.\n",
            "작성 범위는 [Fig. 2. 자료](https://example.org/v1.2?q=a.b)와 " + chr(96) + "ID.X.2" + chr(96) + "를 포함한다.\n",
            "기록에는 U.S. 기관의 ‘확인했는가?’라는 질문과\n재실행 범위가 포함된다.\n",
            "The report states the scope using “Run 4.11.”\n",
            "The report quotes “Is replay exact?” for context.\n",
            "The report quotes “Is replay exact? The answer is unknown.” for context.\n",
            "The report quotes “Is replay exact?”.\n",
            "[The closing scope](https://example.org/v4.11?q=is.it).\n",
        ):
            with self.subTest(closer=closer):
                self.markdown.write_text(base + closer, encoding="utf-8")
                code, result = self.invoke()
                self.assertEqual(code, 0, result)
        for trailing in (
            "\n## 참고문헌\n\n- [A source](https://example.org/a)\n",
            "\n## 참고문헌\n\n1. [A source](https://example.org/a)\n2. [Another](https://example.org/b)\n",
        ):
            with self.subTest(references=trailing.splitlines()[1]):
                self.markdown.write_text(base + close + trailing, encoding="utf-8")
                code, result = self.invoke()
                self.assertEqual(code, 0, result)
        for draft, expected in (
            (base + recap, "closing_sentence"),
            (base + "One sentence. Another sentence.\n", "closing_sentence"),
            (base + "첫 문장이다.두 번째 문장이다.\n", "closing_sentence"),
            (base + "첫 문장이다。두 번째 문장이다。\n", "closing_sentence"),
            (base + "The report quotes “Is replay exact?” for context. Another sentence.\n", "closing_sentence"),
            (base + "A statement without terminal punctuation\n", "closing_sentence"),
            (intro + close, "missing_table"),
            (intro + table + "\n" + table + "\n" + close, "duplicate_table"),
            (base.replace(rows[-1], "") + close, "assessment_rows"),
            (base.replace(rows[-1], rows[0]) + close, "assessment_rows"),
            (base.replace(rows[0], rows[0].replace("Proposed check", "")) + close, "missing_pre_synthesis_check"),
            (base.replace(rows[1], rows[1].replace("Proposed check", "—")) + close, "missing_pre_synthesis_check"),
            (base.replace(rows[2], rows[2].replace("Proposed check", "**–**")) + close, "missing_pre_synthesis_check"),
            (intro + table + rows[-1] + "\n" + close, "assessment_rows"),
            (base, "missing_closer"),
            (base + close + "\nLater paragraph.\n", "extra_closing_block"),
            (base + close + "\n## Appendix\n\nLater prose.\n", "extra_closing_block"),
            (base + close + "\n- Later list\n", "extra_closing_block"),
            (base + close + "\n![Structure](<figure 1.png>)\n", "extra_closing_block"),
            (base + close + "\n| Extra |\n| --- |\n| Row |\n", "extra_closing_block"),
            # A references section is allowed last, but only itself: padding
            # placed before it is still caught.
            (base + close + "\nLater paragraph.\n\n## 참고문헌\n\n- [A source](https://example.org/a)\n",
             "extra_closing_block"),
            (base + close + "\n## 부록\n\n- [A source](https://example.org/a)\n", "extra_closing_block"),
        ):
            with self.subTest(expected=expected):
                self.markdown.write_text(draft, encoding="utf-8")
                code, result = self.invoke()
                self.assertEqual(code, 1, result)
                self.assertIn(expected, [item["code"] for item in result[field]])
                self.assertNotIn("되풀이", result["error"])

        self.markdown.write_text(base + recap, encoding="utf-8")
        manifest_path = self.folder / "job-manifest.json"
        manifest = json.loads(manifest_path.read_bytes())
        manifest["job_mode"] = "diagnostic_only"
        manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
        self.assertEqual(self.invoke()[0], 0)
        del manifest["job_mode"]
        manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
        pinned.write_bytes(pinned.read_bytes() + b" ")
        self.assertIn("fingerprint mismatch", self.invoke()[1]["error"])

    def test_writer_instruction_leakage_bounds_line_diagnostics(self):
        self.write_research_facts(ASSESSMENT_SECTION, {"supplementary_assessment": {}})
        self.markdown.write_text("# Report\n\n" + "table_cells\n\n" * 40, encoding="utf-8")
        code, record = self.invoke()
        self.assertEqual(code, 1, record)
        self.assertEqual(record["writer_instruction_lines"], list(range(3, 66, 2)))
        self.assertIn("first 32", record["error"])

    def test_valid_report_counts_parsed_images_without_writing_files(self):
        original = {path.name: path.read_bytes() for path in self.folder.iterdir()}
        code, record = self.invoke("--minimum-images", "1")
        self.assertEqual(code, 0)
        self.assertEqual(record, {"status": "pass", "minimum_images": 1, "image_count": 1})
        self.assertEqual({path.name: path.read_bytes() for path in self.folder.iterdir()}, original)

    def test_default_accepts_report_without_images(self):
        self.markdown.write_text("# Report\n\nA paragraph.\n", encoding="utf-8")
        code, record = self.invoke()
        self.assertEqual(code, 0)
        self.assertEqual(record, {"status": "pass", "minimum_images": 0, "image_count": 0})

    def test_source_bound_condition_rows_preserve_brackets_numbers_and_citations(self):
        token = "CCCC[N+](CCCC)(CCCC)CCCC.[I-]"
        askcos_source = "targets/gefitinib/askcos-output.json"
        facts = {"table_contract": "rank-one-five-column-v1", "rows": [{
            "report_step": "G1", "parrot": {"beam_score": "-0.49027", "solvent1": "CCO",
                "reagent1": "N[C@@H](C)O", "source_csv_line": 2},
            "askcos": {"score": 0.38478509749536727, "component_smiles": [token],
                "temperature_c": 50.61, "temperature_k": 323.76, "source_locator": "#/0/candidates/0",
                "source": {"path": askcos_source}},
        }]}
        text = ("# Report\n\n## Parrot rank 1\n\n"
                "| 단계 | 점수 | 용매 | 촉매·시약 | 출처 |\n| --- | --- | --- | --- | --- |\n"
                "| G1 | -0.49027 | `CCO` | `N[C@@H](C)O` | CSV line 2 |\n\n"
                "## ASKCOS rank 1\n\n"
                "| 단계 | 점수 | 성분 | 온도 °C/K | 출처 |\n| --- | --- | --- | --- | --- |\n"
                f"| G1 | 0.3848 | `{token}` | 50.61 / 323.76 | #/0/candidates/0 |\n")
        self.assertEqual(condition_row_issues(text, facts), [])
        for old, new, diagnostic in [
            (token, token.replace("[N+]", "N+"), "exact component"),
            ("0.3848", "0.9", "score must match"),
            ("50.61 /", "150.61 /", "temperature_c"),
            ("#/0/candidates/0", "#/0/candidates/01", "target-local locator"),
            ("CSV line 2", "CSV 2열", "physical CSV line"),
            ("`CCO`", "`CCOC`", "exact component"),
            ("`CCO`", "`CCO`C", "exact component"),
            ("`CCO`", "CCO.C", "exact component"),
            ("`CCO`", "`CCO`, `CBr`", "unexpected component 'CBr'"),
            ("`N[C@@H](C)O`", "`N[C@@H](C)O`; CBr", "unexpected component 'CBr'"),
            (f"`{token}`", f"`{token}`; `CBr`", "unexpected component 'CBr'"),
            ("50.61 / 323.76", "-50.61 / 323.76", "temperature_c"),
            ("50.61 / 323.76", "−50.61 °C / 323.76 K", "temperature_c"),
            ("50.61 / 323.76", "323.76 / 50.61", "temperature_c"),
            ("50.61 / 323.76", "50.61 / 323.76 K", "temperature_c"),
            ("온도 °C/K", "온도", "temperature_c"),
            ("CSV line 2", "CSV line 15, column 2", "physical CSV line"),
            ("CSV line 2", "CSV line 2.5", "physical CSV line"),
            ("#/0/candidates/0", "#/0/candidates/0x", "target-local locator"),
            ("#/0/candidates/0", "#/0/candidates/0.extra", "target-local locator"),
            ("#/0/candidates/0", "#/other/#/0/candidates/0", "target-local locator"),
            ("#/0/candidates/0", "`targets/linezolid/askcos-output.json#/0/candidates/0`", "target-local locator"),
            ("#/0/candidates/0", "#/0/candidates/0; targets/linezolid/askcos-output.json#/0/candidates/0", "target-local locator"),
            ("Parrot rank 1", "Parrot rank 2", "rank-one"),
            ("ASKCOS rank 1", "ASKCOS 2위", "rank-one"),
            ("ASKCOS rank 1", "ASKCOS rank-2", "rank-one"),
        ]:
            with self.subTest(replacement=new):
                # A correct token elsewhere does not repair an incorrect table row.
                changed = text.replace(old, new) + f"\nOriginal token: `{token}`\n"
                self.assertTrue(any(diagnostic in issue for issue in condition_row_issues(changed, facts)))
        self.assertTrue(any("Missing askcos" in x for x in condition_row_issues(text.split("## ASKCOS")[0], facts)))
        supplemental = "\n| Step | Source |\n| --- | --- |\n| G1 | Raw records |\n"
        supplemental += ("\n| Step | Score | Component | Temperature | Notes |\n"
                         "| --- | --- | --- | --- | --- |\n| G1 | — | — | — | Context |\n")
        english = text.replace("단계 | 점수 | 용매 | 촉매·시약 | 출처",
                               "Step | Beam score | Solvent | Catalyst / reagent | Source")
        for accepted in (
            text + supplemental,
            text.replace("## Parrot rank 1", "## Parrot"),
            text.replace("## ASKCOS rank 1", "## ASKCOS rank-1"),
            text.replace("온도 °C/K", "온도").replace("50.61 / 323.76", "323.76 K / 50.61 °C"),
            text.replace("50.61 / 323.76", "50.61 ℃ 323.76 K"),
            text.replace("`CCO`", "solvent1: CCO").replace("CSV line 2", "conditions.csv 2행"),
            text.replace("#/0/candidates/0", f"`{askcos_source}#/0/candidates/0`"),
            english,
        ):
            with self.subTest(accepted=accepted):
                self.assertEqual(condition_row_issues(accepted, facts), [])
        no_source = {**facts, "rows": [{**facts["rows"][0], "askcos": {
            key: value for key, value in facts["rows"][0]["askcos"].items() if key != "source"
        }}]}
        self.assertEqual(condition_row_issues(text, no_source), [])
        qualified = text.replace("#/0/candidates/0", f"`{askcos_source}#/0/candidates/0`")
        self.assertTrue(any("target-local locator" in issue for issue in condition_row_issues(qualified, no_source)))
        self.markdown.write_text(text, encoding="utf-8")
        name = "report-facts/research-sections/required_model_results.json"
        path = self.folder / name
        path.parent.mkdir(parents=True)
        raw = json.dumps({"required_model_results": facts}).encode()
        path.write_bytes(raw)
        (self.folder / "job-manifest.json").write_text(json.dumps({"files": {
            name: {"bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest()}}}), encoding="utf-8")
        self.assertEqual(self.invoke()[0], 0)

        self.markdown.write_text(text.replace("`CCO`", "`CCO`, `CBr`"), encoding="utf-8")
        code, record = self.invoke()
        self.assertEqual(code, 1)
        self.assertIn("unexpected component 'CBr'", record["error"])
        changed = text.replace(token, token.replace("[N+]", "N+"))
        self.markdown.write_text(changed, encoding="utf-8")
        code, record = self.invoke()
        self.assertEqual(code, 1)
        # Pi forwards this error string; actionable row details must survive there.
        self.assertIn(token, record["error"])
        self.assertIn("askcos G1", record["error"])
        self.markdown.write_text(text, encoding="utf-8")
        path.write_bytes(raw + b" ")
        code, record = self.invoke()
        self.assertEqual(code, 1)
        self.assertIn("fingerprint mismatch", record["error"])
        path.unlink()
        code, record = self.invoke()
        self.assertEqual(code, 1)
        self.assertIn("Declared condition facts file is missing", record["error"])
        (self.folder / "job-manifest.json").write_text('{"files": {}}', encoding="utf-8")
        self.assertEqual(self.invoke()[0], 0)
        self.assertEqual(self.markdown.read_text(encoding="utf-8"), text)

    def test_condition_section_lists_require_one_section_with_both_verified_tables(self):
        name = "report-facts/research-sections/required_model_results.json"
        facts = {"table_contract": "rank-one-five-column-v1", "rows": [{
            "report_step": "G1",
            "parrot": {"beam_score": "-0.500", "source_csv_line": 2},
            "askcos": {"score": 0.125, "component_smiles": [], "temperature_c": 25.0,
                       "temperature_k": 298.15, "source_locator": "#/0/candidates/0"},
        }]}
        pinned = self.write_research_facts(name, {"required_model_results": facts})
        outside_before = "# Report\n\n- Earlier summary\n\n"
        heading = "## 3. 합성 조건\n\n"
        parrot = ("### Parrot rank 1\n\n| 단계 | 점수 | 용매 | 촉매·시약 | 출처 |\n"
                  "| --- | --- | --- | --- | --- |\n| G1 | -0.500 | — | — | CSV line 2 |\n\n")
        askcos = ("### ASKCOS rank 1\n\n| 단계 | 점수 | 성분 | 온도 °C/K | 출처 |\n"
                  "| --- | --- | --- | --- | --- |\n| G1 | 0.125 | — | 25.00 / 298.15 | #/0/candidates/0 |\n\n")
        glossary = "### 성분 정체성 확인\n\n- Repeated components\n1) Repeated slots\n\n"
        capability = "| Model | Reported fields |\n| --- | --- |\n- Parrot | - recorded fields |\n\n"
        outside_after = "## 4. 검증\n\n- Later limitation\n"
        body = outside_before + heading + parrot + askcos
        report = body + glossary + capability + outside_after
        observed_heading = "## 3. 조건\n\n"
        observed_report = report.replace(heading, observed_heading)
        for title, draft in ((heading, report), (observed_heading, observed_report),
                             ("## 3. Conditions", report.replace(heading, "## 3. Conditions\n\n")),
                             ("## 3. 반응 조건\n\n", report.replace(heading, "## 3. 반응 조건\n\n"))):
            with self.subTest(title=title.strip()):
                self.markdown.write_text(draft, encoding="utf-8")
                code, result = self.invoke()
                self.assertEqual(code, 1, result)
                self.assertEqual(result["condition_section_list_lines"], [
                    body.count("\n") + 3, body.count("\n") + 4,
                ])
                self.assertNotIn("Repeated", result["error"])
                self.assertNotIn("condition_row_issues", result)

        for accepted in (
            body + capability + outside_after,
            report.replace("### ASKCOS rank 1", "## ASKCOS rank 1"),
            report.replace(heading, "").replace("### Parrot rank 1", "## Parrot rank 1"),
            report + "\n## Reaction conditions\n\nAnother section.\n",
            observed_report.replace(observed_heading, "## 3. 조건 검증\n\n"),
            observed_report + "\n## Reaction conditions\n\nAnother section.\n",
        ):
            with self.subTest(accepted=accepted):
                self.markdown.write_text(accepted, encoding="utf-8")
                self.assertEqual(self.invoke()[0], 0)
        self.markdown.write_text(report.replace(askcos, ""), encoding="utf-8")
        code, result = self.invoke()
        self.assertEqual(code, 1)
        self.assertIn("condition_row_issues", result)
        self.assertNotIn("condition_section_list_lines", result)

        self.markdown.write_text(observed_report, encoding="utf-8")
        manifest_path = self.folder / "job-manifest.json"
        manifest = json.loads(manifest_path.read_bytes())
        manifest_path.write_text(json.dumps({**manifest, "job_mode": "diagnostic_only"}), encoding="utf-8")
        self.assertEqual(self.invoke()[0], 0)
        manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
        pinned.write_bytes(pinned.read_bytes() + b" ")
        code, result = self.invoke()
        self.assertEqual(code, 1)
        self.assertIn("fingerprint mismatch", result["error"])
        self.assertNotIn("condition_section_list_lines", result)
        pinned.unlink()
        manifest_path.unlink()
        self.assertEqual(self.invoke()[0], 0)
        self.write_research_facts(name, {"required_model_results": {**facts, "table_contract": "legacy"}})
        self.assertEqual(self.invoke()[0], 0)

    def test_tables_only_condition_layout_is_opt_in_and_flags_extra_valid_model_tables(self):
        source_path = "targets/sample/context/raw/condition/conditions.csv"
        artifact_section = self.write_research_facts(METHOD_SECTION, {
            "required_method_sources": {"condition_artifacts": [{"path": source_path}]},
        })
        manifest = self.folder / "job-manifest.json"
        method_manifest = json.loads(manifest.read_bytes())
        model_section = "report-facts/research-sections/required_model_results.json"
        facts = {"table_contract": "rank-one-five-column-v1", "rows": [
            {"report_step": step, "parrot": {"beam_score": "-0.500", "source_csv_line": 2},
             "askcos": {"score": 0.125, "component_smiles": [], "temperature_c": 25.0,
                        "temperature_k": 298.15, "source_locator": "#/0/candidates/0"}}
            for step in ("G1", "G2")
        ]}

        def pin_models(layout=None, *, diagnostic=False):
            payload = dict(facts)
            if layout is not None:
                payload["layout_contract"] = layout
            path = self.write_research_facts(model_section, {"required_model_results": payload})
            record = json.loads(manifest.read_bytes())
            record["files"].update(method_manifest["files"])
            record["research_sections"].append(METHOD_SECTION)
            if diagnostic:
                record["job_mode"] = "diagnostic_only"
            manifest.write_text(json.dumps(record), encoding="utf-8")
            return path

        heading = "## 3. 조건\n\n"
        lead = f"# Report\n\n## Methods\n\nSources: `{source_path}`.\n\n"
        parrot_header = ("### Parrot rank 1\n\n| Step | Score | Solvent | Reagent | Source |\n"
                         "| --- | --- | --- | --- | --- |\n")
        parrot_row = lambda step: f"| {step} | -0.500 | — | — | CSV line 2 |\n"
        parrot = parrot_header + parrot_row("G1") + parrot_row("G2") + "\n"
        askcos = ("### ASKCOS rank 1\n\n| Step | Score | Component | Temperature C/K | Source |\n"
                  "| --- | --- | --- | --- | --- |\n"
                  "| G1 | 0.125 | — | 25.00 / 298.15 | #/0/candidates/0 |\n"
                  "| G2 | 0.125 | — | 25.00 / 298.15 | #/0/candidates/0 |\n\n")
        capability = ("### Capabilities\n\n| 모델 | 제공 항목 | 미제공·미확정 항목 | 해석 한계 |\n"
                      "| --- | --- | --- | --- |\n| Parrot | - Reported | None | Scope |\n"
                      "| ASKCOS | Fields | None | Scope |\n\n")
        tail = "## Literature\n\nThis paragraph stays outside the section.\n"
        prose = "Redundant private note about `A | B`.\nMore detail in the same paragraph.\n\n"
        clean = lead + heading + parrot + askcos + capability + tail
        with_prose = clean.replace(askcos, prose + askcos)
        pin_models()
        self.markdown.write_text(with_prose, encoding="utf-8")
        self.assertEqual(self.invoke()[0], 0)
        names = "condition-tables-only-v1"
        pinned = pin_models(names)
        for draft, markers in (
            (with_prose, ["Redundant private note"]),
            (with_prose.replace(heading, "## 3. Conditions\n\n"), ["Redundant private note"]),
            (with_prose.replace(heading, "## 3. 반응 조건\n\n"), ["Redundant private note"]),
            (clean.replace(askcos, f"Artifact only: `{source_path}`.\n\n" + askcos), ["Artifact only:"]),
            (clean.replace(capability, ""), ["## 3. 조건"]),
            (clean.replace(askcos + capability, capability + askcos), ["| 모델 |"]),
            (clean.replace(capability, capability + capability), ["| 모델 |"]),
            (lead + heading + parrot_header + parrot_row("G1") + "\n" + askcos
             + parrot_header + parrot_row("G2") + "\n" + capability + tail, ["| Step | Score | Solvent"]),
        ):
            with self.subTest(markers=markers, draft=draft):
                self.markdown.write_text(draft, encoding="utf-8")
                code, result = self.invoke()
                self.assertEqual(code, 1, result)
                expected = [max(i for i, line in enumerate(draft.splitlines(), 1) if line.startswith(marker))
                            for marker in markers]
                self.assertEqual(result["condition_section_layout_lines"], expected)
                self.assertEqual(result["error"], "Keep the two rank-one tables followed by one capability table in the condition section. "
                                 "Cite raw artifacts in Methods. Follow the declared layout for interpretation and avoid repeating candidate or capability information.")
                self.assertNotIn("condition_row_issues", result)
                self.assertNotIn("private note", result["error"])
        for accepted in (clean, clean.replace(heading, "## 3. 반응 조건\n\n"),
                         with_prose + "\n## Reaction conditions\n\nAmbiguous.\n",
                         with_prose.replace("### ASKCOS rank 1", "## ASKCOS rank 1")):
            self.markdown.write_text(accepted, encoding="utf-8")
            self.assertEqual(self.invoke()[0], 0)
        self.markdown.write_text(clean.replace(source_path, source_path + ".bak"), encoding="utf-8")
        self.assertEqual(self.invoke()[1]["missing_condition_artifact_paths"], [source_path])
        self.markdown.write_text(clean.replace(askcos, askcos.rstrip("\n") + "\n" + prose), encoding="utf-8")
        code, result = self.invoke()
        self.assertEqual(code, 1)
        self.assertIn("malformed table row", result["error"])
        self.assertNotIn("condition_section_layout_lines", result)
        self.markdown.write_text(with_prose, encoding="utf-8")
        pinned.write_bytes(pinned.read_bytes() + b" ")
        self.assertIn("fingerprint mismatch", self.invoke()[1]["error"])
        pin_models(names, diagnostic=True)
        self.assertEqual(self.invoke()[0], 0)
        self.assertTrue(artifact_section.is_file())

    def test_candidate_precedent_matrix_opt_in_checks_full_rows_and_sources(self):
        section = "report-facts/research-sections/chemical_interpretation.json"
        headers = ["단계·후보", "문헌·위치", "성분 대조", "온도 대조", "비교 한계"]
        url = "https://example.org/precedent#page=6"
        source = f"[원문]({url}) Example 1"
        model_section = "report-facts/research-sections/required_model_results.json"
        pins = {model: {"path": f"data/{model}.txt", "sha256": hashlib.sha256(model.encode()).hexdigest()}
                for model in ("Parrot", "ASKCOS")}
        pair_records, rows = [], []
        for step in ("G2", "L3"):
            for model, locator in (("Parrot", "CSV line 32"), ("ASKCOS", "/2/candidates/0")):
                pair_records.append({"step": step, "model": model, "rank": 1, "precedent_id": step,
                                     "candidate_ref": {"source_id": model, "locator": locator}})
                key = f"{step} · {model} 1순위 · " + ("#" if locator.startswith("/") else "") + locator
                rows.append({"pair_pointer": f"/pairs/{len(rows)}",
                             "precedent_pointer": f"/literature_crosswalk/{int(step == 'L3')}",
                             "table_cells": [key, source, "`I[Cu]I`: 정체성 미해결", "비교 불가",
                                             "모델 슬롯" if model == "Parrot" else "역할 미배정"]})
        precedents = {s: {"crosswalk_pointer": f"/literature_crosswalk/{i}"} for i, s in enumerate(("G2", "L3"))}
        comparison = {"pairs": pair_records, "precedents": precedents, "sources": pins}
        rank_one = {"table_contract": "rank-one-five-column-v1", "rows": [
            {"report_step": step,
             "parrot": {"rank": 1, "source": pins["Parrot"], "beam_score": "-0.500", "source_csv_line": 32},
             "askcos": {"rank": 1, "source": pins["ASKCOS"], "score": 0.125, "component_smiles": [],
                        "temperature_c": 25.0, "temperature_k": 298.15, "source_locator": "#/2/candidates/0"}}
            for step in precedents]}
        crosswalk = {"literature_crosswalk": [{"step": s, "locator": "Example 1", "url": url} for s in precedents]}
        self.write_research_facts(LITERATURE_SECTION, crosswalk)
        manifest = self.folder / "job-manifest.json"
        literature_inventory = json.loads(manifest.read_bytes())
        self.write_research_facts(model_section, {"required_model_results": rank_one})
        model_inventory = json.loads(manifest.read_bytes())

        def pin(display=None, value=comparison):
            value = dict(value)
            if display is not None:
                value["display_table"] = display
            path = self.write_research_facts(section, {"chemical_interpretation": {"candidate_precedent_comparison": value}})
            merged = json.loads(manifest.read_bytes())
            merged["files"].update(literature_inventory["files"])
            merged["files"].update(model_inventory["files"])
            merged["research_sections"].extend([LITERATURE_SECTION, model_section])
            manifest.write_text(json.dumps(merged), encoding="utf-8")
            return path

        crosswalk_report = ("# Report\n\n## Parrot rank 1\n\n| Step | Score | Solvent | Reagent | Source |\n"
                            "| --- | --- | --- | --- | --- |\n| G2 | -0.500 | — | — | CSV line 32 |\n"
                            "| L3 | -0.500 | — | — | CSV line 32 |\n\n"
                            "## ASKCOS rank 1\n\n| Step | Score | Component | Temperature C/K | Source |\n"
                            "| --- | --- | --- | --- | --- |\n| G2 | 0.125 | — | 25.00 / 298.15 | #/2/candidates/0 |\n"
                            "| L3 | 0.125 | — | 25.00 / 298.15 | #/2/candidates/0 |\n\n"
                            "## Literature\n\n| 단계 | 원문·위치 | 기질 관계 | 조건 | 결과·측정 범위 |\n"
                            "| --- | --- | --- | --- | --- |\n"
                            f"| G2 | {source} | Similar | Recorded | Result |\n"
                            f"| L3 | {source} | Same | Recorded | Result |\n\n")
        matrix_header = "| " + " | ".join(headers) + " |\n| --- | --- | --- | --- | --- |\n"
        matrix_rows = ["| " + " | ".join(r["table_cells"]) + " |\n" for r in rows]
        clean = crosswalk_report + matrix_header + "".join(matrix_rows)
        pin()
        self.markdown.write_text(crosswalk_report + "A legacy comparison.\n", encoding="utf-8")
        self.assertEqual(self.invoke()[0], 0)
        display = {"table_contract": "candidate-precedent-five-column-v1", "headers": headers, "rows": rows}
        pinned = pin(display)
        self.markdown.write_text(clean, encoding="utf-8")
        self.assertEqual(self.invoke()[0], 0)
        first = matrix_rows[0]
        for report, issue in (
            (crosswalk_report, {"code": "missing_table"}),
            (clean.replace(first, ""), {"code": "missing_row", "row": 1}),
            (clean.replace(first, first * 2), {"code": "duplicate_row", "row": 1}),
            (clean.replace(first, first.replace("모델 슬롯", "base")), {"code": "cell_mismatch", "row": 1, "column": 5}),
            (clean.replace(first, first.replace("모델 슬롯", rows[1]["table_cells"][4])),
             {"code": "cell_mismatch", "row": 1, "column": 5}),
            (clean.replace(first, first.replace(url, "https://example.org/other")), {"code": "cell_mismatch", "row": 1, "column": 2}),
            (clean.replace(first, first.replace("Example 1", "Example 2")), {"code": "cell_mismatch", "row": 1, "column": 2}),
            (clean.replace(first, first.replace("I[Cu]I", "[Cu]I")), {"code": "cell_mismatch", "row": 1, "column": 3}),
            (clean.replace(first, first.replace("G2 · Parrot", "X2 · Parrot")), {"code": "unexpected_row"}),
        ):
            with self.subTest(issue=issue):
                self.markdown.write_text(report, encoding="utf-8")
                code, result = self.invoke()
                self.assertEqual(code, 1, result)
                details = [{k: v for k, v in item.items() if k != "line"}
                           for item in result["candidate_precedent_issues"]]
                self.assertIn(issue, details)
                self.assertNotIn(url, result["error"])
        self.markdown.write_text(clean, encoding="utf-8")
        pinned.write_bytes(pinned.read_bytes() + b" ")
        self.assertIn("fingerprint mismatch", self.invoke()[1]["error"])
        pin({**display, "rows": [rows[0], rows[0], *rows[2:]]})
        self.assertIn("Invalid declared candidate comparison", self.invoke()[1]["error"])
        incorrect = rows[0]["table_cells"].copy()
        incorrect[1] = incorrect[1].replace(url, "https://example.org/other")
        pin({**display, "rows": [{**rows[0], "table_cells": incorrect}, *rows[1:]]})
        self.assertIn("Invalid declared candidate comparison", self.invoke()[1]["error"])
        for candidate_ref in ({"source_id": "unlisted", "locator": "CSV line 32"},
                              {"source_id": "Parrot", "locator": "CSV line 99999"},
                              {"source_id": "ASKCOS", "locator": "CSV line 32"}):
            changed_pair = {**pair_records[0], "candidate_ref": candidate_ref}
            changed_cells = rows[0]["table_cells"].copy()
            changed_cells[0] = f"G2 · Parrot 1순위 · {candidate_ref['locator']}"
            pin({**display, "rows": [{**rows[0], "table_cells": changed_cells}, *rows[1:]]},
                {**comparison, "pairs": [changed_pair, *pair_records[1:]]})
            result = self.invoke()[1]
            self.assertIn("Invalid declared candidate comparison", result.get("error", ""), result)

        matrix = matrix_header + "".join(matrix_rows)
        heading = "### 5.2 Candidate comparison\n\n"
        dedicated = crosswalk_report + heading
        field = "candidate_precedent_layout_issues"
        pin(display)
        self.markdown.write_text(dedicated + matrix + "\n- Legacy prose.\n", encoding="utf-8")
        self.assertEqual(self.invoke()[0], 0)
        pin({**display, "layout_contract": "unknown-layout"})
        self.assertIn("Invalid declared candidate comparison", self.invoke()[1]["error"])
        pin({**display, "layout_contract": "candidate-precedent-table-only-v1"})
        for report in (dedicated + matrix, dedicated + matrix + "\n### Analysis\n\nSeparate analysis.\n"):
            self.markdown.write_text(report, encoding="utf-8")
            code, result = self.invoke()
            self.assertEqual(code, 0, result)

        extras = ("Extra prose.\n", "- Extra list.\n", "| Extra | Table |\n| --- | --- |\n| 1 | 2 |\n",
                  "#### Nested heading\n\nExtra prose.\n")
        failures = [(dedicated + matrix + "\n" + extra, "extra_subsection_block",
                     len((dedicated + matrix).splitlines()) + 2) for extra in extras]
        failures.extend([
            (dedicated + "Lead-in prose.\n\n" + matrix, "extra_subsection_block", len(dedicated.splitlines()) + 1),
            (clean, "missing_subsection", len(crosswalk_report.splitlines()) + 1),
            (dedicated + heading + matrix, "missing_subsection", len((dedicated + heading).splitlines()) + 1),
        ])
        for report, issue, number in failures:
            with self.subTest(layout=issue, line=number):
                self.markdown.write_text(report, encoding="utf-8")
                code, result = self.invoke()
                self.assertEqual(code, 1, result)
                self.assertIn({"code": issue, "line": number}, result[field])

        chapter_display = {**display, "layout_contract": "candidate-precedent-table-only-v1",
                           "literature_layout_contract": "literature-tables-only-v1"}
        body = dedicated + matrix
        analysis = "\n### 5.3 Interpretation\n\nA duplicated candidate recap.\n"
        other_table = "| Other | Stats |\n| --- | --- |\n| 1 | 2 |\n"
        pin(chapter_display)
        accepted = (body, body.replace("## Literature", "## 5. \ubb38\ud5cc"),
                    body + "\n## Assessment\n\nSource-backed judgment.\n")
        for draft in accepted:
            self.markdown.write_text(draft, encoding="utf-8")
            code, result = self.invoke()
            self.assertEqual(code, 0, result)

        prefix, crosswalk_table = crosswalk_report.split("## Literature\n\n", 1)
        half = crosswalk_table.splitlines(keepends=True)
        split = "".join(half[:3]) + "\n" + "".join(half[:2] + half[3:])
        cases = [
            (body + analysis, "extra_chapter_block", "A duplicated candidate recap."),
            (body.replace("## Literature\n\n", "## Literature\n\nUnneeded lead-in.\n\n"),
             "extra_chapter_block", "Unneeded lead-in."),
            (body + "\n### Notes\n\n- Surplus list.\n", "extra_chapter_block", "- Surplus list."),
            (body + "\n### Stats\n\n" + other_table, "extra_chapter_block", "| Other | Stats |"),
            (body.replace(crosswalk_table, split), "extra_chapter_block", half[0].strip()),
            (body.replace("## Literature", "## Evidence"), "missing_chapter", matrix_header.splitlines()[0]),
            (body + "\n## 8. Literature\n", "ambiguous_chapter", "## 8. Literature"),
            (body.replace(heading, "## Other chapter\n\n" + heading), "misplaced_table", matrix_header.splitlines()[0]),
            (prefix + "## Other chapter\n\n" + crosswalk_table + "## Literature\n\n" + heading + matrix,
             "misplaced_table", half[0].strip()),
            (prefix + "## Literature\n\n" + heading + matrix + "\n### Crosswalk\n\n" + crosswalk_table,
             "misplaced_table", matrix_header.splitlines()[0]),
        ]
        for draft, issue, marker in cases:
            with self.subTest(chapter=issue, marker=marker):
                self.markdown.write_text(draft, encoding="utf-8")
                code, result = self.invoke()
                self.assertEqual(code, 1, result)
                line = max(i for i, item in enumerate(draft.splitlines(), 1) if item == marker)
                self.assertIn({"code": issue, "line": line}, result["literature_chapter_layout_issues"])
        pin({**display, "layout_contract": "candidate-precedent-table-only-v1"})
        self.markdown.write_text(body + analysis, encoding="utf-8")
        self.assertEqual(self.invoke()[0], 0)
        for prerequisites in ({**display, "literature_layout_contract": "literature-tables-only-v1"},
                              {**chapter_display, "literature_layout_contract": "unknown"}):
            pin(prerequisites)
            self.assertIn("Invalid declared candidate comparison", self.invoke()[1]["error"])

    def test_current_yield_rows_are_exact_and_opt_in(self):
        section = "report-facts/research-sections/yield_input_distinction.json"
        status = {"yield_execution_status": "completed", "yield_evidence": "unsupported", "applicability": "unknown"}
        facts = [
            {**status, "report_step": "A1", "current_generic_percent": 0, "validated_yield_percent": 0},
            {**status, "report_step": "A2", "current_generic_percent": 112.25, "validated_yield_percent": None},
        ]
        headers = ["단계", "탐색값 %", "원시 실행 상태", "근거 상태", "단계 적용성", "검증 수율"]
        rows = [["A1", "0.00", "완료", "미지원", "미확인", "0.00%"],
                ["A2", "112.25", "완료", "미지원", "미확인", "부재"]]
        display = {"table_contract": "current-yield-rows-v1", "headers": headers, "rows": rows}
        field = "current_yield_row_issues"

        def pin(section_facts):
            self.write_research_facts(section, {"yield_input_distinction": section_facts})

        def report(data):
            return MARKDOWN + "\n" + "".join("| " + " | ".join(row) + " |\n"
                                             for row in [headers, ["---"] * 6, *data])

        clean = report(rows)
        swapped = clean.replace("| 미지원 |", "| 탐색적 |")
        pin({"current_yield_rows": facts})
        self.markdown.write_text(swapped, encoding="utf-8")
        self.assertEqual(self.invoke()[0], 0)
        pinned = {"current_yield_rows": facts, "current_yield_display": display}
        pin(pinned)
        self.markdown.write_text(clean, encoding="utf-8")
        self.assertEqual(self.invoke()[0], 0)

        for draft, issue in (
            (swapped, {"code": "cell_mismatch", "row": 1, "column": 4, "expected": "미지원"}),
            (report(rows[:1]), {"code": "missing_row", "row": 2}),
            (report([*rows, rows[0]]), {"code": "duplicate_row", "row": 1}),
        ):
            with self.subTest(issue=issue):
                self.markdown.write_text(draft, encoding="utf-8")
                code, result = self.invoke()
                self.assertEqual(code, 1)
                self.assertIn(issue, [{key: value for key, value in item.items() if key != "line"}
                                      for item in result[field]])

        self.markdown.write_text(clean, encoding="utf-8")
        for bad in ({**pinned, "current_yield_display": {**display, "rows": rows[:1]}},
                    {**pinned, "current_yield_rows": [facts[0], {k: v for k, v in facts[1].items()
                                                               if k != "validated_yield_percent"}]}):
            with self.subTest(bad=bad):
                pin(bad)
                code, result = self.invoke()
                self.assertEqual(code, 1)
                self.assertIn("Invalid declared current yield display", result["error"])

    def test_yield_order_probe_requires_exact_declared_pairs(self):
        section = "report-facts/research-sections/yield_input_distinction.json"
        facts = {
            "current_generic_percent": {"A1": 60.0879, "A2": 0},
            "probe_original_percent": {"A1": 62.21, "A2": 0},
            "probe_reversed_percent": {"A1": 60.09, "A2": 113.24},
            "current_matches_probe": {"A1": "reversed", "A2": "original"},
        }
        headers = ["단계", "원순서 수율 %", "역순서 수율 %", "현재값과 일치"]
        rows = [["A1", "62.21", "60.09", "역순서"], ["A2", "0.00", "113.24", "원순서"]]
        display = {"table_contract": "yield-order-probe-rows-v1", "headers": headers, "rows": rows}
        pinned = {**facts, "order_probe_display": display}

        def pin(values, *, declared=True):
            self.write_research_facts(section, {"yield_input_distinction": values}, declared=declared)

        def table(data):
            return "".join("| " + " | ".join(row) + " |\n" for row in [headers, ["---"] * 4, *data])

        pin(facts)
        self.assertEqual(self.invoke()[0], 0)
        pin(pinned, declared=False)
        self.assertEqual(self.invoke()[0], 0)
        pin(pinned)
        clean = MARKDOWN + "\n" + table(rows)
        self.markdown.write_text(clean, encoding="utf-8")
        self.assertEqual(self.invoke()[0], 0)
        cases = (
            ("", {"code": "missing_row", "row": 1}),
            (table(rows[:1]), {"code": "missing_row", "row": 2}),
            (table([["A1", "60.09", "62.21", "역순서"], rows[1]]),
             {"code": "cell_mismatch", "row": 1, "column": 2, "expected": "62.21"}),
            (table([[*rows[0][:3], "원순서"], rows[1]]),
             {"code": "cell_mismatch", "row": 1, "column": 4, "expected": "역순서"}),
            (table([*rows, rows[0]]), {"code": "duplicate_row", "row": 1}),
            (table(rows) + "\n" + table(rows), {"code": "duplicate_table"}),
        )
        for draft, issue in cases:
            with self.subTest(issue=issue):
                self.markdown.write_text(MARKDOWN + "\n" + draft, encoding="utf-8")
                code, result = self.invoke()
                self.assertEqual(code, 1, result)
                self.assertIn(issue, [{key: value for key, value in item.items() if key != "line"}
                                      for item in result["order_probe_row_issues"]])

        self.markdown.write_text(clean, encoding="utf-8")
        for changed in (
            {"order_probe_display": {**display, "rows": rows[:1]}},
            {"probe_original_percent": {"A1": 62.21, "A3": 0}},
            {"probe_reversed_percent": {"A1": 60.08, "A2": 113.24}},
            {"probe_reversed_percent": {"A1": 60.09, "A2": True}},
            {"probe_original_percent": {"A1": 62.21, "A2": float("inf")}},
            {"current_matches_probe": {"A1": "original", "A2": "original"}},
        ):
            with self.subTest(changed=changed):
                pin({**pinned, **changed})
                code, result = self.invoke()
                self.assertEqual(code, 1, result)
                self.assertIn("Invalid declared yield order-probe display", result["error"])

    def test_target_epi_rows_and_verification_limits_are_pinned_and_opt_in(self):
        section = "report-facts/research-sections/target_physical_properties.json"
        literature = {"normal_boiling_point_status": "unverified",
                      "vapor_pressure_at_25_c_status": "unverified"}
        facts = {
            "gefitinib": {"epi_estimates": {"melting_point_c": 238.697, "normal_boiling_point_c": 555.872,
                                           "vapor_pressure_mmhg_at_25_c": 5.05224e-12}, "literature": literature},
            "linezolid": {"epi_estimates": {"melting_point_c": 221.704, "normal_boiling_point_c": 519.494,
                                           "vapor_pressure_mmhg_at_25_c": 6.92131e-11}, "literature": literature},
            "method": {"equivalence": {"reference_implementation": "EPA EPI Suite for Windows",
                                       "reference_version": "4.11", "status": "unverified"}},
        }
        headers = ["물질", "MP °C", "정상 BP °C", "25°C 증기압 mmHg"]
        rows = [["gefitinib", "238.70", "555.87", "5.05e-12"], ["linezolid", "221.70", "519.49", "6.92e-11"]]
        statements = ["검토한 근거에서 gefitinib의 정상 끓는점과 25 °C 증기압 실측값은 확인되지 않았다.",
                      "검토한 근거에서 linezolid의 정상 끓는점과 25 °C 증기압 실측값은 확인되지 않았다.",
                      "Windows EPA EPI Suite v4.11과의 동등성은 미검증이다."]
        display = {"table_contract": "target-epi-property-rows-v1", "headers": headers,
                   "rows": rows, "verification_statements": statements}
        pinned = {**facts, "estimates_display": display}
        field = "target_epi_row_issues"

        def pin(properties, *, declared=True):
            return self.write_research_facts(section, {"target_physical_properties": properties}, declared=declared)

        def table(data):
            return "".join("| " + " | ".join(row) + " |\n" for row in [headers, ["---"] * 4, *data])

        def report(data, limits=statements):
            return MARKDOWN + "\n" + table(data) + "\n" + " ".join(limits) + "\n"

        observed_omission = MARKDOWN + "\nEPI 추정 녹는점은 gefitinib 238.70 °C, linezolid 221.70 °C이다.\n"
        self.markdown.write_text(observed_omission, encoding="utf-8")
        pin(facts)
        self.assertEqual(self.invoke()[0], 0)
        pin(pinned, declared=False)
        self.assertEqual(self.invoke()[0], 0)
        pin(pinned)
        code, result = self.invoke()
        self.assertEqual(code, 1)
        self.assertEqual(result[field], [{"code": "missing_table"}, *[
            {"code": "missing_verification_statement", "row": row} for row in range(1, 4)
        ]])

        clean = report(rows)
        equivalent = clean.replace("5.05e-12", "5.05 × 10⁻¹²").replace("6.92e-11", "6.92 x 10^-11")
        for valid in (clean, equivalent.replace("25 °C 증기압", "25  °C 증기압")):
            self.markdown.write_text(valid, encoding="utf-8")
            self.assertEqual(self.invoke()[0], 0)

        for draft, issue in (
            (clean.replace("555.87", ""), {"code": "cell_mismatch", "row": 1, "column": 3}),
            (clean.replace("6.92e-11", ""), {"code": "cell_mismatch", "row": 2, "column": 4}),
            (clean.replace("6.92e-11", "6.92e-12"), {"code": "cell_mismatch", "row": 2, "column": 4}),
            (report(rows, statements[:2]), {"code": "missing_verification_statement", "row": 3}),
            (report(rows, statements[1:]), {"code": "missing_verification_statement", "row": 1}),
            (report(rows[:1]), {"code": "missing_row", "row": 2}),
            (report([*rows, rows[0]]), {"code": "duplicate_row", "row": 1}),
            (clean + "\n" + table(rows), {"code": "duplicate_table"}),
        ):
            with self.subTest(issue=issue):
                self.markdown.write_text(draft, encoding="utf-8")
                code, result = self.invoke()
                self.assertEqual(code, 1)
                self.assertIn(issue, [{key: value for key, value in item.items() if key != "line"}
                                      for item in result[field]])

        self.markdown.write_text(clean, encoding="utf-8")
        tampered = {**pinned, "estimates_display": {**display, "rows": rows[:1]}}
        path = pin(tampered)
        self.assertEqual(self.invoke()[1]["error"], "Invalid declared target EPI estimate display")
        path = pin(pinned)
        path.write_bytes(path.read_bytes() + b"\n")
        self.assertEqual(self.invoke()[1]["error"], "Target physical properties fingerprint mismatch")

    def test_course_v2_matches_resolved_roles_and_rejects_short_rows(self):
        from copy import deepcopy
        from scripts.check_report import declared_display_rows, enriched_table_issues

        _, heading, headers, ids = ENRICHED_DISPLAYS["course_sources"]
        schema = "course-sources-table-v2"
        headers = (*headers, "문헌 실험의 역할")
        spec = (schema, heading, headers, ids)
        roles = {step: f"Recorded experimental role for {step}." for step in ids}
        source = "report-facts/research-sections/chemical_interpretation.json"
        path = self.folder / source
        path.parent.mkdir(parents=True)
        bound = {step: {"course_explanation": {"experimental_roles": roles[step]}} for step in ids}
        raw = json.dumps({"chemical_interpretation": bound}).encode()
        path.write_bytes(raw)
        pin = {"bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest()}
        rows = [{"id": step, "table_cells": [step, "Verified evidence", f"[Primary](https://example.org/{step})" +
                (" · [Experiment](https://example.org/G2/experiment)" if step == "G2" else ""), roles[step]],
                 "sources": [{"path": source, **pin, "locator": ", ".join(
                     f"/chemical_interpretation/{step}/course_explanation/{key}"
                     for key in ("evidence_level", "primary_urls", "experimental_roles"))}]} for step in ids]
        display = {"schema": schema, "heading": heading, "headers": list(headers), "rows": rows}
        self.assertEqual(declared_display_rows(display, spec, self.folder, {source: pin}), rows)

        for change in ("blank", "swapped", "forged", "locator"):
            with self.subTest(change=change):
                altered = deepcopy(display)
                first, second = altered["rows"][:2]
                if change == "locator":
                    first["sources"][0]["locator"] = first["sources"][0]["locator"].replace(
                        "/G1/course_explanation/experimental_roles", "/G2/course_explanation/experimental_roles")
                else:
                    first["table_cells"][3] = {
                        "blank": "", "swapped": second["table_cells"][3], "forged": "Invented role.",
                    }[change]
                with self.assertRaisesRegex(ValueError, "Invalid declared"):
                    declared_display_rows(altered, spec, self.folder, {source: pin})

        def line(cells):
            return "| " + " | ".join(cells) + " |"

        report = [f"### {heading}", line(headers), line(["---"] * 4), *[line(row["table_cells"]) for row in rows]]
        self.assertEqual(enriched_table_issues(report, [(0, 3, heading)], [1], "course_sources", spec, rows,
                                               display_schema=schema), [])
        report[3] = line(rows[0]["table_cells"][:3])
        self.assertEqual(enriched_table_issues(report, [(0, 3, heading)], [1], "course_sources", spec, rows,
                                               display_schema=schema),
                         [{"display": "course_sources", "row": 1, "code": "cell_mismatch", "line": 4, "column": 4}])

    def test_target_epi_versions_bind_only_their_declared_verification_statements(self):
        from copy import deepcopy
        from scripts.check_report import (
            TARGET_EPI_CAUSE_CONTRACT, TARGET_EPI_PREDICTION_FORM_CONTRACT, target_epi_display, target_epi_diagnostic,
        )

        section = "report-facts/research-sections/target_physical_properties.json"
        source = "targets/gefitinib/research/epi/target-physical-facts.json"
        locator = "/target_physical_properties/gefitinib/literature/melting_point"
        measured = {
            "range_c": [193, 195], "solid_form": "anhydrous crystalline Form I",
            "method": "Buchi melting-point apparatus", "primary_url": "https://example.org/patent",
            "primary_locator": "Patent A, paragraphs [0060]-[0061]",
            "additional_dsc_peak_c": 194.2, "additional_dsc_conditions": "sealed pan, 10 °C/min, nitrogen",
            "additional_dsc_locator": "paragraphs [0060]-[0061] and Figure 2a",
        }
        source_file = self.folder / source
        source_file.parent.mkdir(parents=True)
        identities = {"gefitinib": "XGALLCVXEZPNRQ-UHFFFAOYSA-N",
                      "linezolid": "TYZROVQLWOKYKF-ZDUSSCGKSA-N"}
        explicit_form = "The SMILES-only estimate does not specify a crystal form."

        def write_source(record, form=explicit_form, linezolid_key=identities["linezolid"]):
            raw = json.dumps({"target_physical_properties": {
                "gefitinib": {"inchikey": identities["gefitinib"], "literature": {"melting_point": record}},
                "linezolid": {"inchikey": linezolid_key},
                "method": {"input": "SMILES only"},
                "interpretation_limits": {"solid_form": form} if form is not None else {},
            }}).encode()
            source_file.write_bytes(raw)
            return {"bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest()}

        pin = write_source(measured)
        relationship = {
            "shared_reported_solid_form": "anhydrous crystalline Form I",
            "physical_specimen_identity": "not_verified", "batch_identity": "not_verified",
            "primary_locator": "Patent A, paragraphs [0060]-[0061] and Figure 2a",
            "source": {"path": source, **pin, "locator": locator},
        }
        properties = {target: {
            "inchikey": identities[target], "estimated_structure_form": "neutral",
            "epi_estimates": {"melting_point_c": 200, "normal_boiling_point_c": 500,
                              "vapor_pressure_mmhg_at_25_c": 1e-10},
            "literature": {"normal_boiling_point_status": "unverified", "vapor_pressure_at_25_c_status": "unverified"},
        } for target in ("gefitinib", "linezolid")}
        properties["method"] = {"equivalence": {"reference_implementation": "EPA EPI Suite for Windows",
                                                "reference_version": "4.11", "status": "unverified"}}
        legacy = target_epi_display(properties)
        properties["gefitinib"]["literature"]["melting_point"] = {**measured, "mp_dsc_source_relationship": relationship}
        self.assertEqual(target_epi_display(properties), legacy)
        version = "target-epi-property-rows-v2"
        current = target_epi_display(properties, contract=version, root=self.folder, inventory={source: pin})
        statement = ("gefitinib의 녹는점과 DSC 피크에 보고된 결정형은 모두 anhydrous crystalline Form I이다. "
                     "두 측정의 시료 또는 배치가 동일했는지는 검토한 근거에서 확인되지 않았다.")
        self.assertEqual(current, {**legacy, "table_contract": version,
                                   "verification_statements": [*legacy["verification_statements"], statement]})
        properties["linezolid"]["literature"]["melting_point"] = {"range_c": [181.5, 182.5]}
        cause = {"status": "unresolved", "scope": "both target melting-point estimate versus measurement comparisons",
                 "crystal_form_causal_attribution": "not_established"}
        properties["interpretation_limits"] = {"prediction_measurement_gap_cause": cause, "solid_form": explicit_form}
        v3 = target_epi_display(properties, contract=TARGET_EPI_CAUSE_CONTRACT,
                                root=self.folder, inventory={source: pin})
        cause_statement = "두 표적 모두 추정 녹는점과 실측 녹는점 차이의 원인은 확인되지 않았다."
        self.assertEqual(v3, {**current, "table_contract": TARGET_EPI_CAUSE_CONTRACT,
                              "verification_statements": [*current["verification_statements"], cause_statement]})

        manifest_path = self.folder / "job-manifest.json"

        def declare(display, facts=properties, source_fingerprint=pin):
            self.write_research_facts(section, {"target_physical_properties": {**facts, "estimates_display": display}})
            manifest = json.loads(manifest_path.read_bytes())
            manifest["files"][source] = source_fingerprint
            manifest_path.write_text(json.dumps(manifest), encoding="utf-8")

        report = ["# Report", "", *["| " + " | ".join(row) + " |"
                                   for row in [legacy["headers"], ["---"] * 4, *legacy["rows"]]],
                  "", *[f"- {value}" for value in legacy["verification_statements"]]]
        declare(legacy)
        self.assertIsNone(target_epi_diagnostic(self.folder, report))
        declare(current)
        self.assertEqual(target_epi_diagnostic(self.folder, report)[2],
                         [{"code": "missing_verification_statement", "row": 4}])
        self.assertIsNone(target_epi_diagnostic(self.folder, [*report, f"- {statement}"]))
        v2_report = [*report, f"- {statement}"]
        v3_report = [*v2_report, f"- {cause_statement}"]
        declare(v3)
        self.assertEqual(target_epi_diagnostic(self.folder, v2_report)[2],
                         [{"code": "missing_verification_statement", "row": 5}])
        self.assertIsNone(target_epi_diagnostic(self.folder, v3_report))
        for bad_cause in (None, "unresolved", {}, {**cause, "status": "resolved"},
                          {**cause, "scope": "gefitinib only"},
                          {**cause, "crystal_form_causal_attribution": "established"}):
            with self.subTest(cause=bad_cause):
                changed = deepcopy(properties)
                changed["interpretation_limits"] = ({"prediction_measurement_gap_cause": bad_cause}
                                                     if bad_cause is not None else {})
                declare(v3, changed)
                with self.assertRaisesRegex(ValueError, "Invalid declared target EPI melting-point gap cause"):
                    target_epi_diagnostic(self.folder, v3_report)
                declare(current, changed)
                self.assertIsNone(target_epi_diagnostic(self.folder, v2_report))
        changed = deepcopy(properties)
        del changed["linezolid"]["literature"]["melting_point"]
        declare(v3, changed)
        with self.assertRaisesRegex(ValueError, "Invalid declared target EPI melting-point gap cause"):
            target_epi_diagnostic(self.folder, v3_report)
        declare({**v3, "verification_statements": v3["verification_statements"][:-1]})
        with self.assertRaisesRegex(ValueError, "Invalid declared target EPI estimate display"):
            target_epi_diagnostic(self.folder, v3_report)
        declare(v3)
        section_path = self.folder / section
        section_path.write_bytes(section_path.read_bytes() + b"\n")
        with self.assertRaises(ValueError):
            target_epi_diagnostic(self.folder, v3_report)

        v4 = target_epi_display(properties, contract=TARGET_EPI_PREDICTION_FORM_CONTRACT,
                                root=self.folder, inventory={source: pin})
        form_statement = "SMILES만으로 얻은 추정값은 결정형을 지정하지 않는다."
        self.assertEqual(v4, {**v3, "table_contract": TARGET_EPI_PREDICTION_FORM_CONTRACT,
                              "verification_statements": [*v3["verification_statements"], form_statement]})
        v4_report = [*v3_report, f"- {form_statement}"]
        declare(v3)
        self.assertIsNone(target_epi_diagnostic(self.folder, v3_report))
        declare(v4)
        self.assertEqual(target_epi_diagnostic(self.folder, v3_report)[2],
                         [{"code": "missing_verification_statement", "row": 6}])
        self.assertIsNone(target_epi_diagnostic(self.folder, v4_report))
        for form in (None, False, "The estimate specifies a crystal form."):
            with self.subTest(prepared_form=form):
                changed = deepcopy(properties)
                limits = changed["interpretation_limits"]
                if form is None:
                    del limits["solid_form"]
                else:
                    limits["solid_form"] = form
                declare(v4, changed)
                with self.assertRaisesRegex(ValueError, "Invalid declared target EPI prediction crystal-form scope"):
                    target_epi_diagnostic(self.folder, v4_report)
        for raw_form, key in ((None, identities["linezolid"]), ("Crystal Form I", identities["linezolid"]),
                              (explicit_form, identities["gefitinib"])):
            with self.subTest(source_form=raw_form, identity=key):
                changed_pin = write_source(measured, raw_form, key)
                changed = deepcopy(properties)
                changed["gefitinib"]["literature"]["melting_point"]["mp_dsc_source_relationship"]["source"].update(changed_pin)
                declare(v4, changed, changed_pin)
                with self.assertRaisesRegex(ValueError, "Invalid declared target EPI prediction crystal-form scope"):
                    target_epi_diagnostic(self.folder, v4_report)
                declare(v3, changed, changed_pin)
                self.assertIsNone(target_epi_diagnostic(self.folder, v3_report))
        write_source(measured)
        alternate = "targets/gefitinib/research/epi/other.json"
        (self.folder / alternate).write_bytes(source_file.read_bytes())
        changed = deepcopy(properties)
        changed["gefitinib"]["literature"]["melting_point"]["mp_dsc_source_relationship"]["source"]["path"] = alternate
        declare(v4, changed)
        manifest = json.loads(manifest_path.read_bytes())
        manifest["files"][alternate] = pin
        manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "Invalid declared target EPI prediction crystal-form scope"):
            target_epi_diagnostic(self.folder, v4_report)
        declare(v4)
        source_file.write_bytes(source_file.read_bytes() + b" ")
        with self.assertRaisesRegex(ValueError, "Invalid declared MP/DSC relationship"):
            target_epi_diagnostic(self.folder, v4_report)
        write_source(measured)

        for key, value in (("physical_specimen_identity", "verified"), ("batch_identity", False),
                           ("shared_reported_solid_form", "Form II")):
            with self.subTest(key=key):
                changed = deepcopy(properties)
                changed["gefitinib"]["literature"]["melting_point"]["mp_dsc_source_relationship"][key] = value
                declare(current, changed)
                with self.assertRaisesRegex(ValueError, "Invalid declared MP/DSC relationship"):
                    target_epi_diagnostic(self.folder, report)
        for key, value in (("path", "../outside.json"), ("locator", "/wrong"), ("sha256", "0" * 64),
                           ("bytes", pin["bytes"] + 1)):
            with self.subTest(key=key):
                changed = deepcopy(properties)
                changed["gefitinib"]["literature"]["melting_point"]["mp_dsc_source_relationship"]["source"][key] = value
                declare(current, changed)
                with self.assertRaisesRegex(ValueError, "Invalid declared MP/DSC relationship"):
                    target_epi_diagnostic(self.folder, report)
        for key, value in (("range_c", [190, 192]), ("solid_form", "Form II"), ("additional_dsc_peak_c", 195.0)):
            with self.subTest(source_record=key):
                changed = deepcopy(properties)
                changed_pin = write_source({**measured, key: value})
                changed["gefitinib"]["literature"]["melting_point"]["mp_dsc_source_relationship"]["source"].update(changed_pin)
                declare(current, changed, changed_pin)
                with self.assertRaisesRegex(ValueError, "Invalid declared MP/DSC relationship"):
                    target_epi_diagnostic(self.folder, report)

    def test_declared_measured_property_rows_are_exact_and_opt_in(self):
        alpha_url, beta_url = "https://example.org/patent/alpha", "https://example.org/patent/beta"
        records = [
            {"target": "alpha", "primary_url": alpha_url, "primary_locator": "paragraphs [0060]-[0061]",
             "range_c": [193, 195], "solid_form": "anhydrous crystalline Form I",
             "method": "Buchi melting-point apparatus", "additional_dsc_peak_c": 194.2,
             "additional_dsc_conditions": "sealed aluminum pan, 10 °C/min, nitrogen",
             "additional_dsc_locator": "paragraph [0061] and Figure 2a"},
            {"target": "beta", "primary_url": beta_url, "primary_locator": "Example 5, step 7",
             "range_c": [181.5, 182.5], "sample_description": "off-white solid",
             "solid_form": "unspecified", "method": "unspecified"},
        ]
        display = {
            "table_contract": "measured-target-property-rows-v1",
            "headers": ["물질", "측정 항목", "실측값·단위", "형태·측정 조건", "출처"],
            "rows": [
                ["alpha", "MP", "193–195 °C", "anhydrous crystalline Form I · Buchi melting-point apparatus",
                 f"[원문]({alpha_url}) paragraphs [0060]-[0061]"],
                ["alpha", "DSC 피크", "194.2 °C", "anhydrous crystalline Form I · DSC · sealed aluminum pan, 10 °C/min, nitrogen",
                 f"[원문]({alpha_url}) paragraph [0061] and Figure 2a"],
                ["beta", "MP", "181.5–182.5 °C", "결정형 미지정 · 측정법 미지정 · off-white solid",
                 f"[원문]({beta_url}) Example 5, step 7"],
            ],
        }
        methods = {"condition_artifacts": [], "measured_melting_points": records}
        field = "measured_property_row_issues"

        def pin(contract):
            self.write_research_facts(METHOD_SECTION, {"required_method_sources": contract})

        def row(cells):
            return "| " + " | ".join(cells) + " |\n"

        def report(rows):
            return MARKDOWN + "\n" + row(display["headers"]) + row(["---"] * 5) + "".join(map(row, rows))

        pin(methods)
        self.assertEqual(self.invoke()[0], 0)
        pin({**methods, "measured_property_display": display})
        rows = display["rows"]
        clean = report(rows)
        for markdown in (clean, clean.replace("[원문]", "[특허]")):
            self.markdown.write_text(markdown, encoding="utf-8")
            self.assertEqual(self.invoke()[0], 0)

        translated = clean.replace("| alpha |", "| 알파 |").replace("| beta |", "| 베타 |")
        self.markdown.write_text(translated, encoding="utf-8")
        code, result = self.invoke()
        self.assertEqual(code, 1)
        self.assertIn("Copy the first two cells (target and measurement) exactly", result["error"])
        self.assertEqual(result[field], [
            {"code": "missing_row", "row": 1, "expected_identity": {"target": "alpha", "measurement": "MP"}},
            {"code": "missing_row", "row": 2, "expected_identity": {"target": "alpha", "measurement": "DSC 피크"}},
            {"code": "missing_row", "row": 3, "expected_identity": {"target": "beta", "measurement": "MP"}},
        ])
        serialized = json.dumps(result, ensure_ascii=False)
        for value in ("알파", "베타", alpha_url, beta_url, "194.2 °C"):
            self.assertNotIn(value, serialized)

        for wrong_width in (rows[0][:-1], [*rows[0], "extra"]):
            with self.subTest(width=len(wrong_width)):
                markdown = report([wrong_width, *rows[1:]])
                self.markdown.write_text(markdown, encoding="utf-8")
                code, result = self.invoke()
                self.assertEqual(code, 1)
                self.assertIn("malformed table row", result["error"])
                self.assertNotIn(field, result)
                with self.assertRaisesRegex(ValueError, "malformed table row"):
                    measured_property_diagnostic(self.folder, markdown.splitlines())

        for markdown, issue in (
            (clean.replace("anhydrous crystalline Form I · Buchi", "Buchi"),
             {"code": "cell_mismatch", "row": 1, "column": 4}),
            (clean.replace("결정형 미지정 · ", ""), {"code": "cell_mismatch", "row": 3, "column": 4}),
            (clean.replace("측정법 미지정 · ", ""), {"code": "cell_mismatch", "row": 3, "column": 4}),
            (report([rows[0], rows[2]]) + "\nDSC 피크 194.2 °C\n",
             {"code": "missing_row", "row": 2, "expected_identity": {"target": "alpha", "measurement": "DSC 피크"}}),
            (clean.replace("194.2 °C", "194.3 °C"), {"code": "cell_mismatch", "row": 2, "column": 3}),
            (clean.replace(f"({beta_url})", f"({alpha_url})"), {"code": "cell_mismatch", "row": 3, "column": 5}),
            (clean.replace("and Figure 2a", "and Figure 2b"), {"code": "cell_mismatch", "row": 2, "column": 5}),
            (clean.replace(" Example 5, step 7", ""), {"code": "cell_mismatch", "row": 3, "column": 5}),
            (report([*rows, rows[0]]), {"code": "duplicate_row", "row": 1}),
        ):
            with self.subTest(issue=issue):
                self.markdown.write_text(markdown, encoding="utf-8")
                code, result = self.invoke()
                self.assertEqual(code, 1)
                self.assertIn(issue, [{key: value for key, value in item.items() if key != "line"}
                                      for item in result[field]])

        self.markdown.write_text(clean, encoding="utf-8")
        pin({**methods, "measured_property_display": {**display, "rows": [rows[0], rows[2]]}})
        code, result = self.invoke()
        self.assertEqual(code, 1)
        self.assertIn("Invalid declared measured target property display", result["error"])

        custom_label = "private-fixture/target"
        custom_records = [{**records[0], "target": custom_label}, records[1]]
        custom_rows = [[custom_label, *item[1:]] if item[0] == "alpha" else item for item in rows]
        pin({**methods, "measured_melting_points": custom_records,
             "measured_property_display": {**display, "rows": custom_rows}})
        self.markdown.write_text(report(custom_rows), encoding="utf-8")
        self.assertEqual(self.invoke()[0], 0)
        self.markdown.write_text(translated, encoding="utf-8")
        code, result = self.invoke()
        self.assertEqual(code, 1)
        self.assertEqual(result[field][:2], [{"code": "missing_row", "row": 1}, {"code": "missing_row", "row": 2}])
        self.assertNotIn(custom_label, json.dumps(result))

    def test_measured_property_display_distinguishes_unrecorded_and_unspecified_details(self):
        base = {"target": "alpha", "primary_url": "https://example.org/patent", "primary_locator": "Example 5",
                "range_c": [181.5, 182.5], "additional_dsc_peak_c": 184.2}
        for fields, expected, expected_dsc in (
            ({}, "결정형 미기록 · 측정법 미기록", "결정형 미기록 · DSC"),
            ({"solid_form": None, "method": None}, "결정형 미기록 · 측정법 미기록", "결정형 미기록 · DSC"),
            ({"solid_form": "unspecified", "method": None}, "결정형 미지정 · 측정법 미기록", "결정형 미지정 · DSC"),
            ({"method": "UNSPECIFIED"}, "결정형 미기록 · 측정법 미지정", "결정형 미기록 · DSC"),
        ):
            with self.subTest(fields=fields):
                mp, dsc = measured_property_display([{**base, **fields}])["rows"]
                self.assertEqual(mp[3], expected)
                self.assertEqual(dsc[3], expected_dsc)

    def test_declared_physical_control_rows_are_exact_and_opt_in(self):
        payload = {
            "substance": "acetic anhydride",
            "normal_bp_c": {"epi_estimate": 52.618, "literature_approx": 139, "url": "https://example.org/nist?a=1&b=2"},
            "vp_mmhg_at25c": {"epi_estimate": 264.176, "literature_approx": 5, "url": "https://example.org/osha.pdf"},
        }
        section = "report-facts/research-sections/physical_control.json"
        headers = ["\ubb3c\uc9c8\u00b7\ud56d\ubaa9", "\ucd94\uc815\uac12\u00b7\ub2e8\uc704", "\uc2e4\uce21\uac12\u00b7\ub2e8\uc704", "\uc6d0 \ucd9c\ucc98"]
        bp = ["acetic anhydride\u00b7\uc815\uc0c1 BP", "52.62 \u00b0C", "\uc57d 139 \u00b0C", "[\uc6d0\ubb38](https://example.org/nist?a=1&b=2)"]
        vp = ["acetic anhydride\u00b725\u00b0C \uc99d\uae30\uc555", "264.18 mmHg", "\uc57d 5 mmHg", "[\uc6d0\ubb38](https://example.org/osha.pdf)"]
        field = "physical_control_row_issues"

        def row(values):
            return "| " + " | ".join(values) + " |\n"

        draft = ("# Report\n\n" + row(headers) + "| --- | --- | --- | --- |\n"
                 "| Target A MP | 238.70 | 193-195 | Patent A |\n"
                 "| Target B MP | 221.70 | 181.5-182.5 | Patent B |\n")
        clean = draft + row(bp) + row(vp)
        split = (draft + row(bp) + "\n## Another chapter\n\n"
                 + row(headers) + "| --- | --- | --- | --- |\n" + row(vp))
        self.write_research_facts(section, {"physical_control": payload})
        self.markdown.write_text(draft, encoding="utf-8")
        self.assertEqual(self.invoke()[0], 0)

        display = {"table_contract": "physical-control-rows-v1", "headers": headers, "rows": [bp, vp]}
        pinned = self.write_research_facts(section, {"physical_control": {**payload, "comparison_display": display}})
        for accepted in (clean, clean.replace(bp[-1], bp[-1].replace("\uc6d0\ubb38", "NIST")),
                         clean.replace("Patent A", "Target A evidence")):
            self.markdown.write_text(accepted, encoding="utf-8")
            self.assertEqual(self.invoke()[0], 0)
        for text, issue in (
            (draft, {"code": "missing_row", "row": 1}),
            (draft, {"code": "missing_row", "row": 2}),
            (clean.replace("52.62", "55.62"), {"code": "cell_mismatch", "row": 1, "column": 2}),
            (clean.replace("264.18 mmHg", "264.18 Pa"), {"code": "cell_mismatch", "row": 2, "column": 2}),
            (clean.replace("\uc57d 139", "139"), {"code": "cell_mismatch", "row": 1, "column": 3}),
            (clean.replace(bp[-1], vp[-1]), {"code": "cell_mismatch", "row": 1, "column": 4}),
            (clean.replace(bp[-1], "NIST"), {"code": "cell_mismatch", "row": 1, "column": 4}),
            (clean.replace(bp[-1], "[\u00a0\u200b\u3164](https://example.org/nist?a=1&b=2)"),
             {"code": "cell_mismatch", "row": 1, "column": 4}),
            (clean + row(bp), {"code": "duplicate_row", "row": 1}),
            (split, {"code": "split_table", "row": 2}),
            (draft + "\n" + bp[-1] + " and " + vp[-1] + "\n", {"code": "missing_row", "row": 1}),
            (clean.replace(headers[0], "Other"), {"code": "missing_row", "row": 2}),
        ):
            with self.subTest(issue=issue):
                self.markdown.write_text(text, encoding="utf-8")
                code, result = self.invoke()
                self.assertEqual(code, 1, result)
                self.assertIn(issue, [{k: v for k, v in item.items() if k != "line"} for item in result[field]])
                self.assertNotIn("example.org", result["error"])

        self.markdown.write_text(clean, encoding="utf-8")
        original = pinned.read_bytes()
        pinned.write_bytes(original + b" ")
        self.assertIn("fingerprint mismatch", self.invoke()[1]["error"])
        altered_bp = [bp[0], "55.62 \u00b0C", *bp[2:]]
        self.write_research_facts(section, {"physical_control": {
            **payload, "comparison_display": {**display, "rows": [altered_bp, vp]},
        }})
        self.assertIn("Invalid declared physical control comparison display", self.invoke()[1]["error"])

    def test_literature_crosswalk_checks_exact_step_locator_and_clickable_url(self):
        patent = "https://example.org/linezolid.pdf#page=6"
        shared = "https://example.org/analogues"
        locator = "CN102850288A Example1 [0021–0022]"
        self.write_literature_facts([
            {"step": "L1", "locator": "EP Example25", "url": shared},
            {"step": "L2", "locator": "EP Example16", "url": shared},
            {"step": "L3", "locator": locator, "url": patent},
        ])
        separator = "| --- | --- | --- | --- | --- |\n"
        english = "| Step | Source | 기질 관계 | 조건 | 결과·측정 범위 |\n" + separator
        korean = "| 단계 | 원문·위치 | 기질 관계 | 조건 | 결과·측정 범위 |\n" + separator
        l3 = f"| L3 | [원문]({patent}) {locator.replace(' ', '   ')} | same | conditions | outcome |\n"
        text = ("# Report\n\n" + english
                + f"| L1 | [원문]({shared}) EP Example25 | analogue | conditions | outcome |\n"
                + f"| L2 | [원문]({shared}) EP Example16 | analogue | conditions | outcome |\n\n"
                + korean + l3)
        self.markdown.write_text(text, encoding="utf-8")
        self.assertEqual(self.invoke()[0], 0)
        for label, changed, diagnostic in (
            ("wrong step", text.replace("| L3 |", "| L2 |"), "Missing literature crosswalk row for L3"),
            ("missing row", text.removesuffix(korean + l3), "Missing literature crosswalk row for L3"),
            ("missing link", text.replace(f"[원문]({patent}) ", ""), "use a clickable"),
            ("shared URL, wrong locator", text.replace("EP Example16", "EP Example25"), "undeclared step, locator or URL"),
            ("duplicate across tables", text + "\n" + english + l3, "duplicate crosswalk row"),
            ("missing fragment", text.replace("#page=6", ""), "undeclared step, locator or URL"),
            ("wrong fragment", text.replace("#page=6", "#page=7"), "undeclared step, locator or URL"),
            ("changed locator punctuation", text.replace("[0021–0022]", "[0021-0022]"), "undeclared step, locator or URL"),
            ("unrelated table", text.replace(korean, korean.replace("조건", "Description")), "Missing literature crosswalk row for L3"),
        ):
            with self.subTest(label=label):
                self.markdown.write_text(changed, encoding="utf-8")
                code, record = self.invoke()
                self.assertEqual(code, 1)
                self.assertTrue(any(diagnostic in issue for issue in record["literature_crosswalk_issues"]))
                self.assertEqual(self.markdown.read_text(encoding="utf-8"), changed)

    def test_literature_locator_accepts_only_known_optional_keyword_spaces(self):
        source = "https://example.org/patent#page=6"
        locators = (
            ("CN Example1 [0021–0022]", "CN Example 1 [0021–0022]"),
            ("Sousa TableII.4 entry1", "Sousa Table II.4 entry 1"),
            ("WO ComparativeExample2-1", "WO Comparative Example 2-1"),
            ("EP Example 16", "EP Example16"),
        )
        self.write_literature_facts([{"step": "G2", "locator": declared, "url": source}
                                    for declared, _ in locators])
        table = ("# Report\n\n| Step | Source | 기질 관계 | 조건 | 결과·측정 범위 |\n"
                 "| --- | --- | --- | --- | --- |\n")
        text = table + "".join(f"| G2 | [원문]({source}) {authored} | same | conditions | outcome |\n"
                               for _, authored in locators)
        for variant in ("Comparative Example 2-1", "ComparativeExample 2-1", "Comparative Example2-1"):
            with self.subTest(variant=variant):
                self.markdown.write_text(text.replace("Comparative Example 2-1", variant), encoding="utf-8")
                self.assertEqual(self.invoke()[0], 0)
        for original, wrong in (
            ("EP Example16", "EP Example1 6"),
            ("entry 1", "entry 01"),
            ("Table II.4", "Table I I.4"),
            ("Table II.4", "Table I V.4"),
            ("Table II.4", "Table II .4"),
            ("Comparative Example 2-1", "Example 2-1"),
            ("Comparative Example 2-1", "ComparativeExample 2–1"),
            ("CN Example 1", "CN example 1"),
            ("#page=6", "#page=7"),
        ):
            with self.subTest(wrong=wrong):
                self.markdown.write_text(text.replace(original, wrong), encoding="utf-8")
                code, record = self.invoke()
                self.assertEqual(code, 1)
                self.assertTrue(any("undeclared step, locator or URL" in issue
                                    for issue in record["literature_crosswalk_issues"]))

    def test_literature_locator_does_not_normalize_knesl_punctuation(self):
        source = "https://example.org/knesl"
        locator = "Knesl et al. Molecules2006 11(4),286–297,compound3,p296"
        self.write_literature_facts([{"step": "G2", "locator": locator, "url": source}])
        text = ("# Report\n\n| Step | Source | 기질 관계 | 조건 | 결과·측정 범위 |\n"
                "| --- | --- | --- | --- | --- |\n"
                f"| G2 | [원문]({source}) {locator} | same | conditions | outcome |\n")
        self.markdown.write_text(text.replace("et al.", "et   al."), encoding="utf-8")
        self.assertEqual(self.invoke()[0], 0)
        self.markdown.write_text(text.replace("11(4),286", "11(4), 286"), encoding="utf-8")
        code, record = self.invoke()
        self.assertEqual(code, 1)
        self.assertIn("undeclared step, locator or URL", record["error"])

    def test_literature_locator_spacing_variants_cannot_duplicate_a_tuple(self):
        source = "https://example.org/patent#page=6"
        row = {"step": "G2", "locator": "ComparativeExample2-1", "url": source}
        variant = {**row, "locator": "Comparative Example 2-1"}
        self.write_literature_facts([row])
        text = ("# Report\n\n| Step | Source | 기질 관계 | 조건 | 결과·측정 범위 |\n"
                "| --- | --- | --- | --- | --- |\n"
                f"| G2 | [원문]({source}) {row['locator']} | same | conditions | outcome |\n")
        self.markdown.write_text(text + text.splitlines()[-1].replace(row['locator'], variant['locator']) + "\n",
                                 encoding="utf-8")
        code, record = self.invoke()
        self.assertEqual(code, 1)
        self.assertIn("duplicate crosswalk row", record["error"])
        self.write_literature_facts([row, variant])
        code, record = self.invoke()
        self.assertEqual(code, 1)
        self.assertIn("Duplicate declared literature crosswalk row", record["error"])

    def test_literature_gate_requires_declaration_and_fingerprinted_valid_facts(self):
        rows = [{"step": "L3", "locator": "Example1", "url": "https://example.org/patent#page=6"}]
        path = self.write_literature_facts(rows, declared=False)
        path.write_bytes(b"untrusted incidental copy")
        self.assertEqual(self.invoke()[0], 0)

        self.write_literature_facts(rows)
        path.write_bytes(path.read_bytes() + b" ")
        code, record = self.invoke()
        self.assertEqual(code, 1)
        self.assertIn("fingerprint mismatch", record["error"])
        path.unlink()
        code, record = self.invoke()
        self.assertEqual(code, 1)
        self.assertIn("Declared literature crosswalk file is missing", record["error"])

        self.write_literature_facts([{"step": "L3"}])
        code, record = self.invoke()
        self.assertEqual(code, 1)
        self.assertIn("Invalid literature crosswalk row", record["error"])

    def test_literature_conditions_are_literal_only_under_the_new_contract(self):
        source = "https://example.org/patent#page=5"
        conditions = "DMF; K2CO3 2 equivalents, 85 C, 6 h, N2"
        facts = {"step": "G2", "locator": "Example 5", "url": source, "conditions_cell": conditions}
        row = {**facts, "conditions_cell_contract": "literal-conditions-v1"}
        self.write_literature_facts([row])
        text = ("# Report\n\n| Step | Source | 기질 관계 | 조건 | 결과·측정 범위 |\n"
                "| --- | --- | --- | --- | --- |\n"
                f"| G2 | [원문]({source}) Example 5 | analogue | {conditions} | measured |\n")
        self.markdown.write_text(text.replace("85 C", "85   C"), encoding="utf-8")
        self.assertEqual(self.invoke()[0], 0)
        wrong = text.replace("85 C, 6 h", "80 C, 5 h")
        self.markdown.write_text(wrong, encoding="utf-8")
        code, record = self.invoke()
        self.assertEqual(code, 1)
        self.assertIn(f"Line 5: literature conditions cell must match {conditions!r} (G2)", record["error"])
        self.write_literature_facts([facts])
        self.assertEqual(self.invoke()[0], 0)

    def test_literature_display_contract_checks_the_declared_display_row(self):
        url = "https://example.org/knesl#page=296"
        raw_locator = "Knesl et al. Molecules2006 11(4),286–297,compound3,p296"
        locator = "Knesl et al. Molecules 2006 11(4), 286–297, compound 3, p 296"
        raw_conditions = "DMF; K2CO3,80°C,12h,Ar"
        conditions = "DMF; K2CO3, 80 °C, 12 h, Ar"
        row = {"step": "G2", "url": url, "locator": raw_locator, "source_cell": f"[원문]({url}) {raw_locator}",
               "conditions_cell_contract": "literal-conditions-v1", "conditions_cell": raw_conditions,
               "display_cell_contract": "literature-whitespace-display-v1", "locator_display": locator,
               "source_cell_display": f"[원문]({url}) {locator}", "conditions_cell_display": conditions}
        self.write_literature_facts([row])
        text = ("# Report\n\n| Step | Source | 기질 관계 | 조건 | 결과·측정 범위 |\n"
                "| --- | --- | --- | --- | --- |\n"
                f"| G2 | [Primary]({url}) {locator} | analogue | {conditions} | measured |\n")
        self.markdown.write_text(text, encoding="utf-8")
        self.assertEqual(self.invoke()[0], 0)
        for old, new, diagnostic in (
            (locator, raw_locator, "undeclared step, locator or URL"),
            (conditions, raw_conditions, "literature conditions cell must match"),
            ("80 °C", "80 C", "literature conditions cell must match"),
        ):
            with self.subTest(replacement=new):
                self.markdown.write_text(text.replace(old, new), encoding="utf-8")
                code, record = self.invoke()
                self.assertEqual(code, 1)
                self.assertIn(diagnostic, record["error"])

    def test_literature_display_contract_rejects_non_whitespace_changes(self):
        url = "https://example.org/knesl#page=296"
        raw_locator = "Knesl et al. Molecules2006 11(4),286–297,compound3,p296"
        locator = "Knesl et al. Molecules 2006 11(4), 286–297, compound 3, p 296"
        raw_conditions = "DMF; K2CO3,80°C,12h,Ar"
        conditions = "DMF; K2CO3, 80 °C, 12 h, Ar"
        row = {"step": "G2", "url": url, "locator": raw_locator, "source_cell": f"[원문]({url}) {raw_locator}",
               "conditions_cell_contract": "literal-conditions-v1", "conditions_cell": raw_conditions,
               "display_cell_contract": "literature-whitespace-display-v1", "locator_display": locator,
               "source_cell_display": f"[원문]({url}) {locator}", "conditions_cell_display": conditions}
        for old, new in (("p 296", "p. 296"), ("286–297", "286–298"), ("Knesl", "Knesel")):
            changed_locator = locator.replace(old, new)
            with self.subTest(locator=changed_locator):
                self.write_literature_facts([{**row, "locator_display": changed_locator,
                                              "source_cell_display": f"[원문]({url}) {changed_locator}"}])
                with self.assertRaisesRegex(ValueError, "Invalid literature display projection"):
                    literature_facts(self.folder)
        for old, new in (("°C", "C"), ("12 h", "12 hours"), ("Ar", "아르곤")):
            with self.subTest(conditions=new):
                self.write_literature_facts([{**row, "conditions_cell_display": conditions.replace(old, new)}])
                with self.assertRaisesRegex(ValueError, "Invalid literature display projection"):
                    literature_facts(self.folder)
        self.write_literature_facts([{**row, "source_cell_display": row["source_cell_display"].replace("#page=296", "#page=297")}])
        with self.assertRaisesRegex(ValueError, "Invalid literature display projection"):
            literature_facts(self.folder)

    def test_literal_literature_outcomes_bind_values_and_scope_to_the_source_row(self):
        url = "https://example.org/literature"
        conditions = "Declared conditions"
        measured = "Isolated yield 84%; ee >98%"
        composition = "Recovered-powder HPLC composition 30%; isolated yield unreported"
        rows = [
            {"step": "L1", "locator": f"Example {number}", "url": url,
             "conditions_cell_contract": "literal-conditions-v1", "conditions_cell": conditions,
             "outcome_cell_contract": "literal-outcomes-v1", "outcome_cell": outcome}
            for number, outcome in enumerate([measured, composition], 1)
        ]
        self.write_literature_facts(rows)
        header = ("# Report\n\n| Step | Source | 기질 관계 | 조건 | 결과·측정 범위 |\n"
                  "| --- | --- | --- | --- | --- |\n")
        text = header + "".join(f"| L1 | [Primary]({url}) {row['locator']} | same | {conditions} | {row['outcome_cell']} |\n"
                                for row in rows)
        self.markdown.write_text(text.replace("yield 84%", "yield   84%"), encoding="utf-8")
        self.assertEqual(self.invoke()[0], 0)
        for label, changed, expected_issues, prefix in (
            ("value", text.replace("84%", "85%"), 1, "literature outcome cell must match"),
            ("operator", text.replace(">98%", "98%"), 1, "literature outcome cell must match"),
            ("category", text.replace("Recovered-powder HPLC composition", "Isolated yield"), 1,
             "literature outcome cell must match"),
            ("swapped outcomes", text.replace(measured, "SWAP").replace(composition, measured).replace("SWAP", composition),
             2, "literature outcome cell must match"),
            ("missing outcome", text.replace(measured, ""), 1, "literature outcome cell must match"),
            ("conditions", text.replace(conditions, "Changed conditions", 1), 1, "literature conditions cell must match"),
            ("source", text.replace("Example 1", "Example 3"), 2, "undeclared step, locator or URL"),
        ):
            with self.subTest(label=label):
                self.markdown.write_text(changed, encoding="utf-8")
                code, record = self.invoke()
                self.assertEqual(code, 1)
                self.assertEqual(len(record["literature_crosswalk_issues"]), expected_issues)
                self.assertIn(prefix, record["error"])
                self.assertEqual(self.markdown.read_text(encoding="utf-8"), changed)

        self.write_literature_facts([{key: value for key, value in row.items() if key != "outcome_cell_contract"} for row in rows])
        self.markdown.write_text(text.replace(measured, "Legacy free-text outcome"), encoding="utf-8")
        self.assertEqual(self.invoke()[0], 0)

    def test_literal_literature_outcome_contract_rejects_invalid_declared_cells(self):
        row = {"step": "G2", "locator": "Example 1", "url": "https://example.org/literature"}
        for fields in (
            {"outcome_cell_contract": "unknown", "outcome_cell": "Measured"},
            {"outcome_cell_contract": "literal-outcomes-v1"},
            {"outcome_cell_contract": "literal-outcomes-v1", "outcome_cell": " "},
            {"outcome_cell_contract": "literal-outcomes-v1", "outcome_cell": "Line one\nLine two"},
            {"outcome_cell_contract": "literal-outcomes-v1", "outcome_cell": "First cell | Second cell"},
        ):
            with self.subTest(fields=fields):
                self.write_literature_facts([{**row, **fields}])
                with self.assertRaisesRegex(ValueError, "Invalid literature outcome cell contract"):
                    literature_facts(self.folder)

    def test_literature_ee_matches_claims_on_the_bound_source_row(self):
        source = "https://example.org/patent#page=25"
        facts = {"step": "L1", "locator": "Example 25", "url": source, "ee": ">98%"}
        other = {**facts, "step": "L2", "locator": "Example 16", "ee": "<97.5%"}
        self.write_literature_facts([facts, other])
        header = ("# Report\n\n| Step | Source | \uae30\uc9c8 \uad00\uacc4 | \uc870\uac74 | \uacb0\uacfc\u00b7\uce21\uc815 \ubc94\uc704 |\n"
                  "| --- | --- | --- | --- | --- |\n")
        row = f"| L1 | [Primary]({source}) Example 25 | analogue | conditions | yield 84%; purity >99%; {{}} |\n"
        other_row = f"| L2 | [Primary]({source}) Example 16 | analogue | conditions | <97.5% (ee) |\n"
        for claim, allowed in (
            ("ee >98%", True), ("> 98.0 % ee", True), ("enantiomeric excess &gt;98%", True),
            ("ee (>98%)", True), ("ee\ub294 >98%", True),
            ("ee >99%", False), ("ee >=98%", False), ("ee \u226598%", False), ("98% ee", False),
            ("ee (>99%)", False), ("ee\ub294 >99%", False),
            ("97\u201398% ee", False), ("ee ~98%", False), ("ee >98%; 99% ee", False),
            ("ee <97.5%", False), ("no numeric claim", True),
        ):
            with self.subTest(claim=claim):
                raw = (header + row.format(claim) + other_row).encode("utf-8")
                self.markdown.write_bytes(raw)
                code, record = self.invoke()
                self.assertEqual(code, 0 if allowed else 1, record)
                if not allowed:
                    issue, = record["literature_crosswalk_issues"]
                    self.assertIn("Line 5", issue)
                    self.assertIn("Example 25", issue)
                    self.assertIn(">98%", issue)
                self.assertEqual(self.markdown.read_bytes(), raw)

        self.write_literature_facts([facts, other], declared=False)
        self.markdown.write_text(header + row.format("ee >99%") + other_row, encoding="utf-8")
        self.assertEqual(self.invoke()[0], 0)

    def test_literature_unreported_product_ee_rejects_only_numeric_ee_claims(self):
        source = "https://example.org/patent"
        self.write_literature_facts([{"step": "L3", "locator": "Example 1", "url": source,
                                      "product_ee": "not provided"}])
        text = ("# Report\n\n| Step | Source | \uae30\uc9c8 \uad00\uacc4 | \uc870\uac74 | \uacb0\uacfc\u00b7\uce21\uc815 \ubc94\uc704 |\n"
                "| --- | --- | --- | --- | --- |\n"
                f"| L3 | [Primary]({source}) Example 1 | analogue | conditions | yield 88%; purity 99%{{}} |\n")
        for suffix, allowed in (
            ("", True), ("; product ee not provided", True), ("; product ee 99%", False),
            ("; product ee (>99%)", False), ("; product ee\ub294 >99%", False),
        ):
            with self.subTest(suffix=suffix):
                raw = text.format(suffix).encode("utf-8")
                self.markdown.write_bytes(raw)
                code, record = self.invoke()
                self.assertEqual(code, 0 if allowed else 1, record)
                if code:
                    self.assertIn("not provided", record["literature_crosswalk_issues"][0])
                self.assertEqual(self.markdown.read_bytes(), raw)

    def test_harness_tables_require_declared_rows_and_exact_denominators(self):
        facts = {"harness_comparison": {"table_contract": "harness-comparison-three-column-v1",
                 "table_rows": [["PDF pages", 14, 15]],
                 "coverage": {"literature": {"openCode": 10, "pi": 10, "total": 10},
                              "topology": {"openCode": 1, "pi": 2, "total": 2}},
                 "coverage_rows": [{"metric": "literature", "table_cells": ["Literature", "10 / 10", "10 / 10"]},
                                   {"metric": "topology", "table_cells": ["Topology", "1 / 2", "2 / 2"]}]}}
        path = self.write_research_facts(HARNESS_SECTION, facts)
        text = ("# Report\n\n| 항목 | OpenCode | Pi |\n| --- | --- | --- |\n| PDF pages | 14 | 15 |\n\n"
                "| 커버리지 항목 | OpenCode | Pi |\n| --- | --- | --- |\n"
                "| Topology | 1/2 | 2 / 2 |\n| Literature | 10 / 10 | 10 / 10")
        self.markdown.write_text(text, encoding="utf-8")
        self.assertEqual(self.invoke()[0], 0)
        wrong = text.removesuffix("10 / 10") + "10 / 1"
        for changed, diagnostic in (
            (wrong, "expected OpenCode '10 / 10' and Pi '10 / 10'"),
            (text.replace("| Topology | 1/2 | 2 / 2 |\n", ""), "Missing harness coverage row: Topology"),
            (text.replace("| PDF pages | 14 | 15 |", "| PDF pages | 15 | 14 |"), "expected OpenCode '14' and Pi '15'"),
            (text.replace("| Topology | 1/2 | 2 / 2 |", "| Topology | 1/2 | 2 / 2 |\n| Topology | 1/2 | 2 / 2 |"),
             "duplicate harness coverage row"),
        ):
            with self.subTest(diagnostic=diagnostic):
                self.markdown.write_text(changed, encoding="utf-8")
                code, record = self.invoke()
                self.assertEqual(code, 1)
                self.assertTrue(any(diagnostic in issue for issue in record["harness_table_issues"]))
        path.write_bytes(path.read_bytes() + b" ")
        self.assertIn("fingerprint mismatch", self.invoke()[1]["error"])
        self.write_research_facts(HARNESS_SECTION, facts, declared=False)
        self.markdown.write_text(wrong, encoding="utf-8")
        self.assertEqual(self.invoke()[0], 0)
        comparison = facts["harness_comparison"]
        comparison["coverage_rows"][0]["table_cells"][2] = "10 / 1"
        self.write_research_facts(HARNESS_SECTION, facts)
        code, record = self.invoke()
        self.assertEqual(code, 1)
        self.assertIn("Invalid harness coverage projection", record["error"])
        del comparison["table_contract"]
        self.write_research_facts(HARNESS_SECTION, facts)
        self.assertEqual(self.invoke()[0], 0)

    def test_rejects_forbidden_markdown(self):
        for fragment, error in (
            ("An inline ``code`` span.", "unsupported inline Markdown"),
            ("A `span\nacross lines`.", "unsupported inline Markdown"),
            ("- A bullet item\n  - Nested item", "nested or indented lists"),
            ("1. A numbered item\n    1. Nested item", "nested or indented lists"),
            ("```text\nA fenced block\n```", "Fenced code is unsupported"),
        ):
            with self.subTest(fragment=fragment):
                self.markdown.write_text(f"# Report\n\n{fragment}\n", encoding="utf-8")
                code, record = self.invoke()
                self.assertEqual(code, 1)
                self.assertEqual(record["status"], "fail")
                self.assertIsNone(record["image_count"])
                self.assertIn(error, record["error"])

    def test_rejects_impossible_ee_without_clamping_or_changing_report(self):
        for value in ("ee >998%", "ee = -101%", "EE ≥100.1%", "105% ee", "105% (ee)",
                      "**ee**: 105%", "ee = −101%", "**−105%** **ee**",
                      "| Sample | **ee (%)** |\n| --- | --- |\n| A | −105 |",
                      "| Metric | Value |\n| --- | --- |\n| **ee** | 105% |",
                      "| Sample | Metric | Value |\n| --- | --- | --- |\n| A | ee | 105% |"):
            text = "# Report\n\n" + value + "\n"
            self.markdown.write_text(text, encoding="utf-8")
            code, record = self.invoke()
            self.assertEqual(code, 1)
            self.assertIn("recheck source", record["error"])
            self.assertEqual(self.markdown.read_text(encoding="utf-8"), text)
        self.markdown.write_text(
            "# Report\n\nee >98%, ee -100%, mass recovery 110%, 100% (ee).\n\n"
            "| Sample | ee (%) | Recovery (%) |\n| --- | --- | --- |\n| A | −100 | 110 |\n",
            encoding="utf-8",
        )
        self.assertEqual(self.invoke()[0], 0)

    def test_checks_both_ends_of_labeled_ee_ranges(self):
        for value in ("ee 95–105%", "ee 105–95%", "ee 95%-105%", "−105 to −95% (ee)",
                      "| Sample | ee (%) |\n| --- | --- |\n| A | −105–95 |",
                      "| Metric | Value |\n| --- | --- |\n| ee | 95–105% |"):
            with self.subTest(value=value):
                text = "# Report\n\n" + value + "\n"
                self.markdown.write_text(text, encoding="utf-8")
                code, record = self.invoke()
                self.assertEqual(code, 1)
                self.assertEqual(record["invalid_ee_lines"], [len(text.splitlines())])
        self.markdown.write_text(
            "# Report\n\nee −100–100%, 95–100% (ee), and mass recovery 95–105%.\n\n"
            "| Sample | ee (%) | Recovery (%) |\n| --- | --- | --- |\n| A | 95–100 | 95–105 |\n",
            encoding="utf-8",
        )
        self.assertEqual(self.invoke()[0], 0)

    def test_accepts_flat_lists_and_adjacent_literal_spans(self):
        self.markdown.write_text(
            MARKDOWN + "\n- `[Cu]I` [Source](https://example.org/source)\n"
            "7. `N[C@H](C)/C=C\\C`\n",
            encoding="utf-8",
        )
        code, record = self.invoke("--minimum-images", "1")
        self.assertEqual(code, 0)
        self.assertEqual(record, {"status": "pass", "minimum_images": 1, "image_count": 1})

    def test_rejects_missing_image_without_a_minimum(self):
        self.image.unlink()
        code, record = self.invoke()
        self.assertEqual(code, 1)
        self.assertIn("image does not exist", record["error"])
        self.assertIsNone(record["image_count"])

    def test_rejects_code_wrapped_source_links_in_prose_and_tables(self):
        self.markdown.write_text(
            "# Report\n\nSee `[Source](https://example.org/paper)` for evidence.\n\n"
            "| Value | Source |\n| --- | --- |\n| 1 | `[Record](evidence.json)` |\n",
            encoding="utf-8",
        )
        code, record = self.invoke()
        self.assertEqual(code, 1)
        self.assertEqual(record["coded_link_lines"], [3, 7])
        self.assertIn("clickable", record["error"])

    def test_rejects_bare_coded_urls_but_preserves_chemical_literals(self):
        self.markdown.write_text("# Report\n\n`https://example.org/paper` and `[Cu]I`\n", encoding="utf-8")
        code, record = self.invoke()
        self.assertEqual(code, 1)
        self.assertEqual(record["coded_link_lines"], [3])

    def test_rejects_plain_urls_and_uppercase_coded_urls_outside_links(self):
        self.markdown.write_text(
            "# Report\n\nSee https://example.org/paper.\n\n"
            "| Value | Source |\n| --- | --- |\n| 1 | `HTTPS://example.org/method` |\n"
            "| 2 | https://example.org/data |\n\n"
            "[Wrapped\nhttps://example.org/link label](HTTPS://example.org/link)\n\n"
            "`[Cu]I` and `get(https://example.org/api)`.\n"
            "`\\[Source](https://example.org/escaped)`\n",
            encoding="utf-8",
        )
        code, record = self.invoke()
        self.assertEqual(code, 1)
        self.assertEqual(record["coded_link_lines"], [3, 7, 8])

    def test_accepts_literal_code_and_printed_url_as_a_clickable_label(self):
        self.markdown.write_text(
            "# Report\n\n[https://example.org/paper](HTTPS://example.org/paper)\n\n"
            "[Wrapped\nlink](https://example.org/paper) and `get(https://example.org/api)`.\n"
            "Literal syntax examples `https://` and `[Placeholder](https:///source.json)`.\n",
            encoding="utf-8",
        )
        self.assertEqual(self.invoke()[0], 0)

    def test_readable_table_limit_with_explicit_override_and_no_mutation(self):
        text = "# Report\n\n| A | B | C | D | E | F | G |\n| --- | --- | --- | --- | --- | --- | --- |\n| 1 | 2 | 3 | 4 | 5 | 6 | 7 |\n"
        self.markdown.write_text(text, encoding="utf-8")
        code, record = self.invoke()
        self.assertEqual(code, 1)
        self.assertEqual(record["wide_table_lines"], [3])
        self.assertIn("Do not drop required values", record["error"])
        self.assertEqual(self.markdown.read_text(encoding="utf-8"), text)
        self.assertEqual(self.invoke("--max-table-columns", "7")[0], 0)
        self.assertEqual(self.invoke("--max-table-columns", "0")[0], 1)

    def test_rejects_unseparated_table_rows_that_would_render_as_prose(self):
        text = "# Report\n\nStep | Value | Source\nG1 | 1.2 | record\nG2 | 2.3 | record\n"
        self.markdown.write_text(text, encoding="utf-8")
        code, result = self.invoke()
        self.assertEqual(code, 1)
        self.assertEqual(result["unseparated_table_lines"], [3])
        self.assertEqual(self.markdown.read_text(encoding="utf-8"), text)
        self.markdown.write_text(text.replace("Source\n", "Source\n--- | --- | ---\n"), encoding="utf-8")
        self.assertEqual(self.invoke()[0], 0)
        self.markdown.write_text("# Report\n\n`A | B | C`\n`D | E | F`\n", encoding="utf-8")
        self.assertEqual(self.invoke()[0], 0)

    def test_rejects_two_column_table_without_separator_but_accepts_prose(self):
        self.markdown.write_text("# Report\n\nProperty | Value\nMelting point | 150 C\n", encoding="utf-8")
        code, record = self.invoke()
        self.assertEqual(code, 1)
        self.assertEqual(record["unseparated_table_lines"], [3])
        self.markdown.write_text(
            "# Report\n\nThe symbol `A | B` is literal.\nUse `C | D` in this example.\n\n"
            "The first option uses A | B in this example.\n"
            "The second option uses C | D in the alternative.\n\n"
            "Property | Value\n--- | ---\nA | First row.\nB | Second row\nC | Third row\n",
            encoding="utf-8",
        )
        self.assertEqual(self.invoke()[0], 0)

    def test_accepts_chemical_literals_and_clickable_citations(self):
        self.markdown.write_text(
            "# Report\n\n`[Cu]I` and `N[C@H](C)O`: "
            "[Source](https://example.org/paper).\n", encoding="utf-8",
        )
        self.assertEqual(self.invoke()[0], 0)

    def test_reports_unsupported_backticks_without_flagging_flat_lists_or_valid_spans(self):
        self.markdown.write_text(
            "# Report\n\nUnsupported ``code`` next to `valid`.\n\n"
            "- Bullet\n1. Numbered `code`\n\n# Heading with ``code``\n",
            encoding="utf-8",
        )
        code, record = self.invoke()
        self.assertEqual(code, 1)
        self.assertIn("line 3: unsupported inline Markdown", record["error"])
        self.assertEqual(record["syntax_lines"], {"backticks": [3, 8], "lists": []})

    def test_aggregated_lines_respect_escapes_and_inline_context(self):
        accepted = "\n".join((
            "# Report", "",
            r"Escaped \`",
            r"\- Escaped list marker", "",
            "[Wrapped",
            "link](https://example.org/literal`destination)", "",
            "![Image alt with a `](<figure 1.png>)", "",
            "- Header | Result", "--- | ---", r"- Literal list marker | Escaped \`",
        )) + "\n"
        self.markdown.write_text(accepted, encoding="utf-8")
        self.assertEqual(self.invoke()[0], 0)
        self.markdown.write_text(
            accepted + "`Invalid cell | Result\n\n[Label ``code``](https://example.org/)\n",
            encoding="utf-8",
        )
        code, record = self.invoke()
        self.assertEqual(code, 1)
        self.assertEqual(record["syntax_lines"], {"backticks": [14, 16], "lists": []})

    def test_rejects_too_few_images(self):
        code, record = self.invoke("--minimum-images", "2")
        self.assertEqual(code, 1)
        self.assertEqual(record["status"], "fail")
        self.assertEqual(record["image_count"], 1)
        self.assertEqual(record["minimum_images"], 2)
        self.assertIn("Expected at least 2", record["error"])

    def test_duplicate_image_does_not_replace_required_stage(self):
        second = self.folder / "second.png"
        second.write_bytes(PNG)
        self.markdown.write_text(
            "# Report\n\n![First](<figure 1.png>)\n\n![Again](<figure 1.png>)\n",
            encoding="utf-8",
        )
        code, record = self.invoke("--minimum-images", "2", "--required-image", "second.png")
        self.assertEqual(code, 1)
        self.assertEqual(record["image_count"], 2)
        self.assertEqual(record["missing_required_images"], ["second.png"])
        self.markdown.write_text(
            "# Report\n\n![First](<figure 1.png>)\n\n![Second](second.png)\n",
            encoding="utf-8",
        )
        code, record = self.invoke("--required-image", "figure 1.png", "--required-image", "second.png")
        self.assertEqual(code, 0)
        self.assertEqual(record["image_count"], 2)

    def test_rejects_duplicate_required_image_when_all_required_paths_are_present(self):
        (self.folder / "second.png").write_bytes(PNG)
        for alias in ("figure 1.png", "./figure 1.png"):
            with self.subTest(alias=alias):
                self.markdown.write_text(
                    f"# Report\n\n![First](<figure 1.png>)\n\n![Second](second.png)\n\n![Again](<{alias}>)\n",
                    encoding="utf-8",
                )
                code, record = self.invoke("--required-image", "figure 1.png", "--required-image", "second.png")
                self.assertEqual(code, 1)
                self.assertEqual(record["image_count"], 3)
                self.assertNotIn("missing_required_images", record)
                self.assertEqual(record["duplicate_required_images"], ["figure 1.png"])
                self.assertIn("Embed each required image exactly once", record["error"])

        code, record = self.invoke("--required-image", str(self.image), "--required-image", "second.png")
        self.assertEqual(code, 1)
        self.assertNotIn("duplicate_required_images", record)
        self.assertNotIn(str(self.image), record["error"])
        self.assertEqual(self.invoke("--required-image", "second.png")[0], 0)

    def test_reports_all_orphan_rows_after_blank_lines(self):
        self.markdown.write_text(
            "# Report\n\n| A | B |\n| --- | --- |\n| 1 | 2 |\n\n| 3 | 4 |\n\n| 5 | 6 |\n",
            encoding="utf-8",
        )
        code, record = self.invoke()
        self.assertEqual(code, 1)
        self.assertEqual(record["syntax_lines"]["orphan_table_rows"], [7, 9])
        self.assertIn("Remove blank lines inside a table", record["table_hint"])

    def test_rejects_negative_minimum(self):
        code, record = self.invoke("--minimum-images", "-1")
        self.assertEqual(code, 1)
        self.assertIn("must be nonnegative", record["error"])

    def test_reports_all_unsupported_blocks_in_one_check(self):
        self.markdown.write_text(
            "# Report\n\n---\n\nA paragraph.\n\n***\n\n[^a]: Source\n",
            encoding="utf-8",
        )
        code, record = self.invoke()
        self.assertEqual(code, 1)
        self.assertEqual(record["syntax_lines"]["unsupported_blocks"], [3, 7, 9])
        self.assertIn("inline source links", record["block_hint"])

    def test_block_aggregation_preserves_valid_table_separator(self):
        self.markdown.write_text(MARKDOWN + "\n---\n", encoding="utf-8")
        code, record = self.invoke()
        self.assertEqual(code, 1)
        self.assertEqual(record["syntax_lines"]["unsupported_blocks"], [11])

    def test_rejects_all_unresolved_footnote_calls_even_without_definitions(self):
        self.markdown.write_text("# Report\n\nClaim [^first].\n\nOther [^second].\n", encoding="utf-8")
        code, record = self.invoke()
        self.assertEqual(code, 1)
        self.assertEqual(record["syntax_lines"]["reference_markers"], [3, 5])
        self.assertIn("Removing definitions alone", record["reference_hint"])

    def test_preserves_footnote_like_literals_and_link_destinations(self):
        self.markdown.write_text(
            "# Report\n\n`[^literal]` and \\[\u005eliteral] and [source](https://example.org/[^anchor]).\n",
            encoding="utf-8",
        )
        self.assertEqual(self.invoke()[0], 0)

    def test_rejects_header_only_table(self):
        self.markdown.write_text("# Report\n\n| A | B |\n| --- | --- |\n\n", encoding="utf-8")
        code, record = self.invoke()
        self.assertEqual(code, 1)
        self.assertIn("empty table has no data rows", record["error"])


if __name__ == "__main__":
    unittest.main()
