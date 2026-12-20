"""Check report Markdown and its images without exporting a document."""

import argparse
from bisect import bisect_right
from collections import Counter
from decimal import Decimal, InvalidOperation
import hashlib
from html import unescape
import json
from pathlib import Path
import re
import sys
from unicodedata import category, normalize
from urllib.parse import urlsplit

if __name__ == "__main__":
    sys.dont_write_bytecode = True

if __package__:
    from .export_report import LIST_ITEM as RENDERED_LIST_ITEM
    from .export_report import IMAGE, INLINE, LINK, UNSUPPORTED_BLOCK, destination, local_path, markdown_document, separator, table_cells
    from .prepare_solar_job import safe_relative
else:
    from export_report import LIST_ITEM as RENDERED_LIST_ITEM
    from export_report import IMAGE, INLINE, LINK, UNSUPPORTED_BLOCK, destination, local_path, markdown_document, separator, table_cells
    from prepare_solar_job import safe_relative


LIST_ITEM = re.compile(r"^(?:[-+*] +|\d+[.)] +)")
HEADING = re.compile(r"^#{1,6} +")
BACKTICK = "`"
CODED_LINK = re.compile(LINK)
LOCAL_SOURCE = re.compile(r".+\.(?:md|json|csv|txt|pdf|html?)(?:[#?].*)?$", re.I)
HTTP_URL = re.compile(r"(?<![\w/])https?://[^\s<>`|]+", re.I)
NUMBER = re.compile(r"[-+]?(?:\d+\.\d+|\.\d+|\d+)(?:[eE][-+]?\d+)?")
COMPARISON = r"\s*(?:(?:[<>≤≥=:]|&[lg]t;)\s*)*"
EE_NUMBER = r"([-+]?(?:\d+(?:\.\d+)?|\.\d+))"
EE_RANGE_TAIL = rf"\s*%?\s*(?:[-–—~〜]|\bto\b)\s*{EE_NUMBER}"
PERCENT = rf"{EE_NUMBER}(?:{EE_RANGE_TAIL}\s*%?|\s*%)"
EE_PERCENT = re.compile(
    rf"\bee\b{COMPARISON}{PERCENT}|(?<![\w.]){PERCENT}\s*(?:\(ee\)|ee\b)", re.I
)
EE_LABEL = re.compile(r"(?:ee|enantiomeric excess)(?:\s*\(?%\)?)?", re.I)
EE_VALUE = re.compile(rf"{COMPARISON}{EE_NUMBER}(?:{EE_RANGE_TAIL})?\s*%?", re.I)
EE_BOUND = re.compile(rf"(<=|>=|[<>=≤≥])?\s*{EE_NUMBER}\s*%")
EE_METRIC = r"\b(?:ee|enantiomeric excess)"
EE_CLAIM_VALUE = rf"(?:[<>=≤≥~≈]\s*)*{PERCENT}"
EE_CLAIM = re.compile(
    rf"{EE_METRIC}(?:는|은)?\b\s*:?\s*"
    rf"(?:\(\s*(?P<parenthesized>{EE_CLAIM_VALUE})\s*\)|(?P<after>{EE_CLAIM_VALUE}))"
    rf"|(?<![\w.+<>=≤≥~≈-])(?P<before>{EE_CLAIM_VALUE})\s*"
    rf"(?:\({EE_METRIC}\)|{EE_METRIC}\b(?!\s*[:<>=≤≥~≈]))", re.I,
)
EE_UNREPORTED = {"not provided", "not reported"}
MODEL_NAME = re.compile(r"(?<![a-z0-9_])(?:parrot|askcos)(?![a-z0-9_])", re.I)
RANK = re.compile(r"\brank\s*[:#-]?\s*(\d+)|(\d+)\s*(?:순위|위)|순위\s*[:#]?\s*(\d+)", re.I)
STEP_HEADER = re.compile(r"단계|step(?: id)?", re.I)
SCORE_HEADER = re.compile(r"점수|\b(?:beam[ _-]+)?score\b", re.I)
CONDITION_HEADER = {
    "parrot": (r"용매|\bsolvents?\b", r"촉매|시약|\b(?:catalysts?|reagents?)\b"),
    "askcos": (r"성분|\bcomponents?\b", r"온도|\btemp(?:erature)?\b"),
}
CONDITION_SECTION_TITLE = re.compile(r"(?:\d+\. +)?(?:조건|합성 조건|반응 조건|conditions|reaction conditions|synthesis conditions)", re.I)
CONDITION_SECTION_LIST_ERROR = (
    "Remove standalone lists from the condition section on the listed lines. "
    "Keep both candidate tables and the capability table. Use concise prose where interpretation is needed."
)
CONDITION_LAYOUT_CONTRACT = "condition-tables-only-v1"
CONDITION_SECTION_LAYOUT_ERROR = (
    "Keep the two rank-one tables followed by one capability table in the condition section. "
    "Cite raw artifacts in Methods. Follow the declared layout for interpretation "
    "and avoid repeating candidate or capability information."
)
CAPABILITY_HEADERS = ("모델", "제공 항목", "미제공·미확정 항목", "해석 한계")
MAX_CONDITION_SECTION_LINES = 32
SOURCE_HEADER = re.compile(r"출처|근거|\b(?:source|citation|provenance|locator|reference)s?\b", re.I)
CSV_LINE = re.compile(
    r"\bline\s*#?\s*(\d+)(?!\w|\.\d)|행\s*[:#]?\s*(\d+)(?!\w|\.\d)|(?<![\w.])(\d+)\s*행", re.I
)
ASKCOS_CITATION = re.compile(r"(?<![^\s`*(),;\[\]])[^#\s`*(),;\[\]]*#/[^\s`*(),;\[\]]+")
SLOT_LABEL = re.compile(r"(?<![\w])(?:solvent[12]|catalyst1|reagent[12])\s*[:=]\s*", re.I)
EMPTY_COMPONENT = {"", "-", "–", "—", "없음", "미예측", "미제공", "none", "null", "n/a"}
TEMP_UNIT = r"(?:°\s*)?[CK]"
TEMP_VALUE = rf"({NUMBER.pattern})\s*({TEMP_UNIT})?"
TEMPERATURE_PAIR = re.compile(
    rf"{TEMP_VALUE}(?:(?:\s*[/,;·]\s*|\s+){TEMP_VALUE}|\s*\(\s*{TEMP_VALUE}\s*\))", re.I
)
TEMP_HEADER = re.compile(r"(?<![A-Z])(?:°\s*)?C\s*[/,]\s*(?:°\s*)?K\b", re.I)
LITERATURE_SECTION = "report-facts/research-sections/literature_crosswalk.json"
CANDIDATE_PRECEDENT_SECTION = "report-facts/research-sections/chemical_interpretation.json"
CANDIDATE_PRECEDENT_CONTRACT = "candidate-precedent-five-column-v1"
LITERATURE_CHAPTER_CONTRACT = "literature-tables-only-v1"
LITERATURE_CHAPTER_TITLE = re.compile(r"(?:\d+\. +)?(?:literature|문헌)", re.I)
LITERATURE_CHAPTER_LAYOUT_ERROR = (
    "Keep the Literature chapter to headings, the declared crosswalk, and the declared candidate comparison matrix."
)
CANDIDATE_PRECEDENT_LAYOUT_CONTRACT = "candidate-precedent-table-only-v1"
CANDIDATE_PRECEDENT_LAYOUT_ERROR = "Keep the declared candidate comparison matrix as the only content in its own subsection."
CANDIDATE_PRECEDENT_HEADERS = ("단계·후보", "문헌·위치", "성분 대조", "온도 대조", "비교 한계")
CANDIDATE_PRECEDENT_ERROR = "Use the declared five-column candidate–precedent table and copy its cells exactly."
MAX_CANDIDATE_PRECEDENT_ISSUES = 20
LITERATURE_DISPLAY_CONTRACT = "literature-whitespace-display-v1"
LITERATURE_OUTCOME_CONTRACT = "literal-outcomes-v1"
ASSESSMENT_SECTION = "report-facts/research-sections/supplementary_assessment.json"
ASSESSMENT_CLOSING_CONTRACT = "assessment-table-single-sentence-v1"
ASSESSMENT_HEADERS = ("보조 항목", "추가한 이유", "근거와 판단의 한계", "합성 전 확인사항")
ASSESSMENT_CRITERIA = {"selectivity", "route_efficiency", "purification_burden", "model_applicability"}
ASSESSMENT_CLOSING_ERROR = "Finish the report with the declared four-row assessment table and one closing sentence."
REFERENCES_HEADING = "참고문헌"
MAX_ASSESSMENT_CLOSING_ISSUES = 20
METHOD_SECTION = "report-facts/research-sections/required_method_sources.json"
MEASURED_PROPERTY_CONTRACT = "measured-target-property-rows-v1"
MEASURED_PROPERTY_HEADERS = ("물질", "측정 항목", "실측값·단위", "형태·측정 조건", "출처")
MEASURED_PROPERTY_ERROR = (
    "Use each declared measured target property row once in the measured property table. "
    "Copy the first two cells (target and measurement) exactly from the declared display, without translating them. "
    "Use expected_identity when listed. Preserve each row's value, form, method, conditions and source."
)
MAX_MEASURED_PROPERTY_ISSUES = 20
CURRENT_YIELD_SECTION = "report-facts/research-sections/yield_input_distinction.json"
STRUCTURE_CLASS_SECTION = "report-facts/research-sections/structure_class_facts.json"
CHEMICAL_INTERPRETATION_SECTION = "report-facts/research-sections/chemical_interpretation.json"
COURSE_SOURCES_V2 = "course-sources-table-v2"
COURSE_ROLE_HEADER = "문헌 실험의 역할"
COURSE_SOURCE_FIELDS = ("evidence_level", "primary_urls", "experimental_roles")
ENRICHED_DISPLAY_ERROR = "Use the declared enriched evidence display facts in the assigned tables and selectivity cell."
ENRICHED_DISPLAYS = {
    "course_sources": (
        "course-sources-table-v1", "단계별 설명의 근거", ("단계", "근거 수준", "원문"),
        ("G1", "G2", "L1", "L2", "L3"),
    ),
    "current_yield_scope": (
        "current-yield-scope-table-v1", "현재 수율 입력과 출력 범위", ("항목", "기록"),
        ("submitted_form", "order_and_metadata", "percent_scope"),
    ),
    "uspto_control": (
        "uspto-control-table-v1", "USPTO 공개 체크포인트 대조", ("항목", "기록"),
        ("model", "dataset_row", "evaluation_unit", "values", "scope"),
    ),
    "drfp_control": (
        "drfp-control-table-v1", "DRFP 공개 그룹 홀드아웃 대조", ("항목", "기록"),
        ("model", "dataset", "split", "fit", "counts", "metrics", "overlap", "scope"),
    ),
}
ENRICHED_PROSE_PERIOD_POLICIES = {
    "current_yield_scope": ("current-yield-scope-table-v2", ("submitted_form", "order_and_metadata", "percent_scope")),
    "uspto_control": ("uspto-control-table-v2", ("evaluation_unit", "values", "scope")),
    "drfp_control": ("drfp-control-table-v2", ("fit", "counts", "metrics", "overlap", "scope")),
}
CURRENT_YIELD_CONTRACT = "current-yield-rows-v1"
CURRENT_YIELD_HEADERS = ("단계", "탐색값 %", "원시 실행 상태", "근거 상태", "단계 적용성", "검증 수율")
CURRENT_YIELD_ERROR = "Copy each declared current yield row exactly once. Keep execution, evidence, applicability and validated yield in their own cells."
MAX_CURRENT_YIELD_ISSUES = 20
ORDER_PROBE_CONTRACT = "yield-order-probe-rows-v1"
ORDER_PROBE_HEADERS = ("단계", "원순서 수율 %", "역순서 수율 %", "현재값과 일치")
ORDER_PROBE_ERROR = (
    "Copy each declared yield order-probe row exactly once from yield_input_distinction.order_probe_display. "
    "Keep original and reversed percentages in their own columns."
)
MAX_ORDER_PROBE_ISSUES = 20

PHYSICAL_CONTROL_SECTION = "report-facts/research-sections/physical_control.json"
PHYSICAL_CONTROL_CONTRACT = "physical-control-rows-v1"
PHYSICAL_CONTROL_HEADERS = ("물질·항목", "추정값·단위", "실측값·단위", "원 출처")
PHYSICAL_CONTROL_ERROR = "Use each declared physical control row once in the four-column property comparison table. Preserve its values, units and source destination."
MAX_PHYSICAL_CONTROL_ISSUES = 20
TARGET_PHYSICAL_SECTION = "report-facts/research-sections/target_physical_properties.json"
TARGET_EPI_CONTRACT = "target-epi-property-rows-v1"
TARGET_EPI_RELATIONSHIP_CONTRACT = "target-epi-property-rows-v2"
TARGET_EPI_CAUSE_CONTRACT = "target-epi-property-rows-v3"
TARGET_EPI_PREDICTION_FORM_CONTRACT = "target-epi-property-rows-v4"
TARGET_EPI_CAUSE_CONTRACTS = (TARGET_EPI_CAUSE_CONTRACT, TARGET_EPI_PREDICTION_FORM_CONTRACT)
TARGET_EPI_RELATIONSHIP_CONTRACTS = (TARGET_EPI_RELATIONSHIP_CONTRACT, *TARGET_EPI_CAUSE_CONTRACTS)
TARGET_EPI_HEADERS = ("물질", "MP °C", "정상 BP °C", "25°C 증기압 mmHg")
TARGET_EPI_ERROR = "Use each declared target EPI estimate row once and state the declared verification limits."
MAX_TARGET_EPI_ISSUES = 20
LITERATURE_HEADERS = ({"단계", "step"}, {"원문·위치", "source"}, {"기질 관계"}, {"조건"}, {"결과·측정 범위"})
HARNESS_SECTION = "report-facts/research-sections/harness_comparison.json"
HARNESS_HEADERS = {("항목", "opencode", "pi"): "summary", ("커버리지 항목", "opencode", "pi"): "coverage"}
WRITER_INSTRUCTION = re.compile(
    r"(?<![A-Za-z0-9_])table_cells(?![A-Za-z0-9_])"
    r"|(?:선택성|경로\s+효율성|정제\s+부담|모델\s+적용\s+범위)\s+행에(?:는)?\s+[^.!?]{0,120}"
    r"다시\s+모으지\s+않는다"
    r"|정량(?:적)?\s+(?:부담\s+)?비교(?:를\s+수행)?했다고\s+(?:쓰지|표현하지)\s+않는다"
    r"|(?P<claim_directive>(?:확인|입증)(?:했|하였)다고\s+(?:쓰지|표현하지)\s+않는다)"
    r"|보조\s+항목\s+표(?:는|의\s+각\s+행은)\s+대표\s+근거\s+하나와\s+그\s+한계만\s+(?:짧게\s+)?연결한다"
    r"|다섯\s+셀을\s+그대로\s+(?:옮긴다|복사한다)"
    r"|(?:근거\s+)?레코드를\s+한\s+행으로\s+(?:옮기고|옮긴다|복사한다)"
    r"|(?:첫(?:째)?|둘째|셋째|마지막)\s+열(?:은|에는|에|을)\s+(?:"
    r"(?:해당\s+레코드의\s+step|원문\s+링크와\s+(?:locator|위치))\s*(?:으)?로\s+쓴다"
    r"|JSON(?:에\s+있는|의)\s+[^.!?\n|]{0,80}?\s+바탕으로\s+작성(?:한다|하며))"
    r"|별도\s+전체\s+열을\s+만들지\s+않는다"
)
LITERATURE_STATEMENT_SUBJECT = re.compile(
    r"^\s*(?:(?:이|해당)\s+)?(?:원문|문헌|논문|특허|출처|저자(?:들)?)(?:은|는|이|가)\s+"
)
MAX_WRITER_INSTRUCTION_LINES = 32


def condition_facts(root):
    name = "report-facts/research-sections/required_model_results.json"
    path = root / name
    manifest_path = root / "job-manifest.json"
    if not manifest_path.exists() and not path.exists():
        return None
    manifest = json.loads(manifest_path.read_bytes())
    files = manifest.get("files", {})
    if name not in files and not path.exists():
        return None
    if not path.resolve().is_relative_to(root.resolve()):
        raise ValueError("Condition facts must stay within the job")
    if not path.is_file():
        raise ValueError(f"Declared condition facts file is missing: {name}")
    raw = path.read_bytes()
    if files.get(name) != {"bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest()}:
        raise ValueError("Condition facts fingerprint mismatch")
    facts = json.loads(raw)["required_model_results"]
    return facts if facts.get("table_contract") == "rank-one-five-column-v1" else None


def table_rows(lines, start):
    for index in range(start, len(lines)):
        cells = table_cells(lines[index])
        if not cells:
            break
        yield index + 1, cells


def declared_section(root, name, label):
    manifest_path = root / "job-manifest.json"
    if not manifest_path.exists():
        return None
    manifest = json.loads(manifest_path.read_bytes())
    sections = manifest.get("research_sections")
    if not isinstance(sections, list) or name not in sections:
        return None
    path = root / name
    if not path.resolve().is_relative_to(root.resolve()):
        raise ValueError(f"{label.capitalize()} must stay within the job")
    if not path.is_file():
        raise ValueError(f"Declared {label} file is missing: {name}")
    raw = path.read_bytes()
    inventory = manifest.get("files", {})
    if not isinstance(inventory, dict) or inventory.get(name) != {
        "bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest()
    }:
        raise ValueError(f"{label.capitalize()} fingerprint mismatch")
    payload = json.loads(raw)
    if not isinstance(payload, dict):
        raise ValueError(f"Expected a {label} section object")
    return payload


def condition_artifact_paths(root):
    payload = declared_section(root, METHOD_SECTION, "required method sources")
    if payload is None:
        return []
    methods = payload.get("required_method_sources")
    records = methods.get("condition_artifacts") if isinstance(methods, dict) else None
    if not isinstance(records, list) or not all(isinstance(record, dict) for record in records):
        raise ValueError("Invalid declared condition artifact list in required method sources")
    try:
        return list(dict.fromkeys(safe_relative(record.get("path")) for record in records))
    except ValueError as error:
        raise ValueError("Invalid declared condition artifact path: expected an exact job-relative path") from error


def missing_condition_artifact_paths(document, paths):
    if not paths:
        return []
    # Rendered text includes hyperlink labels and code runs, without destinations or image metadata.
    visible_nodes = "./w:t | ./w:tab | ./w:br | ./w:cr"
    prefix = re.compile(r"(?<![\w./\\:%#?&=+@~-])")
    suffix = r"(?![\w/\\:%#?&=+@~-]|\.[\w.])"
    korean_suffix = re.compile(rf"[\uac00-\ud7a3]+{suffix}")
    paths_set = set(paths)
    rendered_paragraphs, code_paths = [], set()
    for paragraph in document.element.body.xpath(".//w:p"):
        nodes = paragraph.xpath(".//w:t | .//w:tab | .//w:br | .//w:cr")
        parts = [node.text or " " for node in nodes]
        rendered = "".join(parts)
        rendered_paragraphs.append(rendered)
        offset = 0
        for node, part in zip(nodes, parts):
            end = offset + len(part)
            if part in paths_set and prefix.match(rendered, offset) and korean_suffix.match(rendered, end):
                # The exporter emits one Consolas run for each inline code span.
                run = node.getparent()
                if (run.xpath("./w:rPr/w:rFonts/@w:ascii") == ["Consolas"]
                        and len(run.xpath(visible_nodes)) == 1):
                    code_paths.add(part)
            offset = end
    text = "\n".join(rendered_paragraphs)
    # Ordinary mentions must still be separate from other paths, URLs and filenames.
    return [path for path in paths if path not in code_paths
            and re.search(rf"{prefix.pattern}{re.escape(path)}{suffix}", text) is None]


def model_repository_urls(root):
    payload = declared_section(root, METHOD_SECTION, "required method sources")
    methods = payload.get("required_method_sources") if payload is not None else None
    if not isinstance(methods, dict) or "models" not in methods:
        return []
    records = methods["models"]
    if not isinstance(records, list) or not all(
        isinstance(record, dict)
        and isinstance(record.get("model"), str) and record["model"].strip()
        and isinstance(record.get("url"), str) and HTTP_URL.fullmatch(record["url"]) and has_http_host(record["url"])
        for record in records
    ):
        raise ValueError("Invalid declared model repository list: expected model names and HTTP(S) URLs")
    return list(dict.fromkeys(record["url"] for record in records))


def missing_model_repository_links(document, urls):
    if not urls:
        return []
    # Separators, controls and combining marks alone do not make a visible label.
    blank_glyphs = "\u115f\u1160\u2800\u3164\uffa0"  # Hangul fillers and Braille blank.
    linked_urls = {
        document.part.rels[link.xpath("@r:id")[0]].target_ref
        for link in document.element.body.xpath(".//w:hyperlink[@r:id]")
        if any(category(character)[0] in "LNPS" and character not in blank_glyphs
               for text in link.xpath(".//w:t/text()") for character in text)
    }
    return [url for url in urls if url not in linked_urls]


def physical_control_display(control):
    """Project the declared BP and vapor-pressure pairs for the writer."""
    error = "Invalid declared physical control comparison display"
    try:
        substance = control["substance"]
        if not isinstance(substance, str) or not substance.strip() or substance.splitlines() != [substance]:
            raise ValueError(error)
        rows = []
        for key, label, unit in (("normal_bp_c", "정상 BP", "°C"), ("vp_mmhg_at25c", "25°C 증기압", "mmHg")):
            record = control[key]
            values = [record["epi_estimate"], record["literature_approx"]]
            if any(type(value) not in (int, float) for value in values):
                raise ValueError(error)
            estimate, approximate = (Decimal(str(value)) for value in values)
            url = record["url"]
            if (not estimate.is_finite() or not approximate.is_finite() or not isinstance(url, str)
                    or not HTTP_URL.fullmatch(url) or not has_http_host(url)):
                raise ValueError(error)
            row = [f"{substance}·{label}", f"{estimate:.2f} {unit}", f"약 {approximate:f} {unit}", f"[원문]({url})"]
            if table_cells("| " + " | ".join(row) + " |") != row or physical_control_url(row[-1]) != url:
                raise ValueError(error)
            rows.append(row)
    except (KeyError, TypeError, InvalidOperation, ValueError):
        raise ValueError(error) from None
    return {"table_contract": PHYSICAL_CONTROL_CONTRACT, "headers": list(PHYSICAL_CONTROL_HEADERS), "rows": rows}


def physical_control_url(cell):
    link = INLINE.fullmatch(cell)
    if link and link["link"]:
        label = link["label"].replace("**", "").replace("\x60", "")
        if any(category(character)[0] in "LNPS" and character not in "\u115f\u1160\u2800\u3164\uffa0"
               for character in label):
            return destination(link["destination"])
    return None


def physical_control_diagnostic(root, lines):
    payload = declared_section(root, PHYSICAL_CONTROL_SECTION, "physical control")
    control = payload.get("physical_control") if payload is not None else None
    if not isinstance(control, dict) or "comparison_display" not in control:
        return None
    display = physical_control_display(control)
    if control["comparison_display"] != display:
        raise ValueError("Invalid declared physical control comparison display")
    expected = {row[0]: (i, row[1:3], physical_control_url(row[3])) for i, row in enumerate(display["rows"], 1)}
    seen, issues = set(), []
    first_table = None
    for i in range(len(lines) - 1):
        if not separator(lines[i + 1]) or tuple(table_cells(lines[i])) != PHYSICAL_CONTROL_HEADERS:
            continue
        for line, cells in table_rows(lines, i + 2):
            label = cells[0]
            if label not in expected:
                continue
            row, values, url = expected[label]
            if label in seen:
                issues.append({"code": "duplicate_row", "line": line, "row": row})
                continue
            if first_table is None:
                first_table = i
            elif i != first_table:
                issues.append({"code": "split_table", "line": line, "row": row})
            seen.add(label)
            for column, (actual, wanted) in enumerate(zip([*cells[1:3], physical_control_url(cells[3])],
                                                           [*values, url], strict=True), 2):
                if actual != wanted:
                    issues.append({"code": "cell_mismatch", "line": line, "row": row, "column": column})
    issues.extend({"code": "missing_row", "row": row} for label, (row, _, _) in expected.items() if label not in seen)
    if issues:
        return "physical_control_row_issues", PHYSICAL_CONTROL_ERROR, issues[:MAX_PHYSICAL_CONTROL_ISSUES]
    return None


def mp_dsc_relationship_statement(target, melting, root, inventory):
    error = "Invalid declared MP/DSC relationship"
    try:
        relationship = melting["mp_dsc_source_relationship"]
        source = relationship["source"]
        relative = safe_relative(source["path"])
        locator = f"/target_physical_properties/{target}/literature/melting_point"
        pin = {"bytes": source["bytes"], "sha256": source["sha256"]}
        path = root / relative
        if (relative != source["path"] or source["locator"] != locator
                or not path.resolve().is_relative_to(root.resolve()) or inventory.get(relative) != pin
                or type(pin["bytes"]) is not int or pin["bytes"] < 0
                or not re.fullmatch(r"[a-f0-9]{64}", pin["sha256"])
                or relationship["physical_specimen_identity"] != "not_verified"
                or relationship["batch_identity"] != "not_verified"):
            raise ValueError(error)
        raw = path.read_bytes()
        if pin != {"bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest()}:
            raise ValueError(error)
        measured = json.loads(raw)["target_physical_properties"][target]["literature"]["melting_point"]
        text_fields = ("solid_form", "method", "primary_url", "primary_locator",
                       "additional_dsc_conditions", "additional_dsc_locator")
        if any(not isinstance(measured[key], str) or not measured[key].strip()
               or measured[key].splitlines() != [measured[key]] or measured[key] != melting[key]
               for key in text_fields):
            raise ValueError(error)
        form = measured["solid_form"]
        patent, separator, _ = measured["primary_locator"].partition(", ")
        mp_range, dsc_peak = measured["range_c"], measured["additional_dsc_peak_c"]
        if (form != relationship["shared_reported_solid_form"] or form in {"unspecified", "unverified"}
                or not separator or not patent.strip()
                or relationship["primary_locator"] != f"{patent}, {measured['additional_dsc_locator']}"
                or not isinstance(mp_range, list) or len(mp_range) != 2
                or mp_range != melting["range_c"] or dsc_peak != melting["additional_dsc_peak_c"]
                or any(type(value) not in (int, float) or not Decimal(str(value)).is_finite()
                       for value in (*mp_range, dsc_peak)) or mp_range[0] > mp_range[1]):
            raise ValueError(error)
    except (AttributeError, InvalidOperation, KeyError, OSError, TypeError, ValueError):
        raise ValueError(error) from None
    return (f"{target}의 녹는점과 DSC 피크에 보고된 결정형은 모두 {form}이다. "
            "두 측정의 시료 또는 배치가 동일했는지는 검토한 근거에서 확인되지 않았다.")


def target_epi_gap_cause_statement(properties, rows):
    """Project only the explicit two-comparison finding from the physical-properties section."""
    limits = properties.get("interpretation_limits")
    cause = limits.get("prediction_measurement_gap_cause") if isinstance(limits, dict) else None
    if cause != {
        "status": "unresolved",
        "scope": "both target melting-point estimate versus measurement comparisons",
        "crystal_form_causal_attribution": "not_established",
    } or len(rows) != 2:
        return None
    for target, *_ in rows:
        melting = properties[target]["literature"].get("melting_point")
        measured = melting.get("range_c") if isinstance(melting, dict) else None
        if (not isinstance(measured, list) or len(measured) != 2
                or any(type(value) not in (int, float) or not Decimal(str(value)).is_finite()
                       for value in measured) or measured[0] > measured[1]):
            return None
    return "두 표적 모두 추정 녹는점과 실측 녹는점 차이의 원인은 확인되지 않았다."


def target_epi_prediction_form_statement(properties, rows, root, inventory):
    """Read the explicit estimate-form limit from the bound MP/DSC source after v3 validation."""
    explicit_limit = "The SMILES-only estimate does not specify a crystal form."
    source_path = "targets/gefitinib/research/epi/target-physical-facts.json"
    try:
        if properties["interpretation_limits"]["solid_form"] != explicit_limit:
            return None
        for target, *_ in rows:
            measured = properties[target]["literature"]["melting_point"]
            if "mp_dsc_source_relationship" in measured:
                source = measured["mp_dsc_source_relationship"]["source"]
                break
        else:
            return None
        pin = {"bytes": source["bytes"], "sha256": source["sha256"]}
        path = root / source_path
        if (source["path"] != source_path or inventory.get(source_path) != pin
                or not path.resolve().is_relative_to(root.resolve())):
            return None
        raw = path.read_bytes()
        if pin != {"bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest()}:
            return None
        bound = json.loads(raw)["target_physical_properties"]
        if bound["interpretation_limits"]["solid_form"] != explicit_limit:
            return None
        keys = [properties[target]["inchikey"] for target, *_ in rows]
        if (len(set(keys)) != 2 or any(not re.fullmatch(r"[A-Z]{14}-[A-Z]{10}-[A-Z]", key) for key in keys)
                or keys != [bound[target]["inchikey"] for target, *_ in rows]):
            return None
    except (AttributeError, KeyError, OSError, TypeError, ValueError):
        return None
    return "SMILES만으로 얻은 추정값은 결정형을 지정하지 않는다."


def target_epi_display(properties, *, contract=TARGET_EPI_CONTRACT, root=None, inventory=None):
    """Project the pinned target estimates and recorded verification limits."""
    error = "Invalid declared target EPI estimate display"
    if contract not in (TARGET_EPI_CONTRACT, *TARGET_EPI_RELATIONSHIP_CONTRACTS):
        raise ValueError(error)
    rows, statements = [], []
    try:
        for target, record in sorted(properties.items()):
            if not isinstance(record, dict) or "epi_estimates" not in record:
                continue
            if not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", target):
                raise ValueError(error)
            estimates = record["epi_estimates"]
            values = [estimates[key] for key in (
                "melting_point_c", "normal_boiling_point_c", "vapor_pressure_mmhg_at_25_c",
            )]
            if any(type(value) not in (int, float) for value in values):
                raise ValueError(error)
            mp, bp, pressure = (Decimal(str(value)) for value in values)
            literature = record["literature"]
            if not all(value.is_finite() for value in (mp, bp, pressure)) or pressure <= 0:
                raise ValueError(error)
            if (literature["normal_boiling_point_status"] != "unverified"
                    or literature["vapor_pressure_at_25_c_status"] != "unverified"):
                return None
            rows.append([target, f"{mp:.2f}", f"{bp:.2f}", f"{pressure:.2e}"])
            statements.append(f"검토한 근거에서 {target}의 정상 끓는점과 25 °C 증기압 실측값은 확인되지 않았다.")
        if not rows:
            return None
        equivalence = properties["method"]["equivalence"]
        version = equivalence["reference_version"]
        if equivalence["reference_implementation"] != "EPA EPI Suite for Windows" or equivalence["status"] != "unverified":
            return None
        if not re.fullmatch(r"[0-9]+(?:\.[0-9]+)+", version):
            raise ValueError(error)
        statements.append(f"Windows EPA EPI Suite v{version}과의 동등성은 미검증이다.")
    except (AttributeError, KeyError, TypeError, InvalidOperation, ValueError):
        raise ValueError(error) from None
    if contract in TARGET_EPI_RELATIONSHIP_CONTRACTS:
        measured_points = [(target, properties[target]["literature"].get("melting_point"))
                           for target, *_ in rows]
        relationships = [(target, record) for target, record in measured_points
                         if isinstance(record, dict) and "mp_dsc_source_relationship" in record]
        if len(rows) != 2 or len(relationships) != 1 or root is None or not isinstance(inventory, dict):
            raise ValueError("Invalid declared MP/DSC relationship")
        [(target, record)] = relationships
        statements.append(mp_dsc_relationship_statement(target, record, root, inventory))
    if contract in TARGET_EPI_CAUSE_CONTRACTS:
        cause_statement = target_epi_gap_cause_statement(properties, rows)
        if cause_statement is None:
            raise ValueError("Invalid declared target EPI melting-point gap cause")
        statements.append(cause_statement)
    if contract == TARGET_EPI_PREDICTION_FORM_CONTRACT:
        form_statement = target_epi_prediction_form_statement(properties, rows, root, inventory)
        if form_statement is None:
            raise ValueError("Invalid declared target EPI prediction crystal-form scope")
        statements.append(form_statement)
    return {"table_contract": contract, "headers": list(TARGET_EPI_HEADERS),
            "rows": rows, "verification_statements": statements}


def target_epi_number(cell):
    """Parse the same displayed value in decimal, e, or ×10 notation."""
    text = normalize("NFKC", rendered_inline_text(cell)).replace("−", "-").strip()
    if match := re.fullmatch(rf"({NUMBER.pattern})\s*[×x]\s*10\s*\^?\s*([+-]?[0-9]+)", text):
        text = f"{match[1]}e{match[2]}"
    if len(text) <= 48 and NUMBER.fullmatch(text):
        try:
            return Decimal(text)
        except InvalidOperation:
            pass
    return None


def target_epi_diagnostic(root, lines):
    payload = declared_section(root, TARGET_PHYSICAL_SECTION, "target physical properties")
    properties = payload.get("target_physical_properties") if payload is not None else None
    if not isinstance(properties, dict) or "estimates_display" not in properties:
        return None
    declared = properties["estimates_display"]
    if not isinstance(declared, dict):
        raise ValueError("Invalid declared target EPI estimate display")
    contract = declared.get("table_contract")
    inventory = (json.loads((root / "job-manifest.json").read_bytes()).get("files")
                 if contract in TARGET_EPI_RELATIONSHIP_CONTRACTS else None)
    display = target_epi_display(properties, contract=contract, root=root, inventory=inventory)
    if display is None or declared != display:
        raise ValueError("Invalid declared target EPI estimate display")
    headers = [i for i in range(len(lines) - 1)
               if separator(lines[i + 1]) and tuple(table_cells(lines[i])) == TARGET_EPI_HEADERS]
    issues = []
    if not headers:
        issues.append({"code": "missing_table"})
    else:
        issues.extend({"code": "duplicate_table", "line": i + 1} for i in headers[1:])
        expected = {row[0]: (i, row[1:]) for i, row in enumerate(display["rows"], 1)}
        seen = set()
        for line, cells in table_rows(lines, headers[0] + 2):
            target = cells[0]
            if target not in expected:
                issues.append({"code": "unexpected_row", "line": line})
                continue
            row, values = expected[target]
            if target in seen:
                issues.append({"code": "duplicate_row", "line": line, "row": row})
                continue
            seen.add(target)
            for column, value in enumerate(values, 2):
                if len(cells) < column or target_epi_number(cells[column - 1]) != Decimal(value):
                    issues.append({"code": "cell_mismatch", "line": line, "row": row, "column": column})
        issues.extend({"code": "missing_row", "row": row}
                      for target, (row, _) in expected.items() if target not in seen)
    visible = [" ".join(rendered_inline_text(value).split()) for value, _ in inline_blocks(lines)]
    issues.extend({"code": "missing_verification_statement", "row": row}
                  for row, statement in enumerate(display["verification_statements"], 1)
                  if not any(statement in block for block in visible))
    if issues:
        return "target_epi_row_issues", TARGET_EPI_ERROR, issues[:MAX_TARGET_EPI_ISSUES]
    return None


def measured_property_source(cell):
    link = INLINE.match(cell)
    if link and (url := physical_control_url(link[0])):
        tail = cell[link.end():]
        if not tail or tail.startswith(" "):
            return url, tail.removeprefix(" ")
    return None


def measured_property_display(records):
    """Project the declared target measurements without rounding or inferring values."""
    error = "Invalid declared measured target property display"

    def literal(value):
        if (not isinstance(value, str) or not value or value != value.strip()
                or value.splitlines() != [value] or table_cells(f"| {value} |") != [value]):
            raise ValueError(error)
        return value

    def temperature(value):
        if type(value) not in (int, float):
            raise ValueError(error)
        number = Decimal(str(value))
        if not number.is_finite():
            raise ValueError(error)
        return number

    def detail(value, label):
        if value is None:
            return f"{label} 미기록"
        value = literal(value)
        return f"{label} 미지정" if value.casefold() == "unspecified" else value

    def citation(url, locator):
        cell = f"[원문]({url})" + (f" {locator}" if locator else "")
        if measured_property_source(cell) != (url, locator):
            raise ValueError(error)
        return cell

    if not isinstance(records, list) or not records:
        raise ValueError(error)
    rows, seen = [], set()
    try:
        for record in records:
            target = literal(record["target"])
            url = literal(record["primary_url"])
            locator = literal(record["primary_locator"])
            bounds = record["range_c"]
            if (target in seen or not HTTP_URL.fullmatch(url) or not has_http_host(url)
                    or not isinstance(bounds, list) or len(bounds) != 2):
                raise ValueError(error)
            seen.add(target)
            low, high = map(temperature, bounds)
            if low > high:
                raise ValueError(error)
            form = detail(record.get("solid_form"), "결정형")
            method = detail(record.get("method"), "측정법")
            mp_details = [form, method]
            if "sample_description" in record:
                mp_details.append(literal(record["sample_description"]))
            rows.append([target, "MP", f"{low:f}–{high:f} °C", " · ".join(mp_details), citation(url, locator)])
            if "additional_dsc_peak_c" in record:
                peak = temperature(record["additional_dsc_peak_c"])
                dsc_details = [form, "DSC"]
                if "additional_dsc_conditions" in record:
                    dsc_details.append(literal(record["additional_dsc_conditions"]))
                dsc_locator = literal(record["additional_dsc_locator"]) if "additional_dsc_locator" in record else ""
                rows.append([target, "DSC 피크", f"{peak:f} °C", " · ".join(dsc_details), citation(url, dsc_locator)])
            elif {"additional_dsc_conditions", "additional_dsc_locator"}.intersection(record):
                raise ValueError(error)
    except (KeyError, TypeError, InvalidOperation, ValueError):
        raise ValueError(error) from None
    return {"table_contract": MEASURED_PROPERTY_CONTRACT, "headers": list(MEASURED_PROPERTY_HEADERS), "rows": rows}


def measured_property_diagnostic(root, lines):
    payload = declared_section(root, METHOD_SECTION, "required method sources")
    methods = payload.get("required_method_sources") if payload is not None else None
    if not isinstance(methods, dict) or "measured_property_display" not in methods:
        return None
    display = measured_property_display(methods.get("measured_melting_points"))
    if methods["measured_property_display"] != display:
        raise ValueError("Invalid declared measured target property display")
    expected = {tuple(row[:2]): (i, row) for i, row in enumerate(display["rows"], 1)}
    seen, issues = set(), []
    first_table = None
    for i in range(len(lines) - 1):
        if not separator(lines[i + 1]) or tuple(table_cells(lines[i])) != MEASURED_PROPERTY_HEADERS:
            continue
        for line, cells in table_rows(lines, i + 2):
            if len(cells) != len(MEASURED_PROPERTY_HEADERS):
                raise ValueError(f"line {line}: malformed table row or missing blank line after table")
            key = tuple(cells[:2])
            if key not in expected:
                continue
            row, wanted = expected[key]
            if key in seen:
                issues.append({"code": "duplicate_row", "line": line, "row": row})
                continue
            if first_table is None:
                first_table = i
            elif i != first_table:
                issues.append({"code": "split_table", "line": line, "row": row})
            seen.add(key)
            for column, (actual, value) in enumerate(zip(cells[2:], wanted[2:], strict=True), 3):
                if column == len(wanted):
                    actual, value = measured_property_source(actual), measured_property_source(value)
                if actual != value:
                    issues.append({"code": "cell_mismatch", "line": line, "row": row, "column": column})
    for key, (row, _) in expected.items():
        if key in seen:
            continue
        target, measurement = key
        issue = {"code": "missing_row", "row": row}
        # Only disclose canonical slugs and the fixed measurement labels from the reconstructed display.
        if len(target) <= 64 and re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", target):
            issue["expected_identity"] = {"target": target, "measurement": measurement}
        issues.append(issue)
    if issues:
        return "measured_property_row_issues", MEASURED_PROPERTY_ERROR, issues[:MAX_MEASURED_PROPERTY_ISSUES]
    return None


def yield_percent_display(value):
    if type(value) not in (int, float) or not (number := Decimal(str(value))).is_finite():
        raise ValueError("Expected a finite recorded yield percentage")
    return f"{number:.2f}"


def current_yield_display(records):
    error = "Invalid declared current yield display"
    if not isinstance(records, list) or not records:
        raise ValueError(error)
    execution = {"completed": "완료", "partial": "부분 완료"}
    evidence = {"unsupported": "미지원", "success": "성공", "failed": "실패", "not_run": "미실행"}
    applicability = {"unknown": "미확인", "supported": "지원", "unsupported": "미지원", "out_of_domain": "적용 범위 밖"}
    rows, seen = [], set()
    try:
        for record in records:
            step = record["report_step"]
            if (not isinstance(step, str) or not re.fullmatch(r"[A-Z0-9][0-9]+", step)
                    or step in seen):
                raise ValueError(error)
            seen.add(step)
            validated = record["validated_yield_percent"]
            rows.append([step, yield_percent_display(record["current_generic_percent"]),
                         execution[record["yield_execution_status"]], evidence[record["yield_evidence"]],
                         applicability[record["applicability"]],
                         "부재" if validated is None else yield_percent_display(validated) + "%"])
    except (KeyError, TypeError, InvalidOperation, ValueError):
        raise ValueError(error) from None
    return {"table_contract": CURRENT_YIELD_CONTRACT, "headers": list(CURRENT_YIELD_HEADERS), "rows": rows}


def current_yield_diagnostic(root, lines):
    payload = declared_section(root, CURRENT_YIELD_SECTION, "yield input distinction")
    facts = payload.get("yield_input_distinction") if payload is not None else None
    if not isinstance(facts, dict) or "current_yield_display" not in facts:
        return None
    display = current_yield_display(facts.get("current_yield_rows"))
    if facts["current_yield_display"] != display:
        raise ValueError("Invalid declared current yield display")
    issues = exact_yield_row_issues(lines, display, CURRENT_YIELD_HEADERS)
    if issues:
        return "current_yield_row_issues", CURRENT_YIELD_ERROR, issues[:MAX_CURRENT_YIELD_ISSUES]
    return None


def order_probe_display(facts):
    probe_keys = ("probe_original_percent", "probe_reversed_percent", "current_matches_probe")
    if not any(key in facts for key in probe_keys):
        return None
    error = "Invalid declared yield order-probe display"
    current = facts.get("current_generic_percent")
    original, reversed_order, matches = (facts.get(key) for key in probe_keys)
    if (not isinstance(current, dict) or not current
            or any(not isinstance(mapping, dict) or mapping.keys() != current.keys()
                   for mapping in (original, reversed_order, matches))):
        raise ValueError(error)
    rows = []
    try:
        for step, percent in current.items():
            if not isinstance(step, str) or not re.fullmatch(r"[A-Z0-9][0-9]+", step):
                raise ValueError(error)
            original_value = yield_percent_display(original[step])
            reversed_value = yield_percent_display(reversed_order[step])
            scenarios = {"original": (original_value, "원순서"), "reversed": (reversed_value, "역순서")}
            matching_value, matching_label = scenarios[matches[step]]
            if matching_value != yield_percent_display(percent):
                raise ValueError(error)
            rows.append([step, original_value, reversed_value, matching_label])
    except (KeyError, TypeError, InvalidOperation, ValueError):
        raise ValueError(error) from None
    return {"table_contract": ORDER_PROBE_CONTRACT, "headers": list(ORDER_PROBE_HEADERS), "rows": rows}


def order_probe_diagnostic(root, lines):
    payload = declared_section(root, CURRENT_YIELD_SECTION, "yield input distinction")
    facts = payload.get("yield_input_distinction") if payload is not None else None
    if not isinstance(facts, dict) or "order_probe_display" not in facts:
        return None
    display = order_probe_display(facts)
    if display is None or facts["order_probe_display"] != display:
        raise ValueError("Invalid declared yield order-probe display")
    issues = exact_yield_row_issues(lines, display, ORDER_PROBE_HEADERS)
    if issues:
        return "order_probe_row_issues", ORDER_PROBE_ERROR, issues[:MAX_ORDER_PROBE_ISSUES]
    return None


def exact_yield_row_issues(lines, display, columns):
    expected = {row[0]: (i, row) for i, row in enumerate(display["rows"], 1)}
    seen, issues = set(), []
    headers = [i for i in range(len(lines) - 1)
               if separator(lines[i + 1]) and tuple(table_cells(lines[i])) == columns]
    issues.extend({"code": "duplicate_table", "line": i + 1} for i in headers[1:])
    for header in headers:
        for line, cells in table_rows(lines, header + 2):
            if len(cells) != len(columns):
                raise ValueError(f"line {line}: malformed table row or missing blank line after table")
            step = cells[0]
            if step not in expected:
                issues.append({"code": "unexpected_row", "line": line})
                continue
            row, wanted = expected[step]
            if step in seen:
                issues.append({"code": "duplicate_row", "line": line, "row": row})
                continue
            seen.add(step)
            for column, (actual, value) in enumerate(zip(cells[1:], wanted[1:], strict=True), 2):
                if actual != value:
                    issues.append({"code": "cell_mismatch", "line": line, "row": row, "column": column,
                                   "expected": value})
    issues.extend({"code": "missing_row", "row": row} for step, (row, _) in expected.items() if step not in seen)
    return issues


def ee_bound(value):
    if match := EE_BOUND.fullmatch(value):
        operator, amount = match.groups()
        return {"≤": "<=", "≥": ">="}.get(operator, operator or "="), Decimal(amount)
    return None


def literature_locator_key(locator):
    # Compact only the spaces at recognized citation keyword boundaries.
    return re.sub(r"\b(?:Comparative ?Example|Example|entry) ?(?=[0-9])|\bTable ?(?=[IVXLCDM]+\.[0-9])",
                  lambda match: match[0].replace(" ", ""), locator)


def whitespace_only_display(raw, display):
    return (isinstance(display, str) and bool(display.strip()) and len(display.splitlines()) == 1
            and "\r" not in display and "\n" not in display
            and "".join(display.split()) == "".join(raw.split()))


def literature_display_values(row, conditions):
    raw_source = row.get("source_cell")
    link = INLINE.match(raw_source) if isinstance(raw_source, str) else None
    locator = row.get("locator_display")
    display_conditions = row.get("conditions_cell_display")
    conditions_match = ("conditions_cell_display" not in row if conditions is None
                        else whitespace_only_display(conditions, display_conditions))
    if (row["display_cell_contract"] != LITERATURE_DISPLAY_CONTRACT
            or not whitespace_only_display(row["locator"], locator)
            or not link or not link["link"] or destination(link["destination"]) != row["url"]
            or raw_source[link.end():] != f" {row['locator']}"
            or row.get("source_cell_display") != f"{link[0]} {locator}"
            or not conditions_match):
        raise ValueError(f"Invalid literature display projection: {row['step']} {row['locator']}")
    return locator, display_conditions


def literature_outcome_cell(row):
    if "outcome_cell_contract" not in row:
        return None
    cell = row.get("outcome_cell")
    if (row["outcome_cell_contract"] != LITERATURE_OUTCOME_CONTRACT
            or not isinstance(cell, str) or not cell.strip() or cell.splitlines() != [cell]
            or table_cells(f"| {cell} |") != [cell.strip()]):
        raise ValueError(f"Invalid literature outcome cell contract: {row['step']} {row['locator']}")
    return cell


def literature_facts(root):
    payload = declared_section(root, LITERATURE_SECTION, "literature crosswalk")
    if payload is None:
        return None
    records = payload.get("literature_crosswalk")
    if not isinstance(records, list) or not records:
        raise ValueError("Expected a nonempty literature crosswalk")
    facts = {}
    for row in records:
        if not isinstance(row, dict) or not all(
            isinstance(row.get(key), str) and row[key].strip() for key in ("step", "locator", "url")
        ) or not HTTP_URL.fullmatch(row["url"]) or not has_http_host(row["url"]):
            raise ValueError("Invalid literature crosswalk row: expected step, locator and HTTP(S) URL")
        locator = row["locator"]
        conditions = None
        if "conditions_cell_contract" in row:
            conditions = row.get("conditions_cell")
            if row["conditions_cell_contract"] != "literal-conditions-v1" or not isinstance(conditions, str) or not conditions.strip():
                raise ValueError(f"Invalid literature conditions cell contract: {row['step']} {locator}")
        if "display_cell_contract" in row:
            locator, conditions = literature_display_values(row, conditions)
        locator = " ".join(locator.split())
        key = (row["step"], literature_locator_key(locator), row["url"])
        if key in facts:
            raise ValueError(f"Duplicate declared literature crosswalk row: {key[0]} {locator}")
        if conditions is not None:
            conditions = " ".join(conditions.split())
        ee = row.get("ee", row.get("product_ee"))
        if ee is not None:
            if not isinstance(ee, str):
                raise ValueError(f"Invalid declared literature ee: {key[0]} {locator}")
            ee = ee.strip()
            if ee.casefold() not in EE_UNREPORTED and ee_bound(ee) is None:
                raise ValueError(f"Invalid declared literature ee: {key[0]} {locator}")
        outcome = literature_outcome_cell(row)
        facts[key] = locator, conditions, ee, " ".join(outcome.split()) if outcome is not None else None
    return facts


def literature_table_headers(lines):
    for i in range(len(lines) - 1):
        if not separator(lines[i + 1]):
            continue
        header = [" ".join(cell.strip("`* ").casefold().split()) for cell in table_cells(lines[i])]
        if len(header) == len(LITERATURE_HEADERS) and all(
            cell in names for cell, names in zip(header, LITERATURE_HEADERS)
        ):
            yield i


def literature_row_issues(lines, expected, *, headers=None):
    if headers is None:
        headers = literature_table_headers(lines)
    seen, issues = set(), []
    for i in headers:
        for number, cells in table_rows(lines, i + 2):
            step, source = cells[:2]  # The exporter has already validated table widths.
            link = INLINE.match(source)
            remainder = source[link.end():] if link and link["link"] else ""
            if not remainder or not remainder[0].isspace() or not (locator := " ".join(remainder.split())):
                issues.append(f"Line {number}, literature {step}: use a clickable [원문](URL) followed by the exact locator outside the link.")
                continue
            url = destination(link["destination"])
            key = (step, literature_locator_key(locator), url)
            if key not in expected:
                issues.append(f"Line {number}, literature {step}: undeclared step, locator or URL combination: {locator} ({url}).")
            elif key in seen:
                issues.append(f"Line {number}, literature {step}: duplicate crosswalk row for {locator}.")
            else:
                seen.add(key)
                _, conditions, ee, outcome = expected[key]
                if conditions is not None and " ".join(cells[3].split()) != conditions:
                    issues.append(f"Line {number}: literature conditions cell must match {conditions!r} ({step}).")
                if outcome is not None and " ".join(cells[4].split()) != outcome:
                    issues.append(f"Line {number}: literature outcome cell must match {outcome!r} ({step}).")
                elif ee is not None:
                    expected_ee = ee_bound(ee)
                    outcome_text = unescape(cells[4]).replace("**", "").replace("`", "")
                    if any(expected_ee is None
                           or ee_bound(match["parenthesized"] or match["after"] or match["before"]) != expected_ee
                           for match in EE_CLAIM.finditer(outcome_text)):
                        issues.append(f"Line {number}, literature {step}: ee must match declared {ee!r} for {locator}.")
    for key in sorted(expected.keys() - seen):
        step, _, url = key
        locator = expected[key][0]
        issues.append(f"Missing literature crosswalk row for {step}: {locator} ({url}).")
    return issues


def candidate_precedent_rows(interpretation, literature, rank_one):
    """Validate the opt-in display against its pair keys and rebound citations."""
    comparison = interpretation.get("candidate_precedent_comparison", {})
    if not isinstance(comparison, dict) or "display_table" not in comparison:
        return None
    error = "Invalid declared candidate comparison display table"
    try:
        display = comparison["display_table"]
        if (display["table_contract"] != CANDIDATE_PRECEDENT_CONTRACT
                or ("layout_contract" in display and display["layout_contract"] != CANDIDATE_PRECEDENT_LAYOUT_CONTRACT)
                or ("literature_layout_contract" in display
                    and (display["literature_layout_contract"] != LITERATURE_CHAPTER_CONTRACT
                         or display.get("layout_contract") != CANDIDATE_PRECEDENT_LAYOUT_CONTRACT))
                or tuple(display["headers"]) != CANDIDATE_PRECEDENT_HEADERS
                or not isinstance(display["rows"], list)
                or not isinstance(comparison["pairs"], list) or not comparison["pairs"]
                or not isinstance(literature, list)
                or rank_one["table_contract"] != "rank-one-five-column-v1"
                or not isinstance(rank_one["rows"], list)):
            raise ValueError(error)
        pairs = {f"/pairs/{i}": pair for i, pair in enumerate(comparison["pairs"])}
        crosswalk = {f"/literature_crosswalk/{i}": row for i, row in enumerate(literature)}
        rank_rows = {row["report_step"]: row for row in rank_one["rows"]}
        if len(rank_rows) != len(rank_one["rows"]):
            raise ValueError(error)
        seen, expected = set(), {}
        for ordinal, row in enumerate(display["rows"], 1):
            pair_pointer = row["pair_pointer"]
            pair = pairs[pair_pointer]
            precedent = comparison["precedents"][pair["precedent_id"]]["crosswalk_pointer"]
            source = crosswalk[precedent]
            model = {"Parrot": "parrot", "ASKCOS": "askcos"}[pair["model"]]
            candidate = rank_rows[pair["step"]][model]
            candidate_ref = pair["candidate_ref"]
            source_binding = comparison["sources"][candidate_ref["source_id"]]
            locator = candidate_ref["locator"]
            if not isinstance(locator, str) or not locator:
                raise ValueError(error)
            locator = "#" + locator if locator.startswith("/") else locator
            expected_locator = (f"CSV line {candidate['source_csv_line']}" if model == "parrot"
                                else candidate["source_locator"])
            key = f"{pair['step']} · {pair['model']} {pair['rank']}순위 · {locator}"
            citation = f"[원문]({source['url']}) {source.get('locator_display', source['locator'])}"
            parsed = INLINE.match(citation)
            cells = row["table_cells"]
            if (pair_pointer in seen or key in expected or row["precedent_pointer"] != precedent
                    or source["step"] != pair["step"] or type(pair["rank"]) is not int or pair["rank"] < 1
                    or type(candidate["rank"]) is not int or pair["rank"] != candidate["rank"]
                    or locator != expected_locator
                    or any(source_binding[field] != candidate["source"][field] for field in ("path", "sha256"))
                    or not HTTP_URL.fullmatch(source["url"]) or not has_http_host(source["url"])
                    or not parsed or not parsed["link"] or destination(parsed["destination"]) != source["url"]
                    or not isinstance(cells, list) or len(cells) != 5
                    or any(not isinstance(cell, str) or not cell.strip() or cell.splitlines() != [cell]
                           or table_cells(f"| {cell} |") != [cell] for cell in cells)
                    or cells[:2] != [key, citation]):
                raise ValueError(error)
            seen.add(pair_pointer)
            expected[key] = (ordinal, cells)
        if seen != pairs.keys():
            raise ValueError(error)
    except (KeyError, TypeError, ValueError):
        raise ValueError(error) from None
    return expected


def candidate_precedent_diagnostic(root, lines):
    payload = declared_section(root, CANDIDATE_PRECEDENT_SECTION, "candidate comparison")
    if payload is None:
        return None
    interpretation = payload.get("chemical_interpretation")
    if not isinstance(interpretation, dict):
        return None
    comparison = interpretation.get("candidate_precedent_comparison")
    if not isinstance(comparison, dict) or "display_table" not in comparison:
        return None
    crosswalk = declared_section(root, LITERATURE_SECTION, "literature crosswalk")
    expected = candidate_precedent_rows(interpretation, (crosswalk or {}).get("literature_crosswalk"), condition_facts(root))
    headers = [i for i in range(len(lines) - 1) if separator(lines[i + 1])
               and tuple(table_cells(lines[i])) == CANDIDATE_PRECEDENT_HEADERS]
    issues = candidate_precedent_issues(lines, expected, headers)
    if issues:
        return "candidate_precedent_issues", CANDIDATE_PRECEDENT_ERROR, issues
    if comparison["display_table"].get("layout_contract") == CANDIDATE_PRECEDENT_LAYOUT_CONTRACT:
        issues = candidate_precedent_layout_issues(lines, headers[0])
        if issues:
            return "candidate_precedent_layout_issues", CANDIDATE_PRECEDENT_LAYOUT_ERROR, issues
    if comparison["display_table"].get("literature_layout_contract") == LITERATURE_CHAPTER_CONTRACT:
        # Recheck the crosswalk for callers confirming a chapter diagnostic independently.
        crosswalk_headers = list(literature_table_headers(lines))
        facts = literature_facts(root)
        if facts is not None and not literature_row_issues(lines, facts, headers=crosswalk_headers):
            issues = literature_chapter_layout_issues(lines, headers[0], crosswalk_headers)
            if issues:
                return "literature_chapter_layout_issues", LITERATURE_CHAPTER_LAYOUT_ERROR, issues
    return None


def candidate_precedent_issues(lines, expected, headers):
    if not headers:
        return [{"code": "missing_table"}]
    if len(headers) > 1:
        return [{"code": "duplicate_table", "line": i + 1} for i in headers[1:MAX_CANDIDATE_PRECEDENT_ISSUES + 1]]
    seen, issues = set(), []
    for number, cells in table_rows(lines, headers[0] + 2):
        key = cells[0]
        if key not in expected:
            issues.append({"code": "unexpected_row", "line": number})
            continue
        ordinal, required = expected[key]
        if key in seen:
            issues.append({"code": "duplicate_row", "line": number, "row": ordinal})
            continue
        seen.add(key)
        for index, (actual, wanted) in enumerate(zip(cells, required, strict=True), 1):
            if actual != wanted:
                issues.append({"code": "cell_mismatch", "line": number, "row": ordinal, "column": index})
    issues.extend({"code": "missing_row", "row": ordinal} for key, (ordinal, _) in expected.items() if key not in seen)
    return issues[:MAX_CANDIDATE_PRECEDENT_ISSUES]


def candidate_precedent_layout_issues(lines, matrix):
    headings, blocks = rendered_report_blocks(lines)
    before = [(i, level, title) for i, level, title in headings if i < matrix]
    missing = [{"code": "missing_subsection", "line": matrix + 1}]
    if not before:
        return missing
    start, depth, title = before[-1]
    parent = next(((i, level) for i, level, _ in reversed(before[:-1]) if level < depth), None)
    if parent is None or parent[1] < 2:
        return missing
    parent_start, parent_depth = parent
    parent_end = next((i for i, level, _ in headings if i > parent_start and level <= parent_depth), len(lines))
    label = " ".join(title.casefold().split())
    if any(parent_start < i < parent_end and i != start and level == depth
           and " ".join(other.casefold().split()) == label for i, level, other in headings):
        return missing
    end = next((i for i, level, _ in headings if i > start and level <= depth), len(lines))
    surplus = [i for i, _ in blocks if start < i < end and i != matrix]
    surplus.extend(i for i, _, _ in headings if start < i < end)
    return [{"code": "extra_subsection_block", "line": i + 1}
            for i in sorted(surplus)[:MAX_CANDIDATE_PRECEDENT_ISSUES]]


def literature_chapter_layout_issues(lines, matrix, crosswalk_headers):
    headings, blocks = rendered_report_blocks(lines)
    chapters = [i for i, depth, title in headings if depth == 2 and LITERATURE_CHAPTER_TITLE.fullmatch(title)]
    if not chapters:
        return [{"code": "missing_chapter", "line": matrix + 1}]
    if len(chapters) > 1:
        return [{"code": "ambiguous_chapter", "line": i + 1}
                for i in chapters[1:MAX_CANDIDATE_PRECEDENT_ISSUES + 1]]
    start = chapters[0]
    end = next((i for i, depth, _ in headings if i > start and depth <= 2), len(lines))
    crosswalk = next((i for i in crosswalk_headers if start < i < end), None)
    misplaced = {i for i in [*crosswalk_headers, matrix] if not start < i < end}
    if crosswalk is not None and matrix < crosswalk:
        misplaced.add(matrix)
    surplus = {i for i, _ in blocks if start < i < end and i not in (crosswalk, matrix)}
    issues = [(i, "misplaced_table") for i in misplaced]
    issues.extend((i, "extra_chapter_block") for i in surplus)
    return [{"code": code, "line": i + 1} for i, code in sorted(issues)[:MAX_CANDIDATE_PRECEDENT_ISSUES]]


def harness_cells(rows):
    if not isinstance(rows, list) or not rows:
        raise ValueError("Expected nonempty declared harness table rows")
    expected = {}
    for row in rows:
        if not isinstance(row, list) or len(row) != 3 or not isinstance(row[0], str) or not all(
            type(cell) in (str, int, float) and str(cell).strip() for cell in row
        ):
            raise ValueError("Invalid declared harness table row")
        label, *values = (" ".join(str(cell).split()) for cell in row)
        if label in expected:
            raise ValueError(f"Duplicate declared harness label: {label}")
        expected[label] = values
    return expected


def harness_facts(root):
    payload = declared_section(root, HARNESS_SECTION, "harness comparison")
    if payload is None:
        return None
    comparison = payload.get("harness_comparison")
    if not isinstance(comparison, dict):
        raise ValueError("Expected a harness comparison object")
    if "table_contract" not in comparison:
        return None
    if comparison["table_contract"] != "harness-comparison-three-column-v1":
        raise ValueError("Unsupported harness comparison table contract")
    coverage = comparison.get("coverage")
    rows = comparison.get("coverage_rows")
    if not isinstance(coverage, dict) or not isinstance(rows, list):
        raise ValueError("Expected declared harness coverage and projected rows")
    projected = {}
    for row in rows:
        metric = row.get("metric") if isinstance(row, dict) else None
        if not isinstance(metric, str) or metric not in coverage or metric in projected:
            raise ValueError("Unknown or duplicate projected harness metric")
        counts = coverage[metric]
        if not isinstance(counts, dict) or not all(type(counts.get(key)) is int for key in ("openCode", "pi", "total")):
            raise ValueError(f"Invalid harness coverage counts: {metric}")
        total = counts["total"]
        cells = row.get("table_cells")
        if (not all(0 <= counts[key] <= total for key in ("openCode", "pi"))
                or not isinstance(cells, list) or cells[1:] != [f"{counts[key]} / {total}" for key in ("openCode", "pi")]):
            raise ValueError(f"Invalid harness coverage projection: {metric}")
        projected[metric] = cells
    if projected.keys() != coverage.keys():
        raise ValueError("Harness coverage projection is missing declared metrics")
    return {"summary": harness_cells(comparison.get("table_rows")), "coverage": harness_cells(list(projected.values()))}


def harness_row_issues(lines, expected):
    seen = {kind: set() for kind in expected}
    issues = []
    for i in range(len(lines) - 1):
        if not separator(lines[i + 1]):
            continue
        header = tuple(" ".join(cell.casefold().split()) for cell in table_cells(lines[i]))
        kind = HARNESS_HEADERS.get(header)
        if kind is None:
            continue
        for number, cells in table_rows(lines, i + 2):
            label, *values = (" ".join(cell.split()) for cell in cells)
            if label not in expected[kind]:
                issues.append(f"Line {number}: undeclared harness {kind} row.")
                continue
            if label in seen[kind]:
                issues.append(f"Line {number}: duplicate harness {kind} row: {label}.")
            seen[kind].add(label)
            if kind == "coverage":
                values = [re.sub(r"\s*/\s*", " / ", value) for value in values]
            if values != expected[kind][label]:
                opencode, pi = expected[kind][label]
                issues.append(f"Line {number}, harness {kind} {label}: expected OpenCode {opencode!r} and Pi {pi!r}.")
    for kind, rows in expected.items():
        for label in sorted(rows.keys() - seen[kind]):
            issues.append(f"Missing harness {kind} row: {label}.")
    return issues


def component_tokens(cell):
    # Match code spans in full, and split unquoted tokens only at list delimiters.
    def unquoted(text):
        text = SLOT_LABEL.sub("", text.replace("**", ""))
        return {part for part in re.split(r"[\s,;·]+", text) if part.lower() not in EMPTY_COMPONENT}

    parts = set()
    cursor = 0
    for match in INLINE.finditer(cell):
        if match["literal"] is not None:
            before = cell[cursor:match.start()]
            parts.update(unquoted(before))
            if not re.search(r"[\w.\[\]+-]$", before) and not re.match(r"[\w.\[\]+-]", cell[match.end():]):
                parts.add(match["literal"])
            else:
                parts.add(match[0])
            cursor = match.end()
    return parts | unquoted(cell[cursor:])


def askcos_citations(cell):
    for match in ASKCOS_CITATION.finditer(cell):
        citation = match[0]
        if match.end() == len(cell) or cell[match.end()].isspace():
            citation = citation.removesuffix(".")
        yield citation


def temperatures(cell, header):
    cell = cell.replace("−", "-").replace("℃", "°C").replace("`", "").replace("**", "")
    match = TEMPERATURE_PAIR.fullmatch(cell)
    if match is None:
        return {}
    first, unit_a, second, unit_b, parenthetical, parenthetical_unit = match.groups()
    if parenthetical is not None:
        second, unit_b = parenthetical, parenthetical_unit
    if unit_a is None and unit_b is None and TEMP_HEADER.search(header):
        return {"c": first, "k": second}
    if unit_a and unit_b and unit_a[-1].lower() != unit_b[-1].lower():
        return {unit_a[-1].lower(): first, unit_b[-1].lower(): second}
    return {}


def condition_table_headers(lines):
    model = None
    ranks = []
    for i, line in enumerate(lines):
        if HEADING.match(line):
            names = MODEL_NAME.findall(line)
            model = names[0].lower() if len(names) == 1 else None
            ranks = [int(next(number for number in match.groups() if number is not None))
                     for match in RANK.finditer(line)]
        if not model or i + 1 >= len(lines) or not separator(lines[i + 1]):
            continue
        header = [cell.strip("`* ") for cell in table_cells(line)]
        if (len(header) != 5 or not STEP_HEADER.fullmatch(header[0])
                or not SCORE_HEADER.search(header[1])
                or not SOURCE_HEADER.search(header[4])
                or not all(re.search(pattern, cell, re.I)
                           for pattern, cell in zip(CONDITION_HEADER[model], header[2:4]))):
            continue
        yield i, model, ranks, header


def rendered_report_blocks(lines):
    """Classify block starts using the exporter's heading, image and table precedence."""
    headings, blocks = [], []
    block = None
    for i, line in enumerate(lines):
        if not line:
            block = None
        elif block == "table":
            continue
        elif match := re.fullmatch(r"(#{1,6}) +(.+?)(?: +#+)?", line):
            headings.append((i, len(match[1]), match[2]))
            block = None
        elif IMAGE.fullmatch(line):
            blocks.append((i, "image"))
            block = None
        elif i + 1 < len(lines) and separator(lines[i + 1]) and table_cells(line):
            blocks.append((i, "table"))
            block = "table"
        elif RENDERED_LIST_ITEM.fullmatch(line):
            blocks.append((i, "list"))
            block = None
        elif block != "paragraph":
            blocks.append((i, "paragraph"))
            block = "paragraph"
    return headings, blocks


def condition_section_diagnostic(root, lines, facts):
    """Check rendered layout only in an unambiguous condition section after row validation."""
    manifest = json.loads((root / "job-manifest.json").read_bytes())
    if manifest.get("job_mode") == "diagnostic_only":
        return None
    headings, blocks = rendered_report_blocks(lines)
    condition_headings = [(i, depth) for i, depth, title in headings if CONDITION_SECTION_TITLE.fullmatch(title)]
    if len(condition_headings) != 1:
        return None
    start, depth = condition_headings[0]
    end = next((i for i, level, _ in headings if i > start and level <= depth), len(lines))
    section_blocks = {i: kind for i, kind in blocks if start < i < end}
    candidates = {start + 1 + i: model for i, model, ranks, _ in condition_table_headers(lines[start + 1:end])
                  if all(rank == 1 for rank in ranks)}
    if facts.get("layout_contract") == CONDITION_LAYOUT_CONTRACT:
        if set(candidates.values()) != {"askcos", "parrot"}:
            return None
        field, message = "condition_section_layout_lines", CONDITION_SECTION_LAYOUT_ERROR
        flagged = condition_tables_only_lines(lines, start, section_blocks, candidates)
    else:
        if sorted(candidates.values()) != ["askcos", "parrot"]:
            return None
        field, message = "condition_section_list_lines", CONDITION_SECTION_LIST_ERROR
        flagged = [i for i, kind in section_blocks.items() if kind == "list"]
    if flagged:
        return field, message, [i + 1 for i in flagged[:MAX_CONDITION_SECTION_LINES]]
    return None


def condition_tables_only_lines(lines, start, blocks, candidates):
    flagged = []
    seen_models = set()
    capability_seen = False
    last_candidate = max(candidates)
    for i, kind in blocks.items():
        if kind == "table" and i in candidates:
            model = candidates[i]
            if model in seen_models:
                flagged.append(i)
            seen_models.add(model)
        elif kind == "table" and tuple(cell.strip("`* ") for cell in table_cells(lines[i])) == CAPABILITY_HEADERS:
            if capability_seen or i < last_candidate:
                flagged.append(i)
            capability_seen = True
        else:
            flagged.append(i)
    return flagged if capability_seen else [start, *flagged]


def condition_row_issues(text, facts):
    """Check only the declared rank-one table contract, not scientific validity."""
    expected = {row["report_step"]: row for row in facts["rows"]}
    seen, issues = set(), []
    lines = [line.strip() for line in text.splitlines()]
    for i, model, ranks, header in condition_table_headers(lines):
        if any(rank != 1 for rank in ranks):
            issues.append(f"Line {i + 1}: {model} required condition table needs a rank-one heading.")
            continue
        for number, cells in table_rows(lines, i + 2):
            label = cells[0].strip("`* ")
            if label not in expected:
                issues.append(f"Line {number}: unknown condition step {label}; use declared report_step labels.")
                continue
            key = (model, label)
            if key in seen:
                issues.append(f"Line {number}: duplicate {model} {label} rank-one row.")
            seen.add(key)
            if len(cells) != 5:
                issues.append(f"Line {number}: {model} {label} requires five columns.")
                continue
            row = expected[label][model]
            prefix = f"Line {number}, {model} {label}: "
            score = row["beam_score"] if model == "parrot" else row["score"]
            numbers = NUMBER.findall(cells[1].replace("−", "-"))
            actual = Decimal(numbers[0]) if len(numbers) == 1 else None
            precision = actual.as_tuple().exponent if actual is not None else 0
            if actual is None or precision > -3 or abs(actual - Decimal(str(score))) > Decimal(5).scaleb(precision - 1):
                issues.append(prefix + f"score must match {score} (at least three decimal places).")
            if model == "parrot":
                components = {2: {row[k] for k in ("solvent1", "solvent2") if row.get(k)},
                              3: {row[k] for k in ("catalyst1", "reagent1", "reagent2") if row.get(k)}}
                citation = str(row["source_csv_line"])
                cited_lines = [next(number for number in match.groups() if number is not None)
                               for match in CSV_LINE.finditer(cells[4])]
                if cited_lines != [citation]:
                    issues.append(prefix + f"cite physical CSV line {citation}, not a column or read offset.")
            else:
                components = {2: set(row["component_smiles"])}
                actual_temperatures = temperatures(cells[3], header[3])
                for unit in ("c", "k"):
                    field = f"temperature_{unit}"
                    value = f"{row[field]:.2f}"
                    if actual_temperatures.get(unit, "").removeprefix("+") != value:
                        issues.append(prefix + f"temperature cell must contain {field}={value}.")
                locator = row["source_locator"]
                accepted = {locator}
                source = (row.get("source") or {}).get("path")
                if source:
                    accepted.add(source + locator)
                citations = list(askcos_citations(cells[4]))
                if len(citations) != 1 or citations[0] not in accepted:
                    issues.append(prefix + f"use target-local locator {locator} alone or with its declared source path.")
            for column, declared in components.items():
                authored = component_tokens(cells[column])
                for token in sorted(declared - authored):
                    issues.append(prefix + f"column {column + 1} must preserve exact component {token!r}; keep brackets, charge and stereochemistry.")
                for token in sorted(authored - declared):
                    issues.append(prefix + f"column {column + 1} has unexpected component {token!r}; use only declared components.")
    for label in expected:
        for kind in ("parrot", "askcos"):
            if (kind, label) not in seen:
                issues.append(f"Missing {kind} {label}: use a heading naming {kind}, then the five-column rank-one table with first header '단계' and exact step label.")
    return issues


def has_http_host(value):
    try:
        return any(character.isalnum() for character in (urlsplit(value).hostname or ""))
    except ValueError:
        return False


def coded_source(literal):
    if HTTP_URL.fullmatch(literal):
        return has_http_host(literal)
    link = CODED_LINK.fullmatch(literal)
    if link:
        target = destination(link["destination"])
        if target.lower().startswith(("http://", "https://")):
            return has_http_host(target)
        return bool(LOCAL_SOURCE.fullmatch(target))
    return False


def inline_blocks(lines):
    """Yield inline content in exporter blocks with physical starting lines."""
    paragraph = []
    in_table = False
    for index, line in enumerate([*lines, ""], 1):
        table_header = bool(index < len(lines) and separator(lines[index]) and table_cells(line))
        if line and not (in_table or table_header or HEADING.match(line)
                         or LIST_ITEM.match(line) or IMAGE.fullmatch(line)):
            paragraph.append(line)
            continue
        if paragraph:
            yield "\n".join(paragraph), index - len(paragraph)
            paragraph.clear()
        if not line:
            in_table = False
        elif not IMAGE.fullmatch(line):
            in_table = table_header or in_table
            for value in (table_cells(line) if in_table else [line]):
                yield value, index


def citation_lines(lines):
    """Scan prose and inline code while respecting the exporter's link boundaries."""
    issues = set()
    def scan(value, first_line):
        start = 0
        for match in INLINE.finditer(value):
            scan_plain(value, first_line, start, match.start())
            if match["literal"] is not None and coded_source(match["literal"]):
                issues.add(first_line + value.count("\n", 0, match.start()))
            start = match.end()
        scan_plain(value, first_line, start, len(value))

    def scan_plain(value, first_line, start, end):
        for url in HTTP_URL.finditer(value, start, end):
            if has_http_host(url[0]):
                issues.add(first_line + value.count("\n", 0, url.start()))

    for value, first_line in inline_blocks(lines):
        scan(value, first_line)
    return sorted(issues)


def rendered_inline_text(value):
    """Project validated inline content to visible text, keeping source newlines."""
    parts = []
    cursor = 0
    for match in INLINE.finditer(value):
        parts.append(value[cursor:match.start()])
        if match["escape"]:
            parts.append(match[0][1:])
        elif match["literal"] is not None:
            parts.append(match["literal"])
        elif match["link"]:
            parts.append(rendered_inline_text(match["label"]))
        cursor = match.end()
    parts.append(value[cursor:])
    return "".join(parts)


def assessment_closing_labels(assessment):
    criteria = assessment.get("criteria") if isinstance(assessment, dict) else None
    if not isinstance(criteria, dict) or criteria.keys() != ASSESSMENT_CRITERIA:
        return None
    labels = [entry.get("label") if isinstance(entry, dict) else None for entry in criteria.values()]
    if any(not isinstance(label, str) or not label.strip() or label.splitlines() != [label]
           or table_cells(f"| {label} |") != [label] for label in labels):
        return None
    return set(labels) if len(set(labels)) == len(ASSESSMENT_CRITERIA) else None


def single_closing_sentence(value):
    def inline_token(match):
        if match["literal"] is not None or match["link"]:
            return "x"  # Punctuation in opaque inline spans cannot mark a sentence boundary.
        return match[0][1:] if match["escape"] else ""

    prose = INLINE.sub(inline_token, value).strip()

    def quoted_phrase(match):
        tail = prose[match.end():]
        following = tail.lstrip()
        # Keep punctuation in a final quote or a quote before a new sentence.
        if following and (len(tail) == len(following) or following[0].islower()
                          or following[0] in ",:;.!?。！？)]}"):
            return "x"
        return match[0]

    prose = re.sub(r'“[^”]*”|‘[^’]*’|"[^"]*"', quoted_phrase, prose)
    # Dotted initials and conventional mid-sentence abbreviations are ambiguous boundaries.
    prose = re.sub(r"(?<![\w.])(?:(?:[A-Za-z]\.){2,}|(?i:fig|no|eq|ref|vs|et al)\.)(?=\s+\S)"
                   r"|(?<![\w.])[A-Z]\.(?=\s+[A-Z][a-z])",
                   lambda match: match[0].replace(".", ""), prose)
    # Decimal, version and ID dots followed immediately by a token character are internal.
    endings = list(re.finditer(
        r"""[.!?。！？]+["'”’)\]}»]*(?=\s|$)|(?<=[가-힣])\.(?=[가-힣])|[。！？]+(?=[^\s"'”’)\]}»])""",
        prose,
    ))
    return len(endings) == 1 and endings[0].end() == len(prose)


def assessment_closing_diagnostic(root, lines):
    manifest_path = root / "job-manifest.json"
    if not manifest_path.is_file() or json.loads(manifest_path.read_bytes()).get("job_mode") == "diagnostic_only":
        return None
    payload = declared_section(root, ASSESSMENT_SECTION, "supplementary assessment")
    assessment = payload.get("supplementary_assessment") if payload is not None else None
    if not isinstance(assessment, dict) or "closing_layout_contract" not in assessment:
        return None
    labels = assessment_closing_labels(assessment)
    if assessment["closing_layout_contract"] != ASSESSMENT_CLOSING_CONTRACT or labels is None:
        raise ValueError("Invalid declared assessment closing layout contract")

    headings, blocks = rendered_report_blocks(lines)
    tables = [i for i, kind in blocks if kind == "table" and tuple(table_cells(lines[i])) == ASSESSMENT_HEADERS]
    if not tables:
        issues = [{"code": "missing_table"}]
    elif len(tables) > 1:
        issues = [{"code": "duplicate_table", "line": i + 1} for i in tables[1:]]
    else:
        table = tables[0]
        rows = list(table_rows(lines, table + 2))
        row_labels = [cells[0] for _, cells in rows]
        if len(row_labels) != len(labels) or set(row_labels) != labels:
            issues = [{"code": "assessment_rows", "line": table + 1}]
        else:
            issues = [{"code": "missing_pre_synthesis_check", "line": line, "column": 4}
                      for line, cells in rows if len(cells) == len(ASSESSMENT_HEADERS)
                      and rendered_inline_text(cells[-1]).strip() in {"", "-", "–", "—"}]
            following = sorted([(i, kind) for i, kind in blocks if i > table]
                               + [(i, "heading") for i, _, _ in headings if i > table])
            if not following or following[0][1] != "paragraph":
                issues.append({"code": "missing_closer", "line": table + 1})
            else:
                first = following[0][0]
                end = following[1][0] if len(following) > 1 else len(lines)
                if not single_closing_sentence(" ".join(lines[first:end])):
                    issues.append({"code": "closing_sentence", "line": first + 1})
                # The report closes on the assessment table and its one
                # sentence. A references section may follow: the course asks
                # for the sources, and a report lists them last. Everything
                # else trailing is still the padding this check exists to
                # catch, such as an appended self-review section.
                references = next((i for i, _, text in headings
                                   if i > first and text.strip() == REFERENCES_HEADING), None)
                issues.extend({"code": "extra_closing_block", "line": i + 1}
                              for i, _ in following[1:]
                              if references is None or i < references)
    if issues:
        return "assessment_closing_issues", ASSESSMENT_CLOSING_ERROR, issues[:MAX_ASSESSMENT_CLOSING_ISSUES]
    return None


def display_link_destinations(cell):
    return [destination(match["destination"]) for match in INLINE.finditer(cell) if match["link"]]



def g2_source_labels_match(cell):
    labels = [rendered_inline_text(match["label"]) for match in INLINE.finditer(cell) if match["link"]]
    if len(labels) != 2:
        return False
    sousa = r"(?<![A-Za-z])Sousa(?![A-Za-z])|수자|소우사|(?:(?:그림|Fig(?:ure)?\.?)\s*)?II\s*\.\s*11(?!\d)|제안\s*(?:도식|기전)|기전\s*제안|proposed\s+(?:scheme|mechanism)"
    knesl = r"(?<![A-Za-z])Knesl(?![A-Za-z])|크네슬|(?:별도|별개|독립)\s*실험|(?:separate|independent)\s+experiment|^\s*(?:실험(?:\s*원문)?|experiment)\s*$"
    return not (re.search(knesl, labels[0], re.IGNORECASE) or re.search(sousa, labels[1], re.IGNORECASE))


def prospective_mixture_measurement(text, ratio_reference, quotient, annotation_ratio):
    """Recognize the saved sample basis and an explicit proposal in the one assessment cell."""
    timing = r"후처리\s*전(?:에)?|워크업\s*전(?:에)?|before\s+(?:the\s+)?work[- ]?up|pre[- ]work[- ]?up"
    sample = r"반응\s*(?:혼합물|액|용액)|reaction\s+(?:mixture|liquor|solution)"
    gap = r"[^.!?\n]{0,36}"
    scoped_sample = (rf"(?:{timing}){gap}(?:{sample})|(?:{sample}){gap}(?:{timing})"
                     r"|(?<![가-힣])반응\s+후처리\s*전\s+혼합물에서(?![가-힣]|\s*(?:아니라|대신|말고))")
    future = (
        r"(?:정량|측정|분석)\s*(?:한다|할|예정|계획|이\s*필요|을\s*제안한다)"
        r"|(?:정량|측정|분석)\s*(?:하여|하며|해(?:서)?)(?=\s)[^.!?;。！？\n]{0,48}"
        r"(?:확인|검증|비교|평가)\s*(?:한다|할|예정|계획)"
        r"|(?:^|[.!?]\s+|\b(?:will|should|plan to|propose to)\s+)(?:quantify|measure|determine)\b"
    )
    completed = (
        r"(?:정량|측정|분석)\s*(?:한|된)\s*(?:결과|값)[^.!?\n]{0,100}"
        r"(?:이었다|였다|나타났다|나왔다|얻었다|확인됐|확인되었)"
    )
    if re.search(completed, text, re.IGNORECASE):
        return False
    has_scoped_sample = bool(re.search(scoped_sample, text, re.IGNORECASE))
    if has_scoped_sample and re.search(future, text, re.IGNORECASE):
        return True

    # Nominal proposals and the short sample phrase bind the sample and ratio directly.
    measure = r"(?:정량|측정|분석)"
    withdrawn = r"(?:철회|취소|보류|무산)"
    object_tail = (r"(?:(?:의|은|는|을|를)\s*|로\s+하여\s+)?\s*"
                   r"(?:(?:정량\s+)?(?:(?:제품|생성물)\s+)?비율(?:은|는|을|를)?\s*)?")

    def proposal_object(mixture, ratio_object):
        return (rf"(?:{mixture}(?:에서|의)\s+{ratio_object}"
                rf"|^\s*{ratio_object}{mixture}에서\s+)")

    preworkup_mixture = rf"(?<!\w)(?:(?:{timing})\s+(?:{sample})|반응\s+후처리\s*전\s+혼합물)"
    nominal_object = proposal_object(preworkup_mixture, ratio_reference + object_tail)
    clause_end = r"\s*[.!;。！；]?\s*\Z"
    nominal = rf"{nominal_object}(?<!\w){measure}[ \t]+제안{clause_end}"
    parenthetical = (
        rf"^\s*{quotient}{object_tail}(?<!\w){measure}[ \t]+제안[ \t]*"
        rf"\([ \t]*{annotation_ratio}[ \t]*;[ \t]*(?:{sample})[ \t]*,[ \t]*"
        rf"(?:{timing})[ \t]+시료[ \t]*\){clause_end}"
    )
    short_mixture = r"(?<!\w)후처리[ \t]+전[ \t]+혼합물"
    short_object = proposal_object(short_mixture, rf"{ratio_reference}(?:\s+방향의\s+)?{object_tail}")
    short_ending = r"(?:[ \t]+제안|\s*(?:한다|을\s*제안한다|할\s*(?:것을\s*제안한다|(?:예정|계획)(?:이다)?)))"
    short = rf"{short_object}(?<!\w){measure}{short_ending}{clause_end}"
    isolated_short_sample = rf"(?<!\w)(?:정제|분리)(?:한|된)?\s+{short_mixture}"
    inactive_clause = (
        r"(?<!\w)(?:과거|이전|당시|종전)(?:에는|에|의)?(?!\w)"
        rf"|(?<!\w)(?:문헌의|{withdrawn}(?:한|된))\s+{measure}[ \t]+제안"
    )
    continuation = r"^\s*(?:(?:이후|그\s*후|그\s*뒤)\s+)?"
    inactive_next = (
        rf"{continuation}(?:(?:이|그|해당)\s+)?제안(?:은|이|을|도)?\s*(?:이미\s*)?"
        rf"(?:없|아니|{withdrawn}|(?:채택)?하지\s*않|과거의\s*(?:것|기록))"
        rf"|{continuation}{withdrawn}(?:했다|하였다|됐다|되었다|했음|됨)?\s*[.!;。！；]?\s*\Z"
        rf"|^\s*(?:이미\s*)?{measure}(?:은|는|이|가|을|를)?\s*완료"
    )
    clauses = re.split(r"(?<=[.!?;。！？；\n])", text)
    for index in range(len(clauses) - 1, -1, -1):
        clause = clauses[index]
        bound_nominal = has_scoped_sample and re.search(nominal, clause, re.IGNORECASE)
        bound_short = re.search(short, clause, re.IGNORECASE) and not re.search(isolated_short_sample, clause)
        if not (bound_nominal or bound_short):
            # The exact annotation contains one semicolon, which the clause split separates.
            if not has_scoped_sample or index == 0 or not clauses[index - 1].endswith(";"):
                continue
            clause = clauses[index - 1] + clause
            if not re.search(parenthetical, clause, re.IGNORECASE):
                continue
        if not re.search(inactive_clause, clause):
            following = clauses[index + 1] if index + 1 < len(clauses) else ""
            return not re.search(inactive_next, following)
    return False



def declared_display_rows(display, spec, root, inventory, *, alternate_schema=None):
    schema, heading, headers, ids = spec
    schemas = (schema,) if alternate_schema is None else (schema, alternate_schema)
    if (not isinstance(display, dict) or display.keys() != {"schema", "heading", "headers", "rows"}
            or display["schema"] not in schemas or (display["heading"], display["headers"]) != (heading, list(headers))
            or not isinstance(rows := display["rows"], list) or len(rows) != len(ids)):
        raise ValueError("Invalid declared enriched display")
    labels = []
    for row, key in zip(rows, ids):
        if (not isinstance(row, dict) or row.keys() != {"id", "table_cells", "sources"} or row["id"] != key
                or not isinstance(cells := row["table_cells"], list) or len(cells) != len(headers)
                or any(not isinstance(cell, str) or not cell.strip() or cell.splitlines() != [cell] for cell in cells)
                or table_cells("| " + " | ".join(cells) + " |") != cells
                or not isinstance(refs := row["sources"], list) or not refs):
            raise ValueError("Invalid declared enriched display row")
        labels.append(rendered_inline_text(cells[0]).strip())
        for ref in refs:
            if (not isinstance(ref, dict) or ref.keys() != {"path", "sha256", "bytes", "locator"}
                    or not isinstance(ref["path"], str) or not isinstance(ref["locator"], str)
                    or not ref["locator"].strip() or type(ref["bytes"]) is not int or ref["bytes"] < 0
                    or not isinstance(ref["sha256"], str) or not re.fullmatch(r"[a-f0-9]{64}", ref["sha256"])):
                raise ValueError("Invalid declared enriched display source")
            path = root / safe_relative(ref["path"])
            fingerprint = {"bytes": ref["bytes"], "sha256": ref["sha256"]}
            if (inventory.get(ref["path"]) != fingerprint or not path.resolve().is_relative_to(root.resolve())
                    or not path.is_file()):
                raise ValueError("Enriched display source fingerprint mismatch")
            raw = path.read_bytes()
            if fingerprint != {"bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest()}:
                raise ValueError("Enriched display source fingerprint mismatch")
            if schema == COURSE_SOURCES_V2:
                course_prefix = f"/chemical_interpretation/{key}/course_explanation/"
                role_pointers = ", ".join(course_prefix + field for field in COURSE_SOURCE_FIELDS)
                if (len(refs) != 1 or ref["path"] != CHEMICAL_INTERPRETATION_SECTION
                        or ref["locator"] != role_pointers):
                    raise ValueError("Invalid declared course role source")
                try:
                    role = json.loads(raw)["chemical_interpretation"][key]["course_explanation"]["experimental_roles"]
                except (KeyError, TypeError, ValueError):
                    raise ValueError("Invalid declared course role source") from None
                if role != cells[3]:
                    raise ValueError("Invalid declared course role source value")
    if len(set(labels)) != len(labels):
        raise ValueError("Duplicated declared enriched display row labels")
    if schema in (ENRICHED_DISPLAYS["course_sources"][0], COURSE_SOURCES_V2):
        if labels != list(ids) or any(
                len(urls := display_link_destinations(row["table_cells"][2])) != (2 if row["id"] == "G2" else 1)
                or len(set(urls)) != len(urls)
                or any(urlsplit(url).scheme != "https" or not urlsplit(url).hostname for url in urls) for row in rows):
            raise ValueError("Invalid declared course source links")
    return rows


def omitted_prose_period(actual, value):
    # The opted-in display sentences use Korean prose, including sentences containing numeric results.
    return (value.endswith(".") and value[-2:-1] not in (".", "!", "?", "…", "。", "！", "？")
            and actual == value[:-1]
            and not re.search(r"://|\bwww\.|`|\]\(", value, re.IGNORECASE)
            and len(re.findall(r"(?<!\S)[가-힣]{2,}(?=\s|\.|$)", value)) >= 2)


def enriched_table_issues(lines, headings, tables, display, spec, expected, *, display_schema=None):
    _, heading, headers, _ = spec
    prose_schema, prose_rows = ENRICHED_PROSE_PERIOD_POLICIES.get(display, (None, ()))
    matches = []
    for start, depth, title in headings:
        if rendered_inline_text(title).strip() != heading:
            continue
        end = next((index for index, level, _ in headings if index > start and level <= depth), len(lines))
        matches.extend(index for index in tables if start < index < end and tuple(table_cells(lines[index])) == headers)
    matches = sorted(set(matches))
    if not matches:
        return [{"display": display, "code": "missing_table"}]
    if len(matches) > 1:
        return [{"display": display, "code": "duplicate_table", "line": matches[1] + 1}]

    expected_labels = {rendered_inline_text(row["table_cells"][0]).strip() for row in expected}
    found = {}
    unexpected = []
    for line, cells in table_rows(lines, matches[0] + 2):
        label = rendered_inline_text(cells[0]).strip()
        if label in expected_labels:
            found.setdefault(label, []).append((line, cells))
        else:
            unexpected.append({"display": display, "code": "unexpected_row", "line": line})
    row_issues, cell_issues = [], []
    for ordinal, row in enumerate(expected, 1):
        label, *values = row["table_cells"]
        records = found.get(rendered_inline_text(label).strip(), [])
        where = {"display": display, "row": ordinal}
        if not records:
            row_issues.append({**where, "code": "missing_row"})
            continue
        if len(records) > 1:
            row_issues.append({**where, "code": "duplicate_row", "line": records[1][0]})
        line, cells = records[0]
        if display_schema == COURSE_SOURCES_V2 and len(cells) != len(headers):
            column = min(len(cells) + 1, len(headers))
            cell_issues.append({**where, "code": "cell_mismatch", "line": line, "column": column})
            continue
        for column, (actual, value) in enumerate(zip(cells[1:], values), 2):
            if display == "course_sources" and column == 3:
                matches_value = display_link_destinations(actual) == display_link_destinations(value)
                if row["id"] == "G2":
                    matches_value = matches_value and g2_source_labels_match(actual)
            else:
                matches_value = rendered_inline_text(actual).split() == rendered_inline_text(value).split()
                if (not matches_value and display_schema == prose_schema and column == 2 and row["id"] in prose_rows):
                    matches_value = omitted_prose_period(actual, value)
            if not matches_value:
                cell_issues.append({**where, "code": "cell_mismatch", "line": line, "column": column})
    return row_issues + cell_issues + unexpected


def selectivity_ratio_labels(assessment):
    try:
        selectivity = assessment["criteria"]["selectivity"]
        proposal = selectivity["proposed_check"]
        products = selectivity["representative_case"]["product_pair"]
        numerator = proposal["numerator_product"]
        denominator = proposal["denominator_product"]
        identity = proposal["denominator_product_identity"]
        if (proposal["status"] != "future_proposal" or proposal["sample_basis"] != "reaction_mixture_before_workup"
                or numerator != products["numerator_product"]["source_label"]
                or denominator != products["denominator_product"]["source_label"]
                or not re.fullmatch(r"\d+′", numerator) or not re.fullmatch(r"\d+", denominator)
                or not isinstance(identity, str) or not identity.strip()
                or identity != products["denominator_product"]["identity"]
                or not isinstance(label := selectivity["label"], str) or not label.strip()):
            return None
        return label, numerator, denominator, identity
    except (AttributeError, KeyError, TypeError):
        return None


def matches_selectivity_ratio(cell, numerator, denominator, identity):
    text = rendered_inline_text(cell)
    num = rf"(?<![A-Za-z\d.'′’]){re.escape(numerator[:-1])}['′](?![A-Za-z\d'′’])"
    den = rf"(?<![A-Za-z\d.'′’]){re.escape(denominator)}(?![A-Za-z\d'′’]|\.\d)"
    name = re.escape(identity)
    if identity.casefold() == "gefitinib":
        name = rf"(?:{name}|게피티닙)"
    name += r"(?![A-Za-z\d])"
    named_den = rf"(?:{den}\s*\(\s*{name}\s*\)|{name}\s*\(\s*{den}\s*\)|{den}\s+{name}|{name}\s+{den}|{den}(?!\s*\())"
    reverse = rf"{den}\s*/\s*{num}"
    unordered = rf"{num}\s*/\s*\(?\s*(?:{den}|{named_den})\s*\+"
    measured = (r"(?:측정|실측|정량)\s*(?:되었|됐|하였|했)|"
                r"(?:was|were|has been|have been)\s+(?:measured|determined|quantified)|"
                rf"{num}\s*/\s*{named_den}\s*=\s*{NUMBER.pattern}")
    quotient = rf"{num}\s*/\s*{named_den}(?!\s*\+)"
    numerator_label = r"(?:분자(?:는|가)?|numerator)\s*[:=]?\s*"
    denominator_label = r"(?:분모(?:는|가)?|denominator)\s*[:=]?\s*"
    separator = r"(?:\s*[,/·]\s*|\s+)"
    labeled_ratio = (rf"{numerator_label}{num}{separator}{denominator_label}{named_den}"
                     rf"|{denominator_label}{named_den}{separator}{numerator_label}{num}")
    annotation_ratio = (rf"{numerator_label}{num}[ \t]*,[ \t]*{denominator_label}"
                        rf"(?:{den}[ \t]*·[ \t]*{name}|{named_den})")
    if (not prospective_mixture_measurement(text, rf"(?:{quotient}|{labeled_ratio})", quotient, annotation_ratio)
            or re.search(rf"{reverse}|{unordered}|{measured}|{numerator_label}{quotient}", text, re.IGNORECASE)):
        return False
    return bool(re.search(quotient, text, re.IGNORECASE) or (
        re.search(numerator_label + num, text, re.IGNORECASE)
        and re.search(denominator_label + named_den + r"(?!\s*\+)", text, re.IGNORECASE)
        and not re.search(rf"(?:{numerator_label}{den}|{denominator_label}{num})", text, re.IGNORECASE)
    ))


def enriched_display_diagnostic(root, lines):
    declarations = {}
    locations = {
        STRUCTURE_CLASS_SECTION: ("structure_class_facts", ("course_sources",)),
        CURRENT_YIELD_SECTION: ("yield_input_distinction", tuple(ENRICHED_DISPLAYS)[1:]),
    }
    for path, (section, names) in locations.items():
        payload = declared_section(root, path, section)
        fields = payload.get(section) if payload is not None else None
        if isinstance(fields, dict):
            declarations.update((name, fields[f"{name}_display"]) for name in names if f"{name}_display" in fields)
    if not declarations:
        return []
    if declarations.keys() != ENRICHED_DISPLAYS.keys():
        raise ValueError("Incomplete declared enriched display contract")
    payload = declared_section(root, ASSESSMENT_SECTION, "supplementary assessment")
    assessment = payload.get("supplementary_assessment") if payload else None
    ratio = selectivity_ratio_labels(assessment)
    if (ratio is None or assessment.get("closing_layout_contract") != ASSESSMENT_CLOSING_CONTRACT
            or assessment_closing_labels(assessment) is None):
        raise ValueError("Invalid declared enriched selectivity proposal")
    label, numerator, denominator, identity = ratio
    manifest = json.loads((root / "job-manifest.json").read_bytes())
    headings, blocks = rendered_report_blocks(lines)
    tables = [index for index, kind in blocks if kind == "table"]
    issues = []
    for name, spec in ENRICHED_DISPLAYS.items():
        declaration = declarations[name]
        prose_schema, _ = ENRICHED_PROSE_PERIOD_POLICIES.get(name, (None, ()))
        if name == "course_sources" and isinstance(declaration, dict) and declaration.get("schema") == COURSE_SOURCES_V2:
            _, heading, headers, ids = spec
            spec = (COURSE_SOURCES_V2, heading, (*headers, COURSE_ROLE_HEADER), ids)
        rows = declared_display_rows(declaration, spec, root, manifest["files"], alternate_schema=prose_schema)
        issues.extend(enriched_table_issues(lines, headings, tables, name, spec, rows, display_schema=declaration["schema"]))
    closing = [index for index in tables if tuple(table_cells(lines[index])) == ASSESSMENT_HEADERS]
    if len(closing) == 1:
        for line, cells in table_rows(lines, closing[0] + 2):
            if cells[0] == label and not matches_selectivity_ratio(cells[3], numerator, denominator, identity):
                issues.append({"display": "selectivity_ratio", "code": "ratio_mismatch", "line": line, "column": 4})
    return issues


def writer_instruction_lines(root, lines):
    path = root / "job-manifest.json"
    if not path.is_file():
        return []
    manifest = json.loads(path.read_bytes())
    sections = manifest.get("research_sections")
    if manifest.get("job_mode") == "diagnostic_only" or not isinstance(sections, list) or not sections:
        return []
    issues = set()
    for value, first_line in inline_blocks(lines):
        visible = rendered_inline_text(value)
        for match in WRITER_INSTRUCTION.finditer(visible):
            if match["claim_directive"]:
                sentence_prefix = re.split(r"[.!?;]\s+|\n", visible[:match.start()])[-1]
                if LITERATURE_STATEMENT_SUBJECT.match(sentence_prefix):
                    continue
            issues.add(first_line + visible.count("\n", 0, match.start()))
    return sorted(issues)


def invalid_ee_lines(lines):
    def plain(value):
        return value.replace("**", "").replace("`", "").replace("−", "-")

    def excessive(match):
        return any(abs(Decimal(value)) > 100 for value in match.groups() if value is not None)

    issues = {i for i, line in enumerate(lines, 1)
              if any(excessive(match) for match in EE_PERCENT.finditer(plain(line)))}
    for index in range(len(lines) - 1):
        if not separator(lines[index + 1]):
            continue
        header = table_cells(lines[index])
        columns = [column for column, cell in enumerate(header) if EE_LABEL.fullmatch(plain(cell))]
        for number, cells in table_rows(lines, index + 2):
            values = [plain(cell) for cell in cells]
            ee_columns = set(columns)
            ee_columns.update(column + 1 for column, value in enumerate(values[:-1])
                              if EE_LABEL.fullmatch(value))
            if any((match := EE_VALUE.fullmatch(values[column])) and excessive(match)
                   for column in ee_columns if column < len(values)):
                issues.add(number)
    return sorted(issues)


def unseparated_table_lines(lines):
    """Find consecutive multi-column rows that would silently render as prose."""
    issues, block = [], []
    width = 0
    in_table = False
    for number, line in enumerate([*lines, ""], 1):
        cells = table_cells(line)
        in_table = bool(line and (in_table or (cells and number < len(lines)
                                             and separator(lines[number]))))
        row = (not in_table and len(cells) >= 2 and not HEADING.match(line) and not LIST_ITEM.match(line)
               and (line.startswith("|") or line.endswith("|") or not line.endswith((".", "!", "?", "。"))))
        if block and (not row or len(cells) != width):
            if len(block) >= 2 and not any(separator(value) for _, value in block):
                issues.append(block[0][0])
            block = []
        if row:
            width = len(cells)
            block.append((number, line))
    return issues


def backtick_offsets(text):
    for match in INLINE.finditer(text):
        if match["unsupported"] == BACKTICK:
            yield match.start()
        elif match["link"]:
            # The exporter parses link labels as inline text and leaves destinations literal.
            for offset in backtick_offsets(match["label"]):
                yield match.start("label") + offset


def has_backtick(text):
    return next(backtick_offsets(text), None) is not None


def syntax_lines(text):
    """Locate common format errors alongside the exporter's first diagnostic."""
    backticks, lists, paragraph, orphan_rows, blocks = set(), [], [], [], []

    def flush_paragraph():
        if paragraph:
            starts, offset = [], 0
            for _, line in paragraph:
                starts.append(offset)
                offset += len(line) + 1
            joined = " ".join(line for _, line in paragraph)
            for position in backtick_offsets(joined):
                backticks.add(paragraph[bisect_right(starts, position) - 1][0])
            paragraph.clear()

    lines = [line.strip() for line in text.splitlines()]
    in_table = False
    for index, line in enumerate(lines):
        number = index + 1
        if not line:
            flush_paragraph()
            in_table = False
        elif in_table:
            if any(has_backtick(cell) for cell in (table_cells(line) or [line])):
                backticks.add(number)
        elif IMAGE.fullmatch(line):
            flush_paragraph()
        elif HEADING.match(line):
            flush_paragraph()
            if has_backtick(line):
                backticks.add(number)
        elif number < len(lines) and separator(lines[number]) and table_cells(line):
            flush_paragraph()
            in_table = True
            if any(has_backtick(cell) for cell in table_cells(line)):
                backticks.add(number)
        elif UNSUPPORTED_BLOCK.match(line):
            flush_paragraph()
            blocks.append(number)
            if LIST_ITEM.match(line):
                lists.append(number)
            if has_backtick(line):
                backticks.add(number)
        elif line.startswith("|"):
            flush_paragraph()
            orphan_rows.append(number)
            if any(has_backtick(cell) for cell in (table_cells(line) or [line])):
                backticks.add(number)
        else:
            paragraph.append((number, line))
    flush_paragraph()
    result = {"backticks": sorted(backticks), "lists": lists}
    if orphan_rows:
        result["orphan_table_rows"] = orphan_rows
    if blocks:
        result["unsupported_blocks"] = blocks
    references = [number for number, line in enumerate(lines, 1)
                  if any((match["unsupported"] or "").startswith("[^")
                         for match in INLINE.finditer(line))]
    if references:
        result["reference_markers"] = references
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--markdown", type=Path, required=True)
    parser.add_argument("--minimum-images", type=int, default=0,
                        help="minimum number of image placements accepted by the exporter")
    parser.add_argument("--required-image", action="append", default=[],
                        help="required image path relative to the report; repeat for each target/stage")
    parser.add_argument("--max-table-columns", type=int, default=6,
                        help="maximum columns per table for readable portrait A4 output (default: 6)")
    args = parser.parse_args(argv)
    result = {"status": "fail", "minimum_images": args.minimum_images, "image_count": None}
    text = None
    try:
        if args.minimum_images < 0:
            raise ValueError("--minimum-images must be nonnegative")
        source = args.markdown.resolve(strict=True)
        text = source.read_bytes().decode("utf-8-sig")
        if args.max_table_columns < 1:
            raise ValueError("--max-table-columns must be positive")
        lines = [line.strip() for line in text.splitlines()]
        incomplete_tables = unseparated_table_lines(lines)
        if incomplete_tables:
            result["unseparated_table_lines"] = incomplete_tables
            raise ValueError(f"Table-like rows at lines {incomplete_tables} lack a Markdown header separator. Insert a matching | --- | ... | row after each header and keep rows contiguous; otherwise the exporter renders them as prose.")
        wide_tables = [i + 1 for i in range(len(lines) - 1)
                       if separator(lines[i + 1].strip())
                       and len(table_cells(lines[i].strip())) > args.max_table_columns]
        if wide_tables:
            result["wide_table_lines"] = wide_tables
            raise ValueError(f"Tables must have at most {args.max_table_columns} columns. Split model tables, combine temperature units, and move repeated state descriptions to prose. Do not drop required values or citations.")
        coded_links = citation_lines(lines)
        if coded_links:
            result["coded_link_lines"] = coded_links
            raise ValueError("Use clickable [source title](https://...) links on the listed lines. Replace bare URLs and backticked citations. For local paths/locators, use literal text without link syntax or cite a public HTTP(S) source.")
        invalid_ee = invalid_ee_lines(lines)
        if invalid_ee:
            result["invalid_ee_lines"] = invalid_ee
            raise ValueError(f"Enantiomeric excess (ee) cannot exceed 100% in magnitude; recheck source values on lines {invalid_ee}. Do not clamp a typo to 100% or invent a replacement.")
        document = markdown_document(text, source, draft=False)
        count = len(document.inline_shapes)
        result["image_count"] = count
        facts = condition_facts(source.parent)
        if facts is not None:
            issues = condition_row_issues(text, facts)
            if issues:
                result["condition_row_issues"] = issues[:20]
                raise ValueError("Required rank-one condition rows differ from declared facts. "
                                 + " | ".join(issues[:4])
                                 + " Correct these rows and recheck for remaining issues. This checks transcription, not scientific validity.")
            layout = condition_section_diagnostic(source.parent, lines, facts)
            if layout:
                field, message, locations = layout
                result[field] = locations
                raise ValueError(message)
        missing_artifacts = missing_condition_artifact_paths(document, condition_artifact_paths(source.parent))
        if missing_artifacts:
            result["missing_condition_artifact_paths"] = missing_artifacts
            raise ValueError(
                "Required condition artifact paths are missing. Cite these exact job-relative paths in the report: "
                + " | ".join(missing_artifacts[:8])
                + (" | See missing_condition_artifact_paths for the full list." if len(missing_artifacts) > 8 else "")
            )
        missing_repositories = missing_model_repository_links(document, model_repository_urls(source.parent))
        if missing_repositories:
            result["missing_model_repository_links"] = missing_repositories
            raise ValueError(
                "Required model repository links are missing. Add clickable [model name](URL) links with these exact destinations: "
                + " | ".join(missing_repositories[:8])
                + (" | See missing_model_repository_links for the full list." if len(missing_repositories) > 8 else "")
            )
        crosswalk = literature_facts(source.parent)
        if crosswalk is not None:
            issues = literature_row_issues(lines, crosswalk)
            if issues:
                result["literature_crosswalk_issues"] = issues[:20]
                raise ValueError("Required literature crosswalk rows differ from declared facts. "
                                 + " | ".join(issues[:4])
                                 + " Use the five-column literature table and correct these rows before rechecking.")
        comparison = candidate_precedent_diagnostic(source.parent, lines)
        if comparison:
            field, message, issues = comparison
            result[field] = issues
            raise ValueError(message)
        control = physical_control_diagnostic(source.parent, lines)
        if control:
            field, message, issues = control
            result[field] = issues
            raise ValueError(message)
        measured = measured_property_diagnostic(source.parent, lines)
        if measured:
            field, message, issues = measured
            result[field] = issues
            raise ValueError(message)
        target_epi = target_epi_diagnostic(source.parent, lines)
        if target_epi:
            field, message, issues = target_epi
            result[field] = issues
            raise ValueError(message)
        current_yield = current_yield_diagnostic(source.parent, lines)
        if current_yield:
            field, message, issues = current_yield
            result[field] = issues
            raise ValueError(message)
        order_probe = order_probe_diagnostic(source.parent, lines)
        if order_probe:
            field, message, issues = order_probe
            result[field] = issues
            raise ValueError(message)
        harness = harness_facts(source.parent)
        if harness is not None:
            issues = harness_row_issues(lines, harness)
            if issues:
                result["harness_table_issues"] = issues[:20]
                raise ValueError("Required harness comparison rows differ from declared facts. "
                                 + " | ".join(issues[:4])
                                 + " Use the three-column summary and coverage tables.")
        closing = assessment_closing_diagnostic(source.parent, lines)
        if closing:
            field, message, issues = closing
            result[field] = issues
            raise ValueError(message)
        if count < args.minimum_images:
            raise ValueError(f"Found {count} images. Expected at least {args.minimum_images}.")
        if args.required_image:
            rendered = Counter(
                local_path(destination(match["path"]), source.parent, "Image")
                for line in text.splitlines()
                if (match := IMAGE.fullmatch(line.strip()))
            )
            required = [(name, local_path(name, source.parent, "Required image")) for name in args.required_image]
            missing = [name for name, path in required if rendered[path] == 0]
            if missing:
                result["missing_required_images"] = missing
                raise ValueError("Required target/stage images are missing; duplicate placements do not replace them.")
            repeated = {name: path for name, path in required if rendered[path] > 1}
            if repeated:
                declared_names = []
                for name, path in repeated.items():
                    if path.is_relative_to(source.parent):
                        try:
                            declared_names.append(safe_relative(name))
                        except ValueError:
                            pass  # The generic error covers paths unsuitable for forwarding.
                if declared_names:
                    result["duplicate_required_images"] = declared_names[:20]
                raise ValueError("Embed each required image exactly once. Remove duplicate placements.")
        leaked = writer_instruction_lines(source.parent, lines)
        if leaked:
            result["writer_instruction_lines"] = leaked[:MAX_WRITER_INSTRUCTION_LINES]
            raise ValueError(
                "Remove drafting instructions on the listed lines. State the scientific finding or limitation directly "
                "and remove internal table_cells field names."
                + (f" Showing the first {MAX_WRITER_INSTRUCTION_LINES} lines. Recheck after revising."
                   if len(leaked) > MAX_WRITER_INSTRUCTION_LINES else "")
            )
        enriched_issues = enriched_display_diagnostic(source.parent, lines)
        if enriched_issues:
            result["enriched_display_issues"] = enriched_issues
            raise ValueError(ENRICHED_DISPLAY_ERROR)
    except (OSError, ValueError) as error:
        result["error"] = str(error)
        if text is not None and result["image_count"] is None:
            locations = syntax_lines(text)
            if any(locations.values()):
                result["syntax_lines"] = locations
            if locations.get("orphan_table_rows"):
                result["table_hint"] = "Keep table header, separator and data rows contiguous. Remove blank lines inside a table; retain blank lines before and after it."
            if locations.get("unsupported_blocks"):
                result["block_hint"] = "Correct every listed unsupported block. Remove standalone horizontal rules; replace reference-style footnote definitions and calls with inline source links. Use supported headings, paragraphs, flat lists, contiguous tables and images."
            if locations.get("reference_markers"):
                result["reference_hint"] = "Replace all footnote calls with inline source links. Removing definitions alone leaves unresolved citations. Literal code and URL destinations are preserved."
    else:
        result["status"] = "pass"
    print(json.dumps(result))
    return 0 if result["status"] == "pass" else 1


if __name__ == "__main__":
    raise SystemExit(main())
