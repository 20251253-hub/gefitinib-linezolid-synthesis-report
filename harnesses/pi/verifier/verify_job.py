"""Trusted Pi report verifier. The launcher supplies the job directory as cwd."""

import argparse
from contextlib import redirect_stdout
from hashlib import sha256
from io import BytesIO, StringIO
import json
import locale
import os
from pathlib import Path
import re
import subprocess
import sys
from tempfile import TemporaryDirectory

from public.prepare_combined_solar_job import checked_path, is_device_name, source_file
from public.prepare_solar_job import PICTURE_TYPES, load_object, require, safe_relative, sha256_field
from public.verify_solar_inputs import verify


CHECKER_LINE_FIELDS = (
    "coded_link_lines", "unseparated_table_lines", "wide_table_lines", "invalid_ee_lines", "writer_instruction_lines",
)
ENRICHED_DISPLAY_FIELD = "enriched_display_issues"
ENRICHED_DISPLAY_CODE = "declared_enriched_display"
ENRICHED_DISPLAY_ERROR = "Use the declared enriched evidence display facts in the assigned tables and selectivity cell."
ENRICHED_DISPLAY_LIMIT = 20
ENRICHED_DISPLAY_ROWS = {"course_sources": 5, "current_yield_scope": 3, "uspto_control": 5, "drfp_control": 8}
ENRICHED_DISPLAY_LOCATIONS = {
    "missing_table": (), "duplicate_table": ("line",), "missing_row": ("row",),
    "duplicate_row": ("line", "row"), "unexpected_row": ("line",), "cell_mismatch": ("line", "row", "column"),
}
CHECKER_SYNTAX_FIELDS = ("backticks", "lists", "orphan_table_rows", "unsupported_blocks", "reference_markers")
CHECKER_ROW_SUMMARIES = {
    "condition_row_issues": "Required rank-one condition rows differ from declared facts. Correct the listed rows.",
    "literature_crosswalk_issues": "Required literature crosswalk rows differ from declared facts. Correct the listed rows in the five-column table.",
    "harness_table_issues": "Required harness comparison rows differ from declared facts. Correct the listed rows in the three-column tables.",
}
CHECKER_FIELD_SUMMARIES = {
    "coded_link_lines": "Use clickable [source title](https://...) links on the listed lines. Replace bare URLs and backticked citations. Use literal text for local paths and locators.",
    "unseparated_table_lines": "Insert a matching Markdown header separator at each listed table and keep its rows contiguous.",
    "wide_table_lines": "Split the listed wide tables without dropping required values or citations.",
    "invalid_ee_lines": "Enantiomeric excess cannot exceed 100% in magnitude. Recheck the source values on the listed lines.",
    "missing_required_images": "Required images are missing. Duplicate placements do not replace them.",
    "missing_condition_artifact_paths": "Required condition artifact paths are missing. Cite the listed exact job-relative paths in the report.",
    "missing_model_repository_links": "Required model repository links are missing. Add clickable [model name](URL) links with the listed exact destinations.",
    "writer_instruction_lines": "Remove drafting instructions on the listed lines. State the scientific finding or limitation directly and remove internal table_cells field names. Recheck after revising.",
    "condition_section_list_lines": "Remove standalone lists from the condition section on the listed lines. "
    "Keep both candidate tables and the capability table. Use concise prose where interpretation is needed.",
    "condition_section_layout_lines": "Keep the two rank-one tables followed by one capability table in the condition section. "
    "Cite raw artifacts in Methods. Follow the declared layout for interpretation "
    "and avoid repeating candidate or capability information.",
    "candidate_precedent_issues": "Use the declared five-column candidate–precedent table and copy its cells exactly.",
    "candidate_precedent_layout_issues": "Keep the declared candidate comparison matrix as the only content in its own subsection.",
    "assessment_closing_issues": "Finish the report with the declared four-row assessment table and one closing sentence.",
    "current_yield_row_issues": "Copy each declared current yield row exactly once. Keep execution, evidence, applicability and validated yield in their own cells.",
    "order_probe_row_issues": (
        "Copy each declared yield order-probe row exactly once from yield_input_distinction.order_probe_display. "
        "Keep original and reversed percentages in their own columns."
    ),
    "target_epi_row_issues": "Use each declared target EPI estimate row once and state the declared verification limits.",
    "physical_control_row_issues": (
        "Use each declared physical control row once in the four-column property comparison table. Preserve its values, units and source destination."
    ),
    "measured_property_row_issues": (
        "Use each declared measured target property row once in the measured property table. "
        "Copy the first two cells (target and measurement) exactly from the declared display, without translating them. "
        "Use expected_identity when listed. Preserve each row's value, form, method, conditions and source."
    ),
    "literature_chapter_layout_issues": (
        "Keep the Literature chapter to headings, the declared crosswalk, and the declared candidate comparison matrix."
    ),
}
CONDITION_LAYOUT_FIELDS = ("condition_section_list_lines", "condition_section_layout_lines")
MISSING_CROSSWALK_ROW = "Missing literature crosswalk row for "
LITERATURE_OUTCOME_ISSUE = re.compile(r"^Line [1-9][0-9]{0,5}: literature outcome cell must match ")
CHECKER_ROW_PRIORITY = {
    "literature_crosswalk_issues": re.compile("^" + re.escape(MISSING_CROSSWALK_ROW)),
    "harness_table_issues": re.compile(r"^(?:Missing harness |Line \d+(?:: (?:undeclared|duplicate) harness |, harness ))coverage\b"),
}
MAX_CHECKER_LINES = 32
MAX_CHECKER_ITEMS = 8


class RetryableWordError(RuntimeError):
    """Word is busy or the local COM export timed out."""


class MarkdownCheckError(ValueError):
    def __init__(self, result):
        super().__init__(result["error"])
        self.result = result


def digest(data):
    return sha256(data).hexdigest()


PICTURE_PATH_ERROR = "Use a job-relative PNG or JPEG path"
DECLARED_SDF_IMAGE_ERROR = "Declared SDF files are structure inputs, not images. Use the declared PNG or JPEG images."


def picture_path(value):
    name = safe_relative(value)
    require(Path(name).suffix.lower() in PICTURE_TYPES and not any(is_device_name(part) for part in name.split("/")),
            PICTURE_PATH_ERROR)
    return name


def figure_paths(root, manifest):
    files = manifest["files"]
    if manifest["format"] == "solar-report-job":
        figures = manifest.get("figure_manifest")
        require(figures == "figures/manifest.json", "Expected the single-target figure manifest")
        paths = [figures]
    else:
        targets = manifest.get("targets")
        require(isinstance(targets, dict) and len(targets) >= 2, "Expected combined job target records")
        paths = []
        for slug, target in targets.items():
            require(re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", slug) and isinstance(target, dict),
                    "Invalid combined job target")
            expected = f"targets/{slug}/figures/manifest.json"
            require(target.get("figure_manifest") == expected, "Invalid combined job figure manifest path")
            paths.append(expected)

    required = []
    for name in paths:
        require(name in files, "Figure manifest is absent from the job inventory")
        figures = load_object(source_file(root, name))
        steps, outputs, target = (figures.get(field) for field in ("steps", "outputs", "target"))
        require(isinstance(steps, list) and isinstance(outputs, dict) and "target" in figures
                and (target is None or isinstance(target, dict)), "Invalid figure manifest")
        if manifest.get("job_mode") == "diagnostic_only":
            require(target is None and not steps and not outputs, "Expected an empty diagnostic figure manifest")
        entries = steps if target is None else [target, *steps]
        for entry in entries:
            require(isinstance(entry, dict), "Invalid figure entry")
            image = picture_path(entry.get("image"))
            bundled = name.rsplit("/", 1)[0] + "/" + image
            require(image in outputs and bundled in files, "Required image is absent from the declared inventory")
            require(sha256_field(outputs[image], "Figure output") == files[bundled]["sha256"].lower(),
                    "Figure image hash does not match the job inventory")
            required.append(bundled)
    research = "report-facts/research-facts.json"
    if research in files and manifest.get("job_mode") != "diagnostic_only":
        facts = load_object(source_file(root, research))
        figures = facts.get("additional_analysis_figures", [])
        require(isinstance(figures, list), "Invalid additional-analysis figure inventory")
        for entry in figures:
            require(isinstance(entry, dict), "Invalid additional-analysis figure entry")
            image = picture_path(entry.get("image"))
            require(image in files, "Additional-analysis image is absent from the job inventory")
            required.append(image)
    return list(dict.fromkeys(required))


def checker_row_detail(field, message, *, confirmed_outcomes=()):
    if not isinstance(message, str) or not message:
        return None
    if LITERATURE_OUTCOME_ISSUE.match(message):
        return message if field == "literature_crosswalk_issues" and message in confirmed_outcomes else None
    if field == "condition_row_issues":
        if match := re.match(r"^(Line \d+): unknown condition step ", message):
            return f"{match[1]}: unknown condition step; use a declared report_step label."
        if match := re.match(r"^(Line \d+, (?:parrot|askcos) [^\r\n]+?: column [34]) has unexpected component ", message):
            return f"{match[1]} has an unexpected component; use only declared components."
        return message
    if field == "harness_table_issues":
        # The checker emits only line numbers and manifest-pinned labels/values here.
        return message if re.match(r"^(?:Line \d+(?:: (?:undeclared|duplicate) harness |, harness )|Missing harness )", message) else None
    if re.match(r"^Line \d+: literature conditions cell must match ", message):
        return message  # This distinct prefix is emitted only with pinned condition cells.
    if message.startswith(MISSING_CROSSWALK_ROW):
        return message
    # Literature mismatches can echo the report's step, locator and URL. Keep
    # the physical line and guidance, and let missing rows supply pinned values.
    if match := re.match(r"^(Line \d+), literature [^:\r\n]*: (.*)", message):
        detail = match[2]
        if detail.startswith("use a clickable "):
            return f"{match[1]}: use a clickable [원문](URL) followed by the exact locator outside the link."
        if detail.startswith("duplicate crosswalk row for "):
            return f"{match[1]}: duplicate literature crosswalk row."
        return f"{match[1]}: undeclared literature step, locator or URL combination."
    return None


CHECKER_ERROR_LOCATION = r"line [1-9][0-9]{0,5}(?:, column [1-9][0-9]{0,5})?: "
MARKDOWN_INDENTATION_ERROR = "unsupported indentation or Markdown hard line break"
MALFORMED_TABLE_ROW_ERROR = "malformed table row or missing blank line after table"
MALFORMED_TABLE_ROW_LOCATION = re.compile(r"line ([1-9][0-9]{0,5}): " + re.escape(MALFORMED_TABLE_ROW_ERROR))


def checker_error_summary(error):
    text = error if isinstance(error, str) else ""
    location = re.match(CHECKER_ERROR_LOCATION, text)
    prefix = location[0] if location else ""
    message = text[len(prefix):]
    if message.startswith(("Port could not be cast to integer value", "Port out of range", "Invalid IPv6 URL",
                           "expected an HTTP(S) link")) or message.endswith((
        "does not appear to be an IPv4 or IPv6 address", "contains invalid characters under NFKC normalization"
    )):
        return (prefix + "Invalid Markdown link URL. Use an HTTP(S) URL with a valid host and port. "
                "Wrap literal chemical strings in single backticks.")
    if message == "unsupported inline Markdown near '*'":
        return (prefix + "unsupported inline Markdown near '*'. "
                "Wrap the entire formula in single backticks or use the Unicode multiplication sign ×.")
    if message in {
        "unsupported inline Markdown near '*'. Single-asterisk emphasis is unsupported. Use a plain caption or **bold**.",
        "unsupported inline Markdown near '*'. Use the Unicode multiplication sign × or wrap the entire formula in single backticks.",
        "unsupported inline Markdown near '*'. For a literal asterisk, use single backticks.",
    }:
        return prefix + message
    if message.startswith("unsupported inline Markdown"):
        return prefix + "unsupported inline Markdown. Use supported inline syntax and single-backtick code spans."
    if message in {
        "unsupported Markdown block. Fenced code is unsupported.", "nested or indented lists are unsupported",
        MARKDOWN_INDENTATION_ERROR, MALFORMED_TABLE_ROW_ERROR,
        "table header and separator differ", "empty table has no data rows", "unsupported Markdown block or malformed table",
        "list items must each fit on one source line", "unclosed bold span", "Markdown has no report content",
    }:
        return prefix + message
    return prefix + "The public Markdown checker failed. Review the report Markdown and listed diagnostics."


def checker_failure(result, required, files, *, repository_urls=(), confirmed_outcomes=(),
                    confirmed_condition=None, confirmed_comparison=None, confirmed_malformed_table=False):
    details, truncated = {}, 0

    def clip(value, size):
        nonlocal truncated
        value = "".join(character if character.isprintable() else " " for character in value)
        raw = value.encode("utf-8")
        if len(raw) <= size:
            return value
        truncated += 1
        return raw[:size - 3].decode("utf-8", errors="ignore") + "…"

    def collect(target, key, values, project, limit, text_bytes=0):
        nonlocal truncated
        if not isinstance(values, list):
            return
        kept = []
        for value in values:
            value = project(value)
            if value is None:
                continue
            if len(kept) == limit:
                truncated += 1
            else:
                kept.append(clip(value, text_bytes) if text_bytes else value)
        if kept:
            target[key] = kept

    # The fixed field, item and UTF-8 limits leave room for JSON escaping
    # and keep the result below Pi's 24 KiB verifier stdout limit.
    def line_number(value):
        return value if type(value) is int and 1 <= value <= 512 * 1024 else None

    def repository_url(value):
        nonlocal truncated
        if not isinstance(value, str) or value not in repository_urls:
            return None
        # A shortened URL would no longer be an exact destination.
        if not value.isprintable() or len(value.encode("utf-8")) > 192:
            truncated += 1
            return None
        return value

    for key in CHECKER_LINE_FIELDS:
        collect(details, key, result.get(key), line_number, MAX_CHECKER_LINES)
    if confirmed_condition is not None:
        field, lines = confirmed_condition
        collect(details, field, lines, line_number, MAX_CHECKER_LINES)
    if confirmed_comparison:
        field, issues = confirmed_comparison
        details[field] = issues
    syntax = result.get("syntax_lines")
    if isinstance(syntax, dict):
        locations = {}
        for key in CHECKER_SYNTAX_FIELDS:
            collect(locations, key, syntax.get(key), line_number, MAX_CHECKER_LINES)
        if locations:
            details["syntax_lines"] = locations
    for key in CHECKER_ROW_SUMMARIES:
        rows = result.get(key)
        priority = CHECKER_ROW_PRIORITY.get(key)
        if priority is not None and isinstance(rows, list) and len(rows) > MAX_CHECKER_ITEMS:
            # Keep four slots per group when both groups fill the budget.
            # Either group may use the other group's unused slots.
            other, reserved = [], []
            for row in rows:
                (reserved if isinstance(row, str) and priority.match(row) else other).append(row)
            half = MAX_CHECKER_ITEMS // 2
            rows = other[:half] + reserved[:half] + other[half:] + reserved[half:]
        collect(details, key, rows, lambda value: checker_row_detail(key, value, confirmed_outcomes=confirmed_outcomes),
                MAX_CHECKER_ITEMS, 320)
    collect(details, "missing_required_images", result.get("missing_required_images"),
            lambda name: name if isinstance(name, str) and name in required else None, MAX_CHECKER_ITEMS, 192)
    collect(details, "missing_condition_artifact_paths", result.get("missing_condition_artifact_paths"),
            lambda name: name if isinstance(name, str) and name in files else None, MAX_CHECKER_ITEMS, 192)
    collect(details, "missing_model_repository_links", result.get("missing_model_repository_links"),
            repository_url, MAX_CHECKER_ITEMS)
    summaries = {**CHECKER_ROW_SUMMARIES, **CHECKER_FIELD_SUMMARIES}
    error = next((summary for key, summary in summaries.items() if key in details), None)
    diagnostic = {}
    if error is None:
        raw_error = result.get("error")
        error = checker_error_summary(raw_error)
        if isinstance(raw_error, str) and re.fullmatch(CHECKER_ERROR_LOCATION + MARKDOWN_INDENTATION_ERROR, raw_error):
            diagnostic["checker_code"] = "markdown_indentation_or_hard_line_break"
        elif confirmed_malformed_table and not details and not truncated:
            diagnostic["checker_code"] = "markdown_malformed_table_row"
    # Count only entries omitted or shortened here. The checker may already
    # have capped the diagnostics it produced.
    return {"status": "fail", "error": clip(error, 1200), "checker_details": details,
            "checker_details_truncated_count": truncated, **diagnostic}


def declared_sdf_images(export_report, text, destinations, root, files):
    if any("![" in line and not export_report.IMAGE.fullmatch(line.strip()) for line in text.splitlines()):
        return []
    invalid = []
    try:
        for destination in destinations:
            name = safe_relative(destination)
            if name not in files or any(is_device_name(part) for part in name.split("/")):
                return []
            if Path(name).suffix.lower() in PICTURE_TYPES:
                continue
            if Path(name).suffix.lower() != ".sdf" or len(name.encode("utf-8")) > 192 or len(invalid) >= 8:
                return []
            pin = files[name]
            source = source_file(root, name)
            if source.stat().st_size != pin["bytes"] or digest(source.read_bytes()) != pin["sha256"]:
                return []
            invalid.append(name)
    except (OSError, ValueError, KeyError, TypeError):
        return []
    return invalid


def valid_enriched_display_issue(issue):
    if not isinstance(issue, dict) or not isinstance(issue.get("display"), str) or not isinstance(issue.get("code"), str):
        return False
    display, code = issue["display"], issue["code"]
    row_cap = ENRICHED_DISPLAY_ROWS.get(display)
    if display == "selectivity_ratio":
        fields = ("line", "column") if code == "ratio_mismatch" else None
        columns = (4,)
    else:
        fields = ENRICHED_DISPLAY_LOCATIONS.get(code) if row_cap is not None else None
        columns = (2, 3, 4) if display == "course_sources" else (2,)
    return (fields is not None and set(issue) == {"display", "code", *fields}
            and all(type(issue[key]) is int for key in fields)
            and ("line" not in issue or 1 <= issue["line"] <= 512 * 1024)
            and ("row" not in issue or 1 <= issue["row"] <= row_cap)
            and ("column" not in issue or issue["column"] in columns))


def enriched_display_failure(check_report, export_report, result, report, text, image_hashes,
                             report_sha256, manifest_sha256):
    issues = result.get(ENRICHED_DISPLAY_FIELD)
    if (result.get("status") != "fail" or result.get("error") != ENRICHED_DISPLAY_ERROR
            or result.keys() - {"status", "error", "image_count", "minimum_images", ENRICHED_DISPLAY_FIELD}
            or not isinstance(issues, list) or not issues or not all(map(valid_enriched_display_issue, issues))
            or not report_sha256 or not manifest_sha256):
        return None
    try:
        lines = [line.strip() for line in text.splitlines()]
        recomputed = check_report.enriched_display_diagnostic(report.parent, lines)
        if json.dumps(recomputed, sort_keys=True) != json.dumps(issues, sort_keys=True):
            return None
        export_report.markdown_document(text, report, draft=False, image_hashes=image_hashes)
        if (digest(report.read_bytes()) != report_sha256
                or digest(source_file(report.parent, "job-manifest.json").read_bytes()) != manifest_sha256):
            return None
    except (AttributeError, OSError, ValueError, KeyError, TypeError, IndexError):
        return None  # Only a verified current declaration and renderable report can authorize repair.
    return {
        "status": "fail", "error": ENRICHED_DISPLAY_ERROR, "checker_code": ENRICHED_DISPLAY_CODE,
        "checker_details": {ENRICHED_DISPLAY_FIELD: issues[:ENRICHED_DISPLAY_LIMIT]},
        "checker_details_truncated_count": max(0, len(issues) - ENRICHED_DISPLAY_LIMIT),
        "report_sha256": report_sha256, "job_manifest_sha256": manifest_sha256,
    }


def check_markdown(report, text, files, required, *, diagnostic, report_sha256=None, manifest_sha256=None):
    from public import check_report, export_report

    image_hashes = {}
    destinations = export_report.report_image_paths(text)
    for destination in destinations:
        require(not diagnostic, "Diagnostic reports may not place images")
        try:
            name = picture_path(destination)
        except ValueError as error:
            if str(error) == PICTURE_PATH_ERROR and report_sha256 and manifest_sha256:
                paths = declared_sdf_images(export_report, text, destinations, report.parent, files)
                if (paths and digest(report.read_bytes()) == report_sha256
                        and digest(source_file(report.parent, "job-manifest.json").read_bytes()) == manifest_sha256):
                    raise MarkdownCheckError({
                        "status": "fail", "error": DECLARED_SDF_IMAGE_ERROR,
                        "checker_code": "declared_sdf_as_markdown_image",
                        "checker_details": {"declared_sdf_image_paths": paths}, "checker_details_truncated_count": 0,
                        "report_sha256": report_sha256, "job_manifest_sha256": manifest_sha256,
                    }) from error
            raise
        require(name in files, "Markdown image is absent from the job inventory")
        image_hashes[name] = sha256_field(files[name]["sha256"], name)

    args = ["--markdown", str(report)]
    for name in required:
        args.extend(["--required-image", name])
    stdout = StringIO()
    with redirect_stdout(stdout):
        code = check_report.main(args)
    result = json.loads(stdout.getvalue())
    if code != 0 or result.get("status") != "pass":
        if (ENRICHED_DISPLAY_FIELD in result or result.get("error") == ENRICHED_DISPLAY_ERROR
                or result.get("checker_code") == ENRICHED_DISPLAY_CODE):
            confirmed = (None if diagnostic or code != 1 else enriched_display_failure(
                check_report, export_report, result, report, text, image_hashes, report_sha256, manifest_sha256))
            # An unconfirmed attestation cannot fall through to a different repair family.
            raise MarkdownCheckError(confirmed or checker_failure({}, required, files))
        repository_urls = set()
        if isinstance(result.get("missing_model_repository_links"), list):
            try:
                repository_urls = set(check_report.model_repository_urls(report.parent))
            except (OSError, ValueError):
                pass  # Without a verified allowlist, report the failure without exposing the destinations.
        confirmed_outcomes = set()
        rows = result.get("literature_crosswalk_issues")
        if isinstance(rows, list) and any(isinstance(row, str) and LITERATURE_OUTCOME_ISSUE.match(row) for row in rows):
            try:
                crosswalk = check_report.literature_facts(report.parent)
                if crosswalk is not None:
                    # The line, source identity and mismatch must all agree with the pinned crosswalk.
                    confirmed_outcomes = {
                        issue for issue in check_report.literature_row_issues(text.splitlines(), crosswalk)
                        if LITERATURE_OUTCOME_ISSUE.match(issue)
                    }
            except (OSError, ValueError, IndexError):
                pass  # A missing or malformed source or table cannot authorize an outcome hint.
        confirmed_condition = None
        field = next((name for name in CONDITION_LAYOUT_FIELDS if name in result), None)
        reported_lines = result.get(field)
        if (not diagnostic and code == 1 and result.get("status") == "fail"
                and field is not None and not all(name in result for name in CONDITION_LAYOUT_FIELDS)
                and isinstance(reported_lines, list) and 0 < len(reported_lines) <= MAX_CHECKER_LINES
                and all(type(line) is int and 1 <= line <= 512 * 1024 for line in reported_lines)
                and result.get("error") == CHECKER_FIELD_SUMMARIES[field]):
            try:
                facts = check_report.condition_facts(report.parent)
                if facts is not None and not check_report.condition_row_issues(text, facts):
                    lines = [line.strip() for line in text.splitlines()]
                    expected = check_report.condition_section_diagnostic(report.parent, lines, facts)
                    if expected == (field, result["error"], reported_lines):
                        export_report.markdown_document(text, report, draft=False, image_hashes=image_hashes)
                        confirmed_condition = (field, reported_lines)
            except (OSError, ValueError, KeyError, TypeError, IndexError):
                pass  # Unverified facts or unrenderable Markdown cannot authorize a layout hint.
        confirmed_comparison = None
        comparison_fields = ("candidate_precedent_issues", "candidate_precedent_layout_issues",
                             "literature_chapter_layout_issues", "physical_control_row_issues",
                             "measured_property_row_issues", "current_yield_row_issues", "order_probe_row_issues",
                             "target_epi_row_issues", "assessment_closing_issues")
        reported_fields = [name for name in comparison_fields if name in result]
        if not diagnostic and code == 1 and result.get("status") == "fail" and len(reported_fields) == 1:
            field = reported_fields[0]
            reported = result[field]
            message = CHECKER_FIELD_SUMMARIES[field]
            if field == "physical_control_row_issues":
                diagnose = check_report.physical_control_diagnostic
                limit = check_report.MAX_PHYSICAL_CONTROL_ISSUES
            elif field == "measured_property_row_issues":
                diagnose = check_report.measured_property_diagnostic
                limit = check_report.MAX_MEASURED_PROPERTY_ISSUES
            elif field == "current_yield_row_issues":
                diagnose = check_report.current_yield_diagnostic
                limit = check_report.MAX_CURRENT_YIELD_ISSUES
            elif field == "order_probe_row_issues":
                diagnose = check_report.order_probe_diagnostic
                limit = check_report.MAX_ORDER_PROBE_ISSUES
            elif field == "target_epi_row_issues":
                diagnose = check_report.target_epi_diagnostic
                limit = check_report.MAX_TARGET_EPI_ISSUES
            elif field == "assessment_closing_issues":
                diagnose = check_report.assessment_closing_diagnostic
                limit = check_report.MAX_ASSESSMENT_CLOSING_ISSUES
            else:
                diagnose = check_report.candidate_precedent_diagnostic
                limit = check_report.MAX_CANDIDATE_PRECEDENT_ISSUES
            if (result.get("error") == message and isinstance(reported, list) and 0 < len(reported) <= limit):
                try:
                    lines = [line.strip() for line in text.splitlines()]
                    expected = diagnose(report.parent, lines)
                    if (expected and expected[:2] == (field, message)
                            and json.dumps(expected[2], sort_keys=True) == json.dumps(reported, sort_keys=True)
                            and all("line" not in issue or 1 <= issue["line"] <= 512 * 1024 for issue in expected[2])):
                        export_report.markdown_document(text, report, draft=False, image_hashes=image_hashes)
                        confirmed_comparison = (field, expected[2])
                except (OSError, ValueError, KeyError, TypeError, IndexError):
                    pass  # Only current renderable content and verified inputs can authorize this diagnostic.
        if "order_probe_row_issues" in result and (confirmed_comparison is None or result.keys() - {
            "status", "error", "image_count", "minimum_images", "order_probe_row_issues",
        }):
            # A rejected order-probe attestation cannot fall through to another repair type.
            raise MarkdownCheckError(checker_failure({}, required, files))
        confirmed_malformed_table = False
        raw_error = result.get("error")
        location = MALFORMED_TABLE_ROW_LOCATION.fullmatch(raw_error) if isinstance(raw_error, str) else None
        if code == 1 and result.get("status") == "fail" and location and int(location[1]) <= 512 * 1024:
            try:
                export_report.markdown_document(text, report, draft=False, image_hashes=image_hashes)
            except (OSError, ValueError, KeyError, TypeError, IndexError) as error:
                confirmed_malformed_table = isinstance(error, export_report.ExportError) and str(error) == raw_error
        raise MarkdownCheckError(checker_failure(result, required, files, repository_urls=repository_urls,
                                                 confirmed_outcomes=confirmed_outcomes,
                                                 confirmed_condition=confirmed_condition,
                                                 confirmed_comparison=confirmed_comparison,
                                                 confirmed_malformed_table=confirmed_malformed_table))
    return result["image_count"], image_hashes


def owned_word_pid(stdout):
    match = re.search(rb"(?m)^OwnedWordPid=([0-9]+)\r?$", stdout or b"")
    return int(match[1]) if match else None


def word_pdf(docx, pdf, profile):
    system = Path(os.environ["SystemRoot"])
    powershell = system / "System32/WindowsPowerShell/v1.0/powershell.exe"
    command = [str(powershell), "-NoProfile", "-NonInteractive", "-STA"]
    keys = ("SystemRoot", "WINDIR", "Path", "TEMP", "TMP")
    env = {key: os.environ[key] for key in keys if key in os.environ}
    for key, path in zip(("USERPROFILE", "APPDATA", "LOCALAPPDATA"), profile):
        directory = Path(path)
        require(directory.is_absolute() and directory.is_dir(), f"Expected a local Office {key} directory")
        env[key] = str(directory)
    env["PSModuleAnalysisCachePath"] = str(docx.parent / "ModuleAnalysisCache")
    options = {"stdin": subprocess.DEVNULL, "capture_output": True, "creationflags": subprocess.CREATE_NO_WINDOW,
               "cwd": docx.parent, "env": env}
    script = Path(__file__).resolve().with_name("export_temporary_pdf.ps1")
    try:
        exported = subprocess.run([*command, "-File", str(script), "-Docx", str(docx), "-Pdf", str(pdf)],
                                  timeout=85, **options)
    except subprocess.TimeoutExpired as error:
        pid = owned_word_pid(error.stdout)
        owner = f" Recorded owned Word PID {pid}." if pid else ""
        raise RetryableWordError("Word COM export timed out." + owner + " Retry when Word is available.") from error
    if exported.returncode != 0:
        lines = exported.stderr.decode(locale.getencoding(), errors="replace").strip().splitlines()
        detail = lines[0][:600] if lines else ""
        if exported.returncode == 75:
            raise RetryableWordError((detail or "Word is unavailable.") + " Retry when Word is available.")
        pid = owned_word_pid(exported.stdout)
        owner = f" Recorded owned Word PID {pid}." if pid else ""
        raise ValueError("Word COM export failed" + (f". {detail}" if detail else ".") + owner)
    pid = owned_word_pid(exported.stdout)
    require(pid is not None, "Word export lacks its owned process record")
    return pid


def check_report_file(root, manifest, manifest_hash, profile):
    from public import export_report
    from pypdf import PdfReader
    from pypdf.errors import PdfReadError

    report = source_file(root, "report.md")
    original = report.read_bytes()
    try:
        text = original.decode("utf-8-sig")
        required = figure_paths(root, manifest)
        images, image_hashes = check_markdown(report, text, manifest["files"], required,
                                              diagnostic=manifest.get("job_mode") == "diagnostic_only",
                                              report_sha256=digest(original), manifest_sha256=manifest_hash)
        temp = checked_path(Path(os.environ["TEMP"])).resolve(strict=True)
        require(not temp.is_relative_to(root), "Verifier TEMP must be outside the job directory")
        with TemporaryDirectory(prefix="pi-report-check-", dir=temp) as folder:
            docx, pdf = Path(folder) / "check.docx", Path(folder) / "check.pdf"
            export_report.markdown_document(text, report, draft=False, image_hashes=image_hashes).save(docx)
            docx_hash = digest(docx.read_bytes())
            word_pid = word_pdf(docx, pdf, profile)
            require(digest(docx.read_bytes()) == docx_hash, "Word changed the temporary DOCX")
            pdf_bytes = pdf.read_bytes()
            pages = len(PdfReader(BytesIO(pdf_bytes)).pages)
            limit = export_report.MAX_PAGES
            require(pages >= 1, f"PDF has {pages} pages. The limit is {limit}.")
            if pages > limit:
                require(digest(source_file(root, "job-manifest.json").read_bytes()) == manifest_hash,
                        "Job manifest changed during verification")
                return {
                    "status": "fail", "checker_code": "pdf_page_limit_exceeded",
                    "error": f"PDF has {pages} pages. The limit is {limit}.",
                    "pdf_pages": pages, "max_pdf_pages": limit, "report_sha256": digest(original),
                    "docx_sha256": docx_hash, "pdf_sha256": digest(pdf_bytes),
                }
            return {
                "status": "pass", "report_sha256": digest(original), "required_images": len(required),
                "image_count": images, "image_sha256": image_hashes,
                "pdf_pages": pages, "max_pdf_pages": limit,
                "docx_sha256": docx_hash, "pdf_sha256": digest(pdf_bytes), "word_pid": word_pid,
            }
    except PdfReadError as error:
        raise ValueError("Word COM output could not be read as a PDF") from error
    finally:
        require(source_file(root, "report.md").read_bytes() == original, "report.md changed during verification")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("verify", "check"))
    parser.add_argument("--word-profile", nargs=3, metavar=("USERPROFILE", "APPDATA", "LOCALAPPDATA"))
    args = parser.parse_args()
    try:
        require(sys.flags.isolated and sys.dont_write_bytecode and sys.flags.utf8_mode,
                "Use the reviewed Python -I -B -X utf8 launcher")
        require((args.action == "check") == (args.word_profile is not None),
                "Pass the reviewed Office profile paths with check only")
        root = Path.cwd()
        require(not Path(__file__).resolve().is_relative_to(root), "Use a separate prepared job as cwd")
        manifest_path = source_file(root, "job-manifest.json")
        manifest_hash = digest(manifest_path.read_bytes())
        inputs = verify(root)
        require(digest(manifest_path.read_bytes()) == manifest_hash, "Job manifest changed during input verification")
        result = inputs if args.action == "verify" else check_report_file(root, load_object(manifest_path), manifest_hash, args.word_profile)
    except RetryableWordError as error:
        print(json.dumps({"status": "retryable", "error": str(error)}))
        return 75
    except MarkdownCheckError as error:
        print(json.dumps(error.result, ensure_ascii=False))
        return 1
    except (KeyError, OSError, ValueError, RuntimeError) as error:
        print(json.dumps({"status": "fail", "error": str(error)[:1200]}))
        return 1
    print(json.dumps({**result, "job_manifest_sha256": manifest_hash}))
    return 1 if result["status"] == "fail" else 0


if __name__ == "__main__":
    sys.exit(main())
