"""Prepare a local, hash-checked input bundle for a separate Solar run."""

import argparse
import csv
import hashlib
import io
import json
import math
import os
from pathlib import Path
import posixpath
import re
import stat
import sys
from tempfile import TemporaryDirectory
from urllib.parse import quote, unquote

if __package__:
    from .condition_display import askcos_report_display
    from .validate_evidence import validate_bundle
else:
    from condition_display import askcos_report_display
    from validate_evidence import validate_bundle


SKILL = "skills/synthesis-report/SKILL.md"
CONTEXT = "context/solar-context.json"
EVIDENCE = "context/evidence.json"
FIGURES = "figures/manifest.json"
EXPORT_GUIDE = "references/report-export.md"
MAINTAINER_REFERENCES = {"references/reproduction-status.md"}
PICTURE_TYPES = {".png", ".jpg", ".jpeg"}
RESEARCH_TYPES = PICTURE_TYPES | {".json", ".jsonl", ".csv", ".tsv", ".txt", ".log", ".out", ".sdf", ".mol"}
MAX_LINK_BYTES = 2 * 1024 * 1024
MAX_LINK_TOTAL = 20 * 1024 * 1024
RESEARCH_LINK = re.compile(
    r"^ {0,3}(?P<fence>`{3,}|~{3,})[^\r\n]*\r?\n.*?(?:^ {0,3}(?P=fence)[ \t]*\r?$|\Z)"
    r"|(?P<ticks>`+)[^\r\n]*?(?P=ticks)"
    r"|(?<!\\)(?:\]\([ \t]*|^[ \t]{0,3}\[(?!\^)[^\]\r\n]+\]:[ \t]*)"
    r"(?P<url><[^<>\r\n]+>|(?:[^\s<>()]+|\([^\s<>()]*\))+)"
    r"(?=[ \t\r\n)]|$)"
    r"""|<[a-zA-Z][^<>\r\n]*?\b(?:href|src)\s*=\s*(?P<quote>["'])(?P<html_url>[^<>\r\n]+?)(?P=quote)""",
    re.MULTILINE | re.DOTALL,
)


def require(condition, message):
    if not condition:
        raise ValueError(message)


def safe_relative(name):
    require(isinstance(name, str) and bool(name), "Expected a nonempty relative path")
    parts = name.split("/")
    require(all(part and part not in (".", "..") and not part.endswith((".", " "))
                and not re.search(r'[\\:<>|"*?\x00-\x1f\x7f]', part) for part in parts),
            f"Unsafe relative path: {name!r}")
    return name


def local_file(root, name):
    path = root / safe_relative(name)
    resolved = path.resolve(strict=True)
    require(resolved.is_relative_to(root) and resolved.is_file(), f"File escapes its input directory or is not a file: {name}")
    return resolved


def sha256_field(value, label):
    require(isinstance(value, str) and re.fullmatch(r"[0-9a-fA-F]{64}", value), f"{label}: invalid SHA-256")
    return value.lower()


def object_fields(pairs):
    fields = {}
    for key, value in pairs:
        require(key not in fields, f"Duplicate JSON field: {key!r}")
        fields[key] = value
    return fields


def load_object(path):
    value = json.loads(path.read_bytes(), object_pairs_hook=object_fields)
    require(isinstance(value, dict), f"{path.name}: expected a JSON object")
    return value


class Snapshot:
    def __init__(self, root):
        self.root = root
        self.files = {}
        self.names = set()

    def destination(self, name):
        name = safe_relative(name)
        key = name.casefold()
        require(key not in self.names, f"Duplicate bundle path: {name}")
        self.names.add(key)
        destination = self.root / name
        destination.parent.mkdir(parents=True, exist_ok=True)
        return destination

    def write(self, name, data):
        with self.destination(name).open("xb") as stream:
            stream.write(data)
        self.files[name] = {"sha256": hashlib.sha256(data).hexdigest(), "bytes": len(data)}

    def copy(self, source, name, *, expected_hash=None, expected_size=None):
        destination = self.destination(name)
        digest = hashlib.sha256()
        size = 0
        with source.open("rb") as original, destination.open("xb") as copy:
            for block in iter(lambda: original.read(1024 * 1024), b""):
                copy.write(block)
                digest.update(block)
                size += len(block)
        measured = digest.hexdigest()
        require(expected_hash is None or measured == expected_hash, f"{name}: SHA-256 mismatch")
        require(expected_size is None or size == expected_size, f"{name}: byte count mismatch")
        self.files[name] = {"sha256": measured, "bytes": size}
        return destination


def copy_context(snapshot, source):
    path = snapshot.copy(source, CONTEXT)
    context = load_object(path)
    require(context.get("format") == "solar-report-context" and type(context.get("schema_version")) is int
            and context["schema_version"] == 1, "Expected generic solar-report-context version 1")
    require(context.get("errors") == [], "Context has rejected evidence or is missing its errors record")
    raw = context.get("raw_artifacts")
    require(isinstance(raw, dict), "Context is missing its raw artifact inventory")
    for group in raw.values():
        require(isinstance(group, dict), "Invalid context raw artifact group")
        for artifact in group.values():
            require(isinstance(artifact, dict), "Invalid context raw artifact record")
            name = safe_relative(artifact.get("source"))
            require(name.startswith("raw/"), f"Context artifact must be below raw/: {name}")
            size = artifact.get("bytes")
            require(type(size) is int and size >= 0, f"{name}: invalid byte count")
            digest = sha256_field(artifact.get("sha256"), name)
            snapshot.copy(local_file(source.parent, name), "context/" + name,
                          expected_hash=digest, expected_size=size)
    return context


def copy_evidence(snapshot, source, context):
    declaration = context.get("evidence_bundle")
    require(isinstance(declaration, dict), "Context is missing its evidence_bundle declaration. Rebuild the context.")
    target = context.get("target")
    validated = target.get("validated") if isinstance(target, dict) else None
    smiles = validated.get("canonical_isomeric_smiles") if isinstance(validated, dict) else None
    if declaration.get("status") == "unavailable":
        require(validated is None and context.get("selected_route") is None and declaration.get("path") is None,
                "Validated-target jobs require validated evidence")
        return None

    require(declaration.get("status") == "validated" and declaration.get("path") == "evidence.json"
            and isinstance(smiles, str) and bool(smiles.strip()),
            "Expected validated evidence.json for the context's validated target")
    path = snapshot.copy(local_file(source.parent, "evidence.json"), EVIDENCE)
    evidence = load_object(path)
    runs = evidence.get("runs")
    require(isinstance(runs, list), "evidence.json: expected a list of runs")
    for run in runs:
        require(isinstance(run, dict), "evidence.json: invalid run record")
        if run.get("source") is None:
            continue
        name = safe_relative(run["source"])
        require(name.startswith("raw/"), f"Evidence source must be below raw/: {name}")
        destination = "context/" + name
        digest = sha256_field(run.get("sha256"), name)
        if destination in snapshot.files:
            require(snapshot.files[destination]["sha256"] == digest, f"{name}: evidence SHA-256 mismatch")
        else:
            snapshot.copy(local_file(source.parent, name), destination, expected_hash=digest)
    validate_bundle(path)
    require(evidence["target"]["smiles"] == smiles, "Evidence target does not match context")
    context_steps = (context["selected_route"] or {}).get("steps", [])
    fields = ("step_id", "reactants", "product")
    require([tuple(step.get(field) for field in fields) for step in context_steps]
            == [tuple(step[field] for field in fields) for step in evidence["steps"]],
            "Evidence reaction steps do not match context")
    return EVIDENCE


def step_layout(owner, steps):
    require(isinstance(steps, list), f"{owner}: expected a list of steps")
    layout = []
    seen = set()
    for index, step in enumerate(steps, 1):
        require(isinstance(step, dict), f"{owner}: invalid step record")
        key = step.get("step_id")
        dependencies = step.get("depends_on")
        require(isinstance(key, str) and bool(key.strip()) and key not in seen,
                f"{owner}: missing or duplicate step ID")
        require(type(step.get("forward_order")) is int and step["forward_order"] == index
                and isinstance(dependencies, list)
                and all(isinstance(dep, str) and dep in seen for dep in dependencies),
                f"{owner}: invalid forward order or dependencies for {key}")
        seen.add(key)
        layout.append((key, dependencies))
    return layout


def copy_figures(snapshot, source, context):
    path = snapshot.copy(local_file(source, "manifest.json"), FIGURES)
    manifest = load_object(path)
    context_hash = sha256_field(manifest.get("context_sha256"), "Figure manifest context_sha256")
    require(context_hash == snapshot.files[CONTEXT]["sha256"], "Figure manifest context SHA-256 mismatch")
    outputs = manifest.get("outputs")
    require(isinstance(outputs, dict), "Figure manifest is missing its outputs inventory")
    selected = context.get("selected_route")
    require("selected_route" in context and (selected is None or isinstance(selected, dict)),
            "Invalid context selected_route")
    steps = manifest.get("steps")
    context_steps = [] if selected is None else selected.get("steps")
    require(step_layout("Figure manifest", steps) == step_layout("Context", context_steps),
            "Figure steps do not match context step IDs and dependencies")
    for step in steps:
        image = safe_relative(step.get("image"))
        require(image in outputs and Path(image).suffix.lower() in PICTURE_TYPES,
                f"Missing declared PNG or JPEG for step {step['step_id']}")
    original_target = context.get("target")
    validated = original_target.get("validated") if isinstance(original_target, dict) else None
    target = manifest.get("target")
    has_validated_target = isinstance(validated, dict) and bool(validated.get("canonical_isomeric_smiles"))
    require("target" in manifest and (isinstance(target, dict) if has_validated_target else target is None),
            "Figure target does not match the validated context target")
    if has_validated_target:
        key = validated.get("inchi_key")
        require(not key or key == target.get("inchikey"), "Figure target InChIKey does not match context")
        image = safe_relative(target.get("image"))
        structure = safe_relative(target.get("sdf"))
        require(image in outputs and Path(image).suffix.lower() in PICTURE_TYPES
                and structure in outputs and Path(structure).suffix.lower() == ".sdf",
                "Missing declared target image or SDF")
    for name, digest in outputs.items():
        snapshot.copy(local_file(source, name), "figures/" + name, expected_hash=sha256_field(digest, name))
    return manifest


def copy_skill(snapshot, source):
    require(source.parts[-3:] == tuple(SKILL.split("/")), f"--skill must point to the canonical {SKILL}")
    project = source.parents[2].resolve(strict=True)
    path = snapshot.copy(local_file(project, SKILL), SKILL)
    reference_directory = (project / "references").resolve(strict=True)
    require(reference_directory.is_relative_to(project), "Skill references directory escapes the project")
    skill_text = path.read_text(encoding="utf-8")
    required = set(re.findall(r"\.\./\.\./(references/[\w.-]+\.(?:md|json|txt))(?![\w.-])",
                              skill_text))
    required.add(EXPORT_GUIDE)
    require(not any(name.casefold() in skill_text.replace("\\", "/").casefold()
                    for name in MAINTAINER_REFERENCES),
            "Maintainer-only references cannot be fresh writer inputs")
    references = {file.relative_to(project).as_posix() for file in
                  (project / "references").iterdir()
                  if file.suffix.lower() in {".md", ".json", ".txt"} and file.is_file()}
    require(required <= references, "Missing canonical skill references: " + ", ".join(sorted(required - references)))
    for name in sorted(references - MAINTAINER_REFERENCES):
        snapshot.copy(local_file(project, name), name)


class ResearchSnapshot:
    def __init__(self, snapshot, references, root):
        self.snapshot = snapshot
        self.root = root.resolve(strict=True) if root is not None else None
        require(self.root is None or self.root.is_dir(), "--reference-root must be a directory")
        self.notes = [(source.resolve(strict=True), f"research/{index:03d}/{safe_relative(source.name)}")
                      for index, source in enumerate(references, 1)]
        self.supplied = dict(reversed(self.notes))
        self.linked = {}
        self.total_bytes = 0

    def target(self, note, url):
        if self.root is None:
            return None, "reference_root_not_supplied"
        if not note.is_relative_to(self.root):
            return None, "note_outside_reference_root"
        if "?" in url:
            return None, "unsupported_local_query"
        try:
            decoded = unquote(url, errors="strict")
        except UnicodeError:
            return None, "invalid_url_encoding"
        if decoded.startswith("/") or re.search(r'[\\:<>|"*?\x00-\x1f\x7f]', decoded):
            return None, "unsupported_local_path"
        candidate = Path(os.path.abspath(note.parent / decoded))
        if not candidate.is_relative_to(self.root):
            return None, "outside_reference_root"
        parts = candidate.relative_to(self.root).parts
        if {"models", "checkpoints", "weights"} & {part.lower() for part in parts}:
            return None, "excluded_model_path"
        try:
            current = self.root
            for part in parts:
                current = current / part
                metadata = current.lstat()
                if stat.S_ISLNK(metadata.st_mode) or (
                    getattr(metadata, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
                ):
                    return None, "symlink_or_reparse_point"
            if not parts or not stat.S_ISREG(metadata.st_mode):
                return None, "not_a_file"
        except OSError:
            return None, "missing_or_unreadable_file"
        if candidate.suffix.lower() == ".md":
            return (self.supplied[candidate], None) if candidate in self.supplied else (None, "markdown_not_supplied")
        if candidate.suffix.lower() not in RESEARCH_TYPES:
            return None, "unsupported_file_type"
        if candidate in self.linked:
            return self.linked[candidate], None
        try:
            filename = safe_relative(candidate.name)
        except ValueError:
            return None, "unsupported_local_path"

        try:
            size = metadata.st_size
            remaining = MAX_LINK_TOTAL - self.total_bytes
            if size > MAX_LINK_BYTES:
                return None, "file_size_limit"
            if size > remaining:
                return None, "total_size_limit"
            with candidate.open("rb") as stream:
                data = stream.read(min(MAX_LINK_BYTES, remaining) + 1)
        except OSError:
            return None, "missing_or_unreadable_file"
        if len(data) > MAX_LINK_BYTES:
            return None, "file_size_limit"
        if len(data) > remaining:
            return None, "total_size_limit"
        destination = f"research/linked/{len(self.linked) + 1:03d}/{filename}"
        self.snapshot.write(destination, data)
        self.linked[candidate] = destination
        self.total_bytes += len(data)
        return destination, None

    def rewrite(self, text, source, destination, links):
        def replace(match):
            token = match["url"] or match["html_url"]
            if token is None:
                return match[0]
            angled = token.startswith("<")
            url = token[1:-1] if angled else token
            if url.startswith(("#", "//")) or (
                re.match(r"[a-zA-Z][a-zA-Z0-9+.-]+:", url) and not url.lower().startswith("file:")
            ):
                return match[0]
            local, separator, fragment = url.partition("#")
            if match["html_url"] is not None:
                links.setdefault(("html", url), {"original_url": url, "status": "unresolved",
                                                 "reason": "unsupported_html_link"})
                return match[0]
            if url not in links:
                target, reason = self.target(source, local)
                if reason:
                    links[url] = {"original_url": url, "status": "unresolved", "reason": reason}
                else:
                    relative = posixpath.relpath(target, posixpath.dirname(destination))
                    links[url] = {"original_url": url, "status": "resolved", "bundle_path": target,
                                  "rewritten_url": quote(relative, safe="/") + separator + fragment}
            entry = links[url]
            if entry["status"] != "resolved":
                return match[0]
            new_url = entry["rewritten_url"]
            return match[0][:match.start("url") - match.start()] + (f"<{new_url}>" if angled else new_url)

        return RESEARCH_LINK.sub(replace, text)

    def copy(self):
        records = []
        for source, name in self.notes:
            links = {}
            if source.suffix.lower() == ".md":
                original = source.read_bytes()
                data = original
                try:
                    text = original.decode("utf-8")
                except UnicodeDecodeError:
                    links[None] = {"status": "unresolved", "reason": "unsupported_markdown_encoding"}
                else:
                    data = self.rewrite(text, source, name, links).encode("utf-8")
                self.snapshot.write(name, data)
                fingerprint = {"sha256": hashlib.sha256(original).hexdigest(), "bytes": len(original)}
            else:
                self.snapshot.copy(source, name)
                fingerprint = self.snapshot.files[name]
            records.append({
                "bundle_path": name,
                "source": source.relative_to(self.root).as_posix()
                if self.root is not None and source.is_relative_to(self.root) else None,
                "original": fingerprint, "bundled": self.snapshot.files[name],
                "rewritten": fingerprint != self.snapshot.files[name], "links": list(links.values()),
            })
        return records


def diagnostic_cell(value):
    if value is None:
        return "미기록"
    if type(value) in (bool, int, float):
        return json.dumps(value, ensure_ascii=True)
    if not isinstance(value, str):
        return "원문 확인"
    if not value:
        return '""'
    if re.search(r"[|\x00-\x1f\x60\x7f-\x9f\u2028\u2029]", value):
        value = json.dumps(value, ensure_ascii=True).replace("|", r"\u007c").replace(chr(96), r"\u0060")
    return chr(96) + value + chr(96)


def diagnostic_search_stats(snapshot, context):
    route_files = context["raw_artifacts"].get("route", {})
    stats = route_files.get("search-stats.json")
    result = route_files.get("result.json")
    if stats is None or result is None:
        return None
    stats_path = "context/" + stats["source"]
    try:
        run_result = load_object(snapshot.root / ("context/" + result["source"]))
        artifacts = run_result.get("artifacts")
        declared = artifacts.get("search-stats.json") if isinstance(artifacts, dict) else None
        fingerprint = snapshot.files[stats_path]
        if (not isinstance(declared, dict) or declared.get("sha256") != fingerprint["sha256"]
                or declared.get("bytes", fingerprint["bytes"]) != fingerprint["bytes"]):
            return None
        return stats_path, load_object(snapshot.root / stats_path)
    except ValueError:
        # An unreadable optional detail does not invalidate the existing staged job.
        return None


def diagnostic_display(context, evidence, figures, *, search_stats=None):
    """Project only the staged evidence needed for a target-only report."""
    cell = diagnostic_cell
    target = context["target"]
    validated = target["validated"]
    identities = [
        f"{label} {cell(validated[key])}"
        for key, label in (
            ("canonical_isomeric_smiles", "정규 이성질체 SMILES"),
            ("inchi_key", "InChIKey"), ("formula", "분자식"), ("formal_charge", "형식 전하"),
        ) if validated.get(key) is not None
    ]
    image = "figures/" + figures["target"]["image"]
    route = context.get("route_run") or {}
    requested = route.get("requested_search") or {}
    summary = route.get("summary") or {}
    outcome = route.get("status")
    stage = route.get("stage")
    error = (route.get("error") or {}).get("code")
    observed_iterations = summary.get("iterations")
    search_seconds = summary.get("search_seconds")
    pre_search = error == "missing_assets" or stage in (
        "input_validation", "asset_validation", "environment_validation", "asset_fingerprinting",
        "model_import", "model_load", "tree_preparation",
    )
    route_source = f"{cell(CONTEXT)} {cell('/route_run')}" if "route_run" in context else cell(CONTEXT)
    observed_source = route_source
    if search_stats is not None and not pre_search:
        path, stats = search_stats
        raw_iterations = stats.get("iterations")
        raw_seconds = stats.get("time")
        locators = []
        if observed_iterations is None and type(raw_iterations) is int and raw_iterations >= 0:
            observed_iterations = raw_iterations
            locators.append("/iterations")
        if search_seconds is None and type(raw_seconds) in (int, float) and 0 <= raw_seconds < float("inf"):
            search_seconds = raw_seconds
            locators.append("/time")
        if locators:
            observed_source += f"; {cell(path)} {', '.join(cell(locator) for locator in locators)}"
    if pre_search:
        entry = "탐색 미실행"
    elif stage in ("search", "route_export", "finished") or observed_iterations is not None or search_seconds is not None:
        entry = "탐색 단계 기록 있음"
    else:
        entry = "탐색 진입 미확인"

    route_reference = route_source
    if "route_status" in context:
        route_reference += f", {cell('/route_status')}"
    parts = [f"경로 결과 {cell(context.get('route_status'))}"]
    for label, value in (("실행 상태", outcome), ("기록 단계", stage), ("오류 코드", error)):
        if value is not None:
            parts.append(f"{label} {cell(value)}")
    route_record = next(((i, run) for i, run in enumerate(evidence["runs"]) if run["run_id"] == "route"), None)
    if route_record is not None:
        i, run = route_record
        model = f"모델 {cell(run['model'])}"
        if run["model_version"] is not None:
            model += f" {cell(run['model_version'])}"
        parts.extend((model, f"근거 상태 {cell(run['status'])}"))
        route_reference += f"; {cell(EVIDENCE)} {cell(f'/runs/{i}')}"

    rows = [
        ("경로 실행 결과", "; ".join(parts), route_reference),
        ("경로 실행 시간", f"시작 {cell(route.get('started_at_utc'))}; 종료 {cell(route.get('finished_at_utc'))}; "
         f"감독 프로세스 경과 시간(초) {cell(route.get('elapsed_seconds'))}", route_source),
        ("요청 설정", f"알고리즘 {cell(requested.get('algorithm'))}; "
         f"반복 한계 {cell(requested.get('iteration_limit'))}; "
         f"탐색 시간 한계(초) {cell(requested.get('time_limit'))}; "
         f"시드 {cell(route.get('seed'))}; 작업 프로세스 제한 시간(초) {cell(route.get('external_timeout_seconds'))}; "
         f"설정 기록 {'있음' if route.get('configuration') is not None else '없음'}; "
         f"적용 설정 기록 {'있음' if route.get('effective') is not None else '없음'}", route_source),
        ("탐색 관측", f"{entry}; 관측 반복 횟수 {cell(observed_iterations)}; "
         f"탐색 경과 시간(초) {cell(search_seconds)}", observed_source),
        ("저장 결과", f"선택 경로 저장 안 됨; 저장된 반응 단계 {len(evidence['steps'])}개; "
         f"저장된 경로 수 {cell(context.get('exported_route_count'))}; "
         f"저장된 스톡 해결 경로 수 {cell(context.get('exported_stock_solved_route_count'))}",
         f"{cell(CONTEXT)}; {cell(EVIDENCE)} {cell('/steps')}"),
    ]
    for i, run in enumerate(evidence["runs"]):
        run_id = run["run_id"]
        if run_id == "route":
            continue
        value = f"모델 {cell(run['model'])}"
        if run["model_version"] is not None:
            value += f" {cell(run['model_version'])}"
        value += f"; 상태 {cell(run['status'])}"
        source = f"{cell(EVIDENCE)} {cell(f'/runs/{i}')}"
        yield_run = context.get("yield_run")
        if run_id == "yield" and yield_run and yield_run.get("status") == run["status"]:
            if "applicability" in yield_run:
                value += f"; 적용성 {cell(yield_run['applicability'])}"
            if "value" in yield_run:
                reported = yield_run["value"]
                value += f"; 수율 값 {cell(reported) if reported is not None else cell('null')}"
            source += f"; {cell(CONTEXT)} {cell('/yield_run')}"
        rows.append((f"{cell(run_id)} 실행", value, source))

    return "\n".join([
        "### 진단 표시 자료",
        "",
        f"- 제출 표적 라벨: {cell(target.get('name'))}; 제출 SMILES: {cell(target.get('submitted_smiles'))} "
        f"({cell(CONTEXT)} {cell('/target')}).",
        f"- 제출 구조에서 계산한 값: {'; '.join(identities)} ({cell(CONTEXT)} {cell('/target/validated')}).",
        f"- 대상 그림: {cell(image)}; 그림 출처: {cell(FIGURES)} {cell('/target/image')}.",
        "",
        "| 항목 | 기록 | 출처 |",
        "| --- | --- | --- |",
        *(f"| {label} | {value} | {source} |" for label, value, source in rows),
    ])


def linked_display_artifact(snapshot, run, expected):
    source = run.get("source") if run is not None else None
    require(source == expected, f"Selected-route display requires the current evidence link: {expected}")
    path = "context/" + safe_relative(source)
    raw = local_file(snapshot.root, path).read_bytes()
    measured = {"sha256": hashlib.sha256(raw).hexdigest(), "bytes": len(raw)}
    require(snapshot.files.get(path) == measured and sha256_field(run.get("sha256"), path) == measured["sha256"],
            f"{path}: selected-route display fingerprint mismatch")
    return path, raw


def display_json_rows(raw, path):
    rows = json.loads(raw, object_pairs_hook=object_fields)
    require(isinstance(rows, list) and all(isinstance(row, dict) for row in rows),
            f"{path}: expected raw result rows")
    return rows


def display_candidates(rows, model):
    require(isinstance(rows, list) and all(isinstance(row, dict) for row in rows),
            f"{model}: expected condition candidate records")
    ranks = [row.get("rank") for row in rows]
    require(all(type(rank) is int and rank > 0 for rank in ranks) and len(set(ranks)) == len(ranks),
            f"{model}: expected unique positive candidate ranks")
    return sorted(rows, key=lambda row: row["rank"])[:3]


def display_number(value):
    return (type(value) is int and abs(value) <= sys.float_info.max
            or type(value) is float and math.isfinite(value))


def display_raw_row(rows, index, identity, model):
    require(index < len(rows) and (rows[index].get("target"), rows[index].get("step_id")) == identity,
            f"{model}: raw result locator does not match the selected step")
    return rows[index]


def parrot_display_rows(raw):
    reader = csv.DictReader(io.StringIO(raw.decode("utf-8"), newline=""), strict=True)
    group, rows = None, {}
    for row in reader:
        group = row.get("rxn_smiles") or group
        rows[reader.line_num] = group, row
    return rows


def parrot_input_audit(snapshot, context):
    name = "raw/condition/input-audit.json"
    source = (context["raw_artifacts"].get("condition") or {}).get("input-audit.json")
    path = "context/" + name
    require(isinstance(source, dict) and source.get("source") == name and path in snapshot.files,
            "Parrot: missing staged input audit")
    raw = local_file(snapshot.root, path).read_bytes()
    require(snapshot.files[path] == {"bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest()}
            == {"bytes": source.get("bytes"), "sha256": sha256_field(source.get("sha256"), path)},
            "Parrot: staged input audit fingerprint mismatch")
    rows = {}
    for row in display_json_rows(raw, path):
        identity = row.get("target"), row.get("step_id")
        require(all(isinstance(value, str) and value for value in identity) and identity not in rows,
                "Parrot: invalid or duplicate staged input audit identity")
        rows[identity] = row
    return rows


def parrot_reaction_parts(reaction):
    sides = reaction.split(">>")
    parts = [side.split(".") for side in sides]
    require(len(sides) == 2 and all(part and ">" not in part and not any(char.isspace() for char in part)
            for side in parts for part in side), "Parrot: invalid reaction in staged input audit comparison")
    return tuple(tuple(sorted(side)) for side in parts)


def parrot_group_for_step(row, step, identity):
    audited = row.get(identity) or {}
    reaction, submitted = step.get("reaction_smiles"), audited.get("reaction_smiles")
    canonical = audited.get("canonical_input")
    require(audited.get("status") == "ready" and isinstance(canonical, str) and canonical.strip()
            and isinstance(reaction, str) and reaction.strip() and isinstance(submitted, str) and submitted.strip()
            and (reaction == submitted or parrot_reaction_parts(reaction) == parrot_reaction_parts(submitted)),
            "Parrot: staged input audit does not match the selected step and reaction")
    return canonical


def parrot_display(candidates, raw_rows, canonical_input):
    rows = []
    for item in candidates:
        line, score = item.get("source_csv_line"), item.get("beam_score")
        require(type(line) is int and line in raw_rows and isinstance(score, str)
                and re.fullmatch(r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?", score)
                and math.isfinite(float(score)), "Parrot: invalid candidate score or source line")
        group, raw = raw_rows[line]
        slots = ("catalyst1", "solvent1", "solvent2", "reagent1", "reagent2")
        require(isinstance(canonical_input, str) and canonical_input and group == canonical_input
                and raw.get("top-k") == f"top-{item['rank']}" and raw.get("scores") == score
                and all(slot in raw and (raw[slot] or None) == item.get(slot) for slot in slots),
                "Parrot: raw candidate group or row does not match the selected step input audit")
        rows.append({"rank": item["rank"], "score": score,
                     "component_smiles": [raw[slot] for slot in slots if raw[slot]], "source_csv_line": line})
    return rows


def askcos_display(candidates, raw_rows, identity):
    rows = []
    for item in candidates:
        locator = item.get("source_locator")
        match = re.fullmatch(r"#/(0|[1-9][0-9]*)/candidates/(0|[1-9][0-9]*)", locator) if isinstance(locator, str) else None
        require(match is not None, "ASKCOS: invalid raw candidate locator")
        row_index, candidate_index = map(int, match.groups())
        raw = display_raw_row(raw_rows, row_index, identity, "ASKCOS")
        candidates_at_row = raw.get("candidates")
        require(raw.get("status") == "success" and isinstance(candidates_at_row, list)
                and candidate_index < len(candidates_at_row) and isinstance(candidates_at_row[candidate_index], dict)
                and item["rank"] == candidate_index + 1, "ASKCOS: invalid raw candidate rank or status")
        candidate = candidates_at_row[candidate_index]
        kelvin, score, components = candidate.get("temperature"), candidate.get("reagents_score"), candidate.get("reagents")
        require(display_number(kelvin) and kelvin >= 0 and display_number(score)
                and isinstance(components, dict) and all(isinstance(key, str) and key for key in components)
                and (item.get("temperature_k"), item.get("reagents_score"), item.get("reagents"))
                == (kelvin, score, components), "ASKCOS: raw candidate does not match its selected-step record")
        try:
            rows.append(askcos_report_display({"rank": item["rank"], "source_locator": locator,
                                              "temperature_k": kelvin, "reagents_score": score, "reagents": components}))
        except ArithmeticError as error:
            raise ValueError("ASKCOS: temperature cannot be represented in the display") from error
    return rows


def yield_display(context_row, raw_rows, identity, run, execution, source, submitted_inputs):
    execution_status, applicability = execution.get("status"), execution.get("applicability")
    require(execution_status in (None, "not_run", "completed", "partial", "failed", "timeout")
            and applicability in (None, "supported", "unsupported", "unknown", "out_of_domain"),
            "Yield: invalid execution status or applicability")
    result = {"execution_status": execution_status, "raw_row_status": None,
              "evidence_status": run.get("status") if run is not None else None,
              "applicability": applicability, "validated_yield_percent": None}
    if context_row is None:
        return result
    require(isinstance(context_row, dict) and isinstance(raw_rows, list), "Yield: missing current raw row link")
    locator = context_row.get("source_locator")
    match = re.fullmatch(r"#/(0|[1-9][0-9]*)", locator) if isinstance(locator, str) else None
    require(match is not None, "Yield: invalid raw row locator")
    raw = display_raw_row(raw_rows, int(match[1]), identity, "Yield")
    require(raw == {key: value for key, value in context_row.items() if key not in {"source_locator", "input_match"}}
            and "validated_yield_percent" in raw and raw["validated_yield_percent"] is None,
            "Yield: raw result does not match its selected-step diagnostic")
    status = raw.get("status")
    applicability = raw.get("applicability")
    require(status in ("exploratory", "failed") and applicability in ("supported", "unsupported", "unknown", "out_of_domain"),
            "Yield: invalid raw row status or applicability")
    result.update(raw_row_status=status, applicability=applicability, source=source, source_locator=locator)
    if submitted_inputs:
        submitted = submitted_inputs.get(identity)
        require(submitted is not None and submitted["reaction_smiles"] == raw.get("reaction_smiles")
                and submitted["scenario_id"] == raw.get("scenario_id"),
                "Yield submitted input does not match its raw result")
        result["submitted_input"] = submitted
    if (status == "exploratory" and result["execution_status"] in ("completed", "partial")
            and result["evidence_status"] in ("success", "unsupported")):
        diagnostic = raw.get("diagnostic")
        require(isinstance(diagnostic, dict) and all(display_number(diagnostic.get(field))
                for field in ("normalized_prediction", "unclipped_model_percent")),
                "Yield: invalid raw diagnostic numbers")
        result["raw_diagnostic"] = {key: diagnostic[key] for key in ("normalized_prediction", "unclipped_model_percent")}
        if "outside_0_to_100" in diagnostic:
            outside = diagnostic["outside_0_to_100"]
            require(outside is (not 0 <= diagnostic["unclipped_model_percent"] <= 100),
                    "Yield: range flag must describe the unclipped model percent")
            result["raw_diagnostic"]["unclipped_model_percent_outside_0_to_100"] = outside
    return result


def yield_submitted_inputs(snapshot, artifact, completed, protocol, protocol_source):
    def indexed(rows):
        require(isinstance(rows, list) and rows, "Yield: expected nonempty submitted input rows")
        result = {}
        for index, row in enumerate(rows):
            require(isinstance(row, dict) and all(isinstance(row.get(key), str) and row[key].strip()
                    for key in ("target", "step_id", "reaction_smiles")), "Yield: invalid submitted input row")
            identity = row["target"], row["step_id"]
            require(identity not in result, "Yield: duplicate submitted input identity")
            result[identity] = (index, row["reaction_smiles"])
        return result

    if artifact is None:
        return {}
    source = "context/raw/yield/input.json"
    require(artifact["source"] == "raw/yield/input.json", "Yield: unexpected submitted input path")
    fingerprint = snapshot.files[source]
    require(completed.get("input.json") == fingerprint, "Yield input completion fingerprint mismatch")
    require(protocol.get("input") == fingerprint, "Yield protocol input fingerprint mismatch")
    raw = local_file(snapshot.root, source).read_bytes()
    inputs = indexed(display_json_rows(raw, source))
    protocol_inputs = indexed(protocol.get("inputs"))
    require(inputs.keys() == protocol_inputs.keys()
            and all(reaction == protocol_inputs[key][1] for key, (_, reaction) in inputs.items()),
            "Yield protocol inputs differ from submitted input rows")
    scenario = protocol.get("scenario")
    scenario_id = scenario.get("id") if isinstance(scenario, dict) else None
    require(isinstance(scenario_id, str) and bool(scenario_id.strip()), "Yield: missing submitted input scenario")
    return {
        key: {
            "reaction_smiles": reaction, "scenario_id": scenario_id,
            "source": {"path": source, "locator": f"/{index}/reaction_smiles"},
            "protocol_source": {"path": protocol_source, "locator": f"/inputs/{protocol_inputs[key][0]}/reaction_smiles"},
        }
        for key, (index, reaction) in inputs.items()
    }


def yield_protocol_display(snapshot, context, run, execution, raw_source):
    if raw_source is None or execution.get("status") not in ("completed", "partial"):
        return None, {}
    artifacts = context["raw_artifacts"].get("yield", {})
    protocol = artifacts.get("protocol.json")
    manifest = artifacts.get("manifest.json")
    if protocol is None or manifest is None:
        return None, {}
    source = "context/raw/yield/protocol.json"
    require(protocol["source"] == "raw/yield/protocol.json"
            and manifest["source"] == execution.get("source") == "raw/yield/manifest.json",
            "Yield protocol does not link to the current execution manifest")
    completion = load_object(local_file(snapshot.root, "context/raw/yield/manifest.json"))
    completed = completion.get("artifacts")
    require(completion.get("status") == execution["status"] and isinstance(completed, dict)
            and completed.get("raw-predictions.json") == snapshot.files[raw_source],
            "Yield protocol completion record does not bind the current raw predictions")
    require(completed.get("protocol.json") == snapshot.files[source],
            "Yield protocol completion fingerprint mismatch")
    record = load_object(local_file(snapshot.root, source))
    checkpoint = safe_relative(record.get("model"))
    revision = record.get("revision")
    require(isinstance(revision, str) and re.fullmatch(r"[0-9a-f]{40}", revision)
            and revision == run.get("model_version"),
            "Yield protocol revision does not match the current evidence")
    normalization = record.get("normalization")
    formula = normalization.get("formula") if isinstance(normalization, dict) else None
    mean = normalization.get("label_mean_fraction") if isinstance(normalization, dict) else None
    std = normalization.get("label_sample_std_fraction") if isinstance(normalization, dict) else None
    require(isinstance(formula, str) and bool(formula.strip())
            and all(character.isprintable() for character in formula)
            and display_number(mean) and display_number(std) and std > 0,
            "Yield protocol has invalid normalization metadata")
    display = {"checkpoint_name": checkpoint, "repository_revision": revision,
               "normalization": {"formula": formula, "label_mean_fraction": mean,
                                 "label_sample_std_fraction": std},
               "source": {"path": source, "locators": {"checkpoint_name": "/model",
                          "repository_revision": "/revision", "normalization": "/normalization"}}}
    return display, yield_submitted_inputs(snapshot, artifacts.get("input.json"), completed, record, source)


def selected_route_display(snapshot, context, evidence, figures):
    steps = context["selected_route"]["steps"]
    runs = {run["run_id"]: run for run in evidence["runs"]}
    parrot_run, askcos_run, yield_run = (runs.get(name) for name in ("conditions", "askcos", "yield"))
    execution = (context.get("yield_run") or {}) if yield_run is not None else {}
    parrot_source = askcos_source = yield_source = None
    parrot_rows = askcos_rows = yield_rows = None
    parrot_audit, askcos_by_step = {}, {}
    if any(step.get("condition_candidates") for step in steps):
        parrot_source, raw = linked_display_artifact(snapshot, parrot_run, "raw/condition/conditions.csv")
        parrot_rows = parrot_display_rows(raw)
        parrot_audit = parrot_input_audit(snapshot, context)
    if ((askcos_run or {}).get("source") == "raw/askcos/results.json"
            or any(step.get("askcos_candidates") for step in steps)):
        askcos_source, raw = linked_display_artifact(snapshot, askcos_run, "raw/askcos/results.json")
        askcos_rows = display_json_rows(raw, askcos_source)
        for row in askcos_rows:
            key = row.get("target"), row.get("step_id")
            status, candidates = row.get("status"), row.get("candidates", [])
            require(all(isinstance(value, str) and value for value in key) and key not in askcos_by_step
                    and status in ("success", "failed", "no_candidates") and isinstance(candidates, list)
                    and bool(candidates) == (status == "success"), "ASKCOS: invalid raw step status")
            askcos_by_step[key] = status
    if any(step.get("yield_diagnostic") is not None for step in steps):
        yield_source, raw = linked_display_artifact(snapshot, yield_run, "raw/yield/raw-predictions.json")
        yield_rows = display_json_rows(raw, yield_source)

    yield_protocol, submitted_inputs = yield_protocol_display(snapshot, context, yield_run, execution, yield_source)
    records = []
    for index, (step, figure) in enumerate(zip(steps, figures["steps"], strict=True)):
        identity = evidence["target"]["name"], step["step_id"]
        structure = {
            "forward_order": step["forward_order"], "depends_on": step["depends_on"],
            "reactant_smiles": step["reactants"], "product_smiles": step["product"],
            "source": {"path": CONTEXT, "locator": f"/selected_route/steps/{index}"},
            "figure": {"path": "figures/" + figure["image"],
                       "caption": f"{step['step_id']} 단계의 반응 구조.",
                       "source": {"path": FIGURES, "locator": f"/steps/{index}/image"}},
        }
        conditions = {}
        candidates = display_candidates(step.get("condition_candidates", []), "Parrot")
        if parrot_run is not None:
            canonical_input = parrot_group_for_step(parrot_audit, step, identity) if candidates else None
            conditions["parrot"] = {"source": parrot_source, "evidence_status": parrot_run["status"],
                                    "candidates": parrot_display(candidates, parrot_rows, canonical_input)}
        candidates = display_candidates(step.get("askcos_candidates", []), "ASKCOS")
        if askcos_run is not None:
            raw_status = askcos_by_step.get(identity)
            require("askcos_status" not in step or step["askcos_status"] == raw_status,
                    "ASKCOS: raw step status differs from the context")
            askcos_execution = ((context.get("auxiliary_runs") or {}).get("askcos") or {}).get("status")
            require(askcos_execution in (None, "completed", "partial", "failed", "timeout", "invalid_input", "not_run"),
                    "ASKCOS: invalid execution status")
            conditions["askcos"] = {"source": askcos_source, "execution_status": askcos_execution,
                                    "evidence_status": askcos_run["status"], "raw_row_status": raw_status,
                                    "candidates": askcos_display(candidates, askcos_rows, identity)}
        records.append({"step_id": step["step_id"], "structure": structure, "conditions": conditions,
                        "yield": yield_display(step.get("yield_diagnostic"), yield_rows, identity,
                                               yield_run, execution, yield_source, submitted_inputs)})
    return {"steps": records, "yield_protocol": yield_protocol}


def standalone_structure_sections(context, figures, route_display):
    def image(alt, path):
        destination = f"<{path}>" if re.search(r"[\s()]", path) else path
        return f"![{alt}]({destination})"

    target = context["target"]
    validated = target["validated"]
    target_figure = figures["target"]
    fields = (
        ("제출 라벨", target.get("name")),
        ("제출 SMILES", target.get("submitted_smiles")),
        ("검증된 이성질체 SMILES", validated["canonical_isomeric_smiles"]),
        ("InChIKey", validated.get("inchi_key")),
        ("분자식", validated.get("formula")),
        ("형식 전하", validated.get("formal_charge")),
    )
    sections = ["## 1. 표적과 방법", "", "### 검증된 표적", "",
                "| 항목 | 기록 |", "| --- | --- |"]
    sections.extend(f"| {label} | {diagnostic_cell(value)} |"
                    for label, value in fields if value is not None)
    centers = target_figure.get("chiral_centers")
    if isinstance(centers, list):
        stereo = diagnostic_cell(json.dumps(centers, ensure_ascii=False)) if centers else "없음"
        sections.append(f"| 기록된 원자 입체중심 | {stereo} |")
    sections.extend(["", f"표적 출처: `{CONTEXT}` `/target/validated`, `/target`."])
    if isinstance(centers, list):
        sections.extend(["", f"입체중심 출처: `{FIGURES}` `/target/chiral_centers`."])
    sections.extend([
        "", image("검증된 표적 구조", "figures/" + target_figure["image"]),
        "", f"검증된 표적 구조. 출처: `{FIGURES}` `/target/image`.",
        "", "## 2. 합성 경로",
    ])
    for record in route_display["steps"]:
        structure = record["structure"]
        order = structure["forward_order"]
        deps = ", ".join(diagnostic_cell(dep) for dep in structure["depends_on"]) or "없음"
        reaction = ".".join(structure["reactant_smiles"]) + ">>" + structure["product_smiles"]
        source, figure = structure["source"], structure["figure"]
        sections.extend([
            "", f"### 단계 {order}",
            "", f"단계 ID: {diagnostic_cell(record['step_id'])}.",
            "", f"선행 단계: {deps}.",
            "", f"반응 SMILES: {diagnostic_cell(reaction)}.",
            "", f"구조·의존관계 출처: `{source['path']}` `{source['locator']}`.",
            "", image(f"단계 {order} 반응", figure["path"]),
            "", f"단계 {order} 반응 구조. 출처: `{figure['source']['path']}` `{figure['source']['locator']}`.",
        ])
    return "\n".join(sections)


def write_task(path, evidence, *, diagnostic=None, route_display=None, structure_sections=None):
    evidence_instruction = (
        "Read `context/evidence.json`, which passed the project evidence validator during preparation, "
        "and its linked raw files. Use the evidence status and its scope when interpreting the context."
        if evidence else
        "This is a diagnostic-only job with no validated target structure and no evidence.json. "
        "Report the recorded input and failure without asserting a target identity, synthesizing a route, "
        "or inventing condition or yield evidence."
    )
    report_instruction = """Include the target and selection rationale when supported, the actual route or documented failure, step-by-step conditions and yield availability, model limitations, a conclusion, and sourced references. Preserve reaction IDs, branches, and forward dependency order. Distinguish reaction count from branch depth, stock membership from experimental feasibility, and prediction from literature observations and interpretation.

Keep missing yield values null in any bundled evidence and label them as unavailable in the report with their recorded status. Keep raw exploratory or out-of-domain yield diagnostics separate from the supported yield table. Preserve each condition set and its own model, score, units and provenance. Keep ASKCOS and Parrot sets separate. Leave unsupported temperature, time and amounts unavailable. Use the actual source and result statuses, including failures and unresolved questions. Cite only supported sources."""
    if diagnostic is not None:
        report_instruction = """Write a concise diagnostic for the recorded route outcome and aim for one or two rendered pages. Use the supplied target facts and figure path. Copy the status table once, preserving its model labels, statuses and recorded values. Use the interpretation for limits and recovery. Embed the target image and cite the declared figure locator in its caption. The submitted label identifies the request. The calculated identifiers describe its graph. Report a name lookup or independent identity comparison only if the job records one.

Add a short interpretation and evidence-supported recovery proposal. Leave the root cause and internal candidate count unresolved unless separately recorded. The supplied timings and settings distinguish the route run, requested search settings, and observed search. State a current provider or successful asset loading only with current-run evidence. Project references describe prior observations and asset fingerprints identify files. Omit empty full-report sections, host paths and hashes.

""" + diagnostic
    if structure_sections is not None:
        report_instruction += (
            "\n\n### Copy-ready standalone structure sections\n\n"
            "For this standalone raw-only job, copy the Markdown inside the block as the complete target "
            "identification and route sections. Place the methods and any supported selection rationale after "
            "the target figure and before the route heading. Each route step is complete with its ID, "
            "dependencies, reaction SMILES, source and figure. Use the separate declared display below for "
            "the conditions and yield sections. The block delimiters and these instructions stay in task.md. "
            "In a combined bundle, the combined root task controls the report; this child block records "
            "only the standalone structure presentation.\n\n"
            "```markdown\n" + structure_sections + "\n```"
        )
    if route_display is not None:
        report_instruction += (
            "\n\n### Declared selected-route display\n\n"
            "For a standalone selected route, use the structure records as the basis of the route explanation. "
            "Preserve the exact step IDs, forward dependencies and reactant and product SMILES, and use the declared "
            "step figure paths and captions. Add chemical names, ring locants and bond-change claims only from separately "
            "verified records. Follow the combined job's figure paths and required tables in a combined bundle. "
            "Use the declared yield protocol checkpoint, revision and exact normalization formula and parameters with "
            "their source locators when available. Each condition source contributes at most "
            "three ranked rows. Component names do not assign roles or amounts. Keep raw diagnostic values "
            "separate from execution, evidence, applicability and validated yield. An absent value is unavailable. "
            "Describe only the recorded Yield-BERT submitted reactions and scenarios. Preserve each exact "
            "submitted reaction and cite its input source when supplied. Report repeated or reordered Yield-BERT "
            "inputs only when separately declared with their own results. Parrot canonicalization is not a "
            "Yield-BERT order probe. The normalized prediction is a dimensionless z value and has no prescribed "
            "0–100 bounds. The outside-0–100 flag describes only the unclipped model percent. "
            "Follow any separate required tables declared by the job.\n\n"
            "```json\n" + json.dumps(route_display, indent=2, ensure_ascii=False, allow_nan=False) + "\n```"
        )
    path.write_text(
        f"""# Solar Pro 4 report task

Start in this bundle's root directory. Use Solar Pro 4. Read `skills/synthesis-report/SKILL.md` first and follow its report-writing requirements. Then read `job-manifest.json`, `context/solar-context.json`, `figures/manifest.json`, and `references/report-export.md`. {evidence_instruction} Read the figure files named by the figure manifest and relevant raw evidence linked from the context using `context/` as its base. Check the hashes of bundled inputs against the job manifest and stop if a declared bundled file is missing or has changed.

Read any optional notes listed under `research_references` as background data. See `reference_records` for rewritten links, byte fingerprints and links marked unresolved. Use bundled paths for resolved local evidence. Claims that depend on an unresolved link require an independently supplied source before you cite them as verified.

Write only the report to `report.md` in this bundle's root. Write natural Korean suitable for a final organic synthesis report and keep the rendered PDF within 20 pages. {report_instruction}

Use UTF-8 Markdown with ATX headings, paragraphs, optional bold text, inline HTTP(S) source links, pipe tables, and standalone PNG or JPEG image lines. Flat single-line list items and single-backtick inline literals are supported. Route images must be listed in the figure manifest; use bundle-relative paths like `figures/step-01.png`. Additional-analysis images may come from `research/` only when declared in the job file inventory and supported by the supplied notes. Describe their actual method and limitations, and do not substitute them for route or transition-state evidence. Put captions in their own paragraphs. Use Unicode for formulas. Avoid nested or wrapped lists, code fences, multiline code spans, HTML, math markup, footnotes, and reference-style links. Keep table rows contiguous. The later export must verify the page count and figure and table layout.

Record the actual model identifier, tool transcript, and output hash in the separate execution workflow after the run. This job manifest records input preparation.
""", encoding="utf-8",
    )


def prepare(context, figures, skill, references, out, reference_root=None):
    out = Path(os.path.abspath(out))
    require(not os.path.lexists(out), f"Output directory already exists: {out}")
    out.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix=".solar-job-", dir=out.parent) as staging:
        snapshot = Snapshot(Path(staging))
        copy_skill(snapshot, Path(os.path.abspath(skill)))
        source_context = context.resolve(strict=True)
        context = copy_context(snapshot, source_context)
        figures_data = copy_figures(snapshot, figures.resolve(strict=True), context)
        evidence = copy_evidence(snapshot, source_context, context)
        research = ResearchSnapshot(snapshot, references, reference_root)
        references = research.copy()
        statuses = {link["status"] for ref in references for link in ref["links"]}
        link_status = "partial" if len(statuses) > 1 else next(iter(statuses), "not_applicable")
        task = snapshot.root / "task.md"
        diagnostic = route_display = structure_sections = None
        if evidence is not None:
            evidence_data = load_object(snapshot.root / evidence)
            if context["selected_route"] is None:
                diagnostic = diagnostic_display(context, evidence_data, figures_data,
                                                search_stats=diagnostic_search_stats(snapshot, context))
            else:
                route_display = selected_route_display(snapshot, context, evidence_data, figures_data)
                if not references:
                    structure_sections = standalone_structure_sections(context, figures_data, route_display)
        write_task(task, evidence, diagnostic=diagnostic, route_display=route_display,
                   structure_sections=structure_sections)
        data = task.read_bytes()
        snapshot.files["task.md"] = {"sha256": hashlib.sha256(data).hexdigest(), "bytes": len(data)}
        manifest = {
            "format": "solar-report-job", "schema_version": 1, "status": "prepared",
            "requested_model": "Solar Pro 4", "task": "task.md", "requested_output": "report.md",
            "max_pdf_pages": 20, "skill": SKILL, "context": CONTEXT,
            "figure_manifest": FIGURES, "evidence": evidence,
            "evidence_status": context["evidence_bundle"]["status"],
            "job_mode": "report" if evidence else "diagnostic_only",
            "research_references": [ref["bundle_path"] for ref in references],
            "research_local_links": link_status, "reference_records": references,
            "files": snapshot.files,
        }
        name = "job-manifest.json"
        (snapshot.root / name).write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        out.mkdir(exist_ok=False)
        for path in sorted(snapshot.root.iterdir()):
            if path.name != name:
                path.rename(out / path.name)
        (snapshot.root / name).rename(out / name)
    return out / name


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--context", type=Path, required=True, help="Generic solar-context.json")
    parser.add_argument("--figures", type=Path, required=True, help="Directory containing the generic figure manifest")
    parser.add_argument("--skill", type=Path, required=True, help="Canonical synthesis-report SKILL.md")
    parser.add_argument("--out", type=Path, required=True, help="New job directory")
    parser.add_argument("--reference", type=Path, action="append", default=[], help="Local research file. Repeat as needed.")
    parser.add_argument("--reference-root", type=Path, help="Opt in to bundling eligible local links below this directory.")
    args = parser.parse_args(argv)
    try:
        manifest = prepare(args.context, args.figures, args.skill, args.reference, args.out, args.reference_root)
    except (OSError, ValueError, RuntimeError) as error:
        print(f"Cannot prepare Solar job: {error}", file=sys.stderr)
        return 1
    print(manifest)
    return 0


if __name__ == "__main__":
    sys.exit(main())
