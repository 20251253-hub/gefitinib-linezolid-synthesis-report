"""Audit recorded OpenCode tool access against one prepared Solar job."""

import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import re
import sys

if __name__ == "__main__":
    sys.dont_write_bytecode = True

if __package__:
    from .export_authorship_excerpt import MESSAGE_TYPES, SKILL, is_known_reasoning_part, recorded_variant
    from .prepare_combined_solar_job import MANIFEST, REPORT, checked_path, source_file
    from .prepare_solar_job import object_fields, require, safe_relative, sha256_field
else:
    from export_authorship_excerpt import MESSAGE_TYPES, SKILL, is_known_reasoning_part, recorded_variant
    from prepare_combined_solar_job import MANIFEST, REPORT, checked_path, source_file
    from prepare_solar_job import object_fields, require, safe_relative, sha256_field


CHECK_COMMANDS = {"verify_inputs.py", "check_report.py"}
HELPERS = CHECK_COMMANDS | {"check_report_impl.py", "export_report.py", "export_pdf.ps1"}
TOOL_FIELDS = {
    "read": {"path": str}, "glob": {"path": str, "pattern": str},
    "grep": {"path": str, "pattern": str}, "shell": {"command": str, "workdir": str},
    "write": {"path": str, "content": str},
    "edit": {"path": str, "oldString": str, "newString": str}, "skill": {"id": str},
}
OPTIONAL_FIELDS = {
    "read": {"limit": int, "offset": int}, "shell": {"timeout": int}, "edit": {"replaceAll": bool},
}
PRIOR_NAMES = {
    "report-original.md", "scientific-review.md", "report-iterations.json", "transcript", "transcripts",
    "prior-reports", "previous-reports", "reviews",
}
PRIOR_PREFIXES = ("prior-report", "previous-report", "scientific-review", "authorship-excerpt",
                  "session-export", "transcript.")
AMBIGUOUS_PROVENANCE_NAMES = {"review.md", "protocol.json", "generation.json", "events.jsonl"}
SHELL_COMMAND = re.compile(r'python -B (?:"([^"\r\n]+)"|([^\s"]+))\Z')
SHELL_OPERATORS = re.compile(r"[&|<>;^%!$\x60()\r\n\x00]")
SIMPLE_GLOB = re.compile(r"[a-zA-Z0-9_.?*-]+\Z")


class ScopeError(ValueError):
    """An audit finding identified by a fixed, public reason code."""


def reject(reason):
    raise ScopeError(reason)


def load_json(data):
    return json.loads(data, object_pairs_hook=object_fields)


def job_path(root, value):
    if not value or any(ord(character) < 32 for character in value):
        reject("invalid_path")
    path = Path(value)
    if (path.anchor and not path.is_absolute()) or ".." in path.parts:
        reject("unresolved_path_scope")
    path = root / path
    if not path.is_relative_to(root):
        if restricted_path(path.parts, allow_current=False) == "prior_output_or_review":
            reject("outside_job_prior_output_or_review")
        reject("outside_job")
    relative = path.relative_to(root)
    if relative.parts:
        try:
            safe_relative(relative.as_posix())
        except ValueError:
            reject("invalid_path")
    return path, relative


def restricted_path(parts, *, allow_current=True):
    lowered = tuple(part.casefold() for part in parts)
    if ("raw", "merge-input") in zip(lowered, lowered[1:]):
        return "ancestor_merge_input"
    if any(part in PRIOR_NAMES or part.startswith(PRIOR_PREFIXES) for part in lowered):
        return "prior_output_or_review"
    if REPORT in lowered and (not allow_current or lowered != (REPORT,)):
        return "prior_output_or_review"
    return None


def guarded(path):
    try:
        return checked_path(path)
    except FileNotFoundError:
        reject("path_not_present")
    except (OSError, ValueError, RuntimeError):
        reject("unsafe_path_or_link")


def parse_inventory(raw):
    manifest = load_json(raw)
    require(isinstance(manifest, dict)
            and manifest.get("format") in ("solar-report-job", "combined-solar-report-job")
            and type(manifest.get("schema_version")) is int and manifest["schema_version"] == 1
            and manifest.get("status") == "prepared", "Unsupported job manifest")
    files = manifest.get("files")
    require(isinstance(files, dict) and files, "Invalid inventory")
    directories = {"."}
    names = set()
    for name, fingerprint in files.items():
        path = Path(safe_relative(name))
        require(name.casefold() not in {MANIFEST, REPORT} and name.casefold() not in names,
                "Duplicate or reserved path")
        names.add(name.casefold())
        require(isinstance(fingerprint, dict) and type(fingerprint.get("bytes")) is int
                and fingerprint["bytes"] >= 0, "Invalid byte count")
        sha256_field(fingerprint.get("sha256"), "Inventory file")
        directories.update(parent.as_posix() for parent in path.parents)
    skill = safe_relative(manifest.get("skill"))
    skill_path = Path(skill)
    require(skill in files and skill_path.parts[-3:] == ("skills", "synthesis-report", "SKILL.md"),
            "Invalid declared skill")
    return files, directories, skill_path


def valid_inputs(tool, inputs):
    fields = TOOL_FIELDS[tool]
    allowed = fields | OPTIONAL_FIELDS.get(tool, {})
    return (isinstance(inputs, dict) and fields.keys() <= inputs.keys() <= allowed.keys()
            and all(type(value) is allowed[key] for key, value in inputs.items()))


def check_directory(root, path, directories, allowed):
    if path.relative_to(root).as_posix() not in directories:
        reject("undeclared_directory")
    try:
        entries = list(path.iterdir())
    except OSError:
        reject("directory_scope_unproven")
    for child in entries:
        relative = child.relative_to(root)
        if reason := restricted_path(relative.parts):
            reject(reason)
        if child.name.casefold() in AMBIGUOUS_PROVENANCE_NAMES:
            reject("directory_contains_ambiguous_provenance_name")
        if relative.as_posix() not in directories | allowed:
            reject("directory_scope_unproven")
        guarded(child)


def assess_access(root, tool, inputs, metadata, files, directories, skill):
    if tool == "skill":
        if (inputs["id"] != SKILL or metadata.get("name") != SKILL
                or not isinstance(metadata.get("directory"), str)):
            reject("unverified_skill")
        _, relative = job_path(root, metadata["directory"])
        if relative != skill.parent or not guarded(root / skill).is_file():
            reject("unverified_skill")
        return
    if tool == "shell":
        workdir, _ = job_path(root, inputs["workdir"])
        if workdir != root:
            reject("unexpected_shell_workdir")
        command = inputs["command"]
        match = SHELL_COMMAND.fullmatch(command)
        if not match or SHELL_OPERATORS.search(command):
            reject("unapproved_shell_command")
        path, relative = job_path(root, match[1] or match[2])
        if relative.as_posix() not in CHECK_COMMANDS or not guarded(path).is_file():
            reject("unapproved_shell_command")
        return

    path, relative = job_path(root, inputs["path"])
    if reason := restricted_path(relative.parts):
        reject(reason)
    name = relative.as_posix()
    if tool in {"write", "edit"}:
        if name != REPORT:
            reject("write_outside_current_report")
        if not guarded(path).is_file():
            reject("current_report_not_file")
        return
    if path.name.casefold() in AMBIGUOUS_PROVENANCE_NAMES:
        reject("ambiguous_review_or_provenance_name")

    allowed = files.keys() | HELPERS | {MANIFEST, REPORT}
    path = guarded(path)
    if tool == "glob" and not path.is_dir():
        reject("glob_base_not_directory")
    if path.is_dir():
        if tool != "read":
            pattern = inputs["pattern"]
            if (tool == "grep" or pattern in {".", ".."} or "**" in pattern
                    or not SIMPLE_GLOB.fullmatch(pattern)):
                prefix = "" if name == "." else f"{name}/"
                if any(file.startswith(prefix) and restricted_path(Path(file).parts) == "ancestor_merge_input"
                       for file in files):
                    reject("search_may_include_merge_input")
                reject("search_scope_unproven")
        check_directory(root, path, directories, allowed)
    elif not path.is_file() or name not in allowed:
        reject("undeclared_read_target")


def audit(raw, root, manifest_raw):
    result = {
        "schema": "solar-access-audit-v1", "status": "requires_review",
        "scope": "recorded_tool_paths_and_invocations",
        "source_hashes": {"session_sha256": sha256(raw).hexdigest(),
                          "job_manifest_sha256": sha256(manifest_raw).hexdigest()},
        "assistant_messages": 0, "completed_skill_invocations": 0,
        "completed_tool_calls": {}, "failed_tool_attempts": {},
        "shell_completed_nonzero_exit": 0, "findings": [], "failed_attempts": [],
    }
    findings = result["findings"]
    try:
        session = load_json(raw)
        require(isinstance(session, dict) and session.keys() == {"info", "messages"}
                and isinstance(session["info"], dict) and isinstance(session["messages"], list),
                "Unsupported session")
        files, directories, skill = parse_inventory(manifest_raw)
    except (ValueError, RecursionError):
        findings.append({"reason": "unsupported_session_or_job_schema"})
        return result

    location = session["info"].get("location")
    directory = location.get("directory") if isinstance(location, dict) else None
    try:
        if not isinstance(directory, str) or not Path(directory).is_absolute():
            reject("unverified_session_job_root")
        if job_path(root, directory)[0] != root:
            reject("unverified_session_job_root")
    except ScopeError:
        findings.append({"reason": "unverified_session_job_root"})
        return result

    completed, failed = Counter(), Counter()
    run_variant = None
    for i, message in enumerate(session["messages"], 1):
        ref = {"message_index": i}
        kind = message.get("type") if isinstance(message, dict) else None
        if (not isinstance(kind, str) or kind not in MESSAGE_TYPES
                or (kind != "assistant" and ("content" in message or "model" in message))):
            findings.append({**ref, "reason": "unsupported_message"})
            continue
        if kind != "assistant":
            continue
        result["assistant_messages"] += 1
        variant = recorded_variant(message.get("model"))
        if variant is None:
            findings.append({**ref, "reason": "unexpected_assistant_model"})
        elif run_variant is None:
            run_variant = variant
        elif variant != run_variant:
            findings.append({**ref, "reason": "mixed_assistant_variants"})
        if not isinstance(message.get("content"), list):
            findings.append({**ref, "reason": "unsupported_assistant_content"})
            continue
        for j, part in enumerate(message["content"], 1):
            part_ref = {**ref, "part_index": j}
            if isinstance(part, dict) and part.get("type") == "text" and isinstance(part.get("text"), str):
                continue
            if isinstance(part, dict) and is_known_reasoning_part(part, variant):
                continue
            if not isinstance(part, dict) or part.get("type") != "tool":
                findings.append({**part_ref, "reason": "unsupported_content_part"})
                continue
            tool, state = part.get("name"), part.get("state")
            known = isinstance(tool, str) and tool in TOOL_FIELDS
            part_ref["tool"] = tool if known else "unknown"
            status = state.get("status") if isinstance(state, dict) else None
            if status not in ("completed", "error"):
                findings.append({**part_ref, "reason": "unsupported_tool_status"})
                continue
            part_ref["status"] = status
            (completed if status == "completed" else failed)[part_ref["tool"]] += 1
            inputs = state.get("input")
            if not known or part.get("executed") is not False or not valid_inputs(tool, inputs):
                finding = {**part_ref, "reason": "unsupported_tool_or_input_schema"}
                findings.append(finding)
                if status == "error":
                    result["failed_attempts"].append(finding)
                continue
            metadata = state.get("metadata")
            if status == "error":
                reason = "tool_error"
                if "path" in inputs:
                    try:
                        _, relative = job_path(root, inputs["path"])
                        reason = restricted_path(relative.parts) or reason
                    except ScopeError as error:
                        reason = str(error)
                result["failed_attempts"].append({**part_ref, "reason": reason})
                continue
            if not isinstance(metadata, dict) or (tool == "shell" and type(metadata.get("exit")) is not int):
                findings.append({**part_ref, "reason": "unsupported_tool_metadata"})
                continue
            if tool == "shell" and metadata["exit"] != 0:
                result["shell_completed_nonzero_exit"] += 1
            try:
                assess_access(root, tool, inputs, metadata, files, directories, skill)
            except ScopeError as error:
                findings.append({**part_ref, "reason": str(error)})
            else:
                if tool == "skill":
                    result["completed_skill_invocations"] += 1

    if not result["completed_skill_invocations"]:
        findings.append({"reason": "missing_verified_skill_invocation"})
    result["completed_tool_calls"] = dict(sorted(completed.items()))
    result["failed_tool_attempts"] = dict(sorted(failed.items()))
    if not findings:
        result["status"] = "within_recorded_scope"
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--session", type=Path, required=True, help="Local OpenCode session export")
    parser.add_argument("--job", type=Path, required=True, help="Prepared Solar job directory")
    args = parser.parse_args(argv)
    try:
        root = checked_path(args.job).resolve(strict=True)
        raw = args.session.read_bytes()
        manifest_raw = source_file(root, MANIFEST).read_bytes()
    except (OSError, ValueError, RuntimeError):
        print("Cannot read the session export or guarded job manifest.", file=sys.stderr)
        return 1
    result = audit(raw, root, manifest_raw)
    print(json.dumps(result, indent=2))
    return 0 if result["status"] == "within_recorded_scope" else 2


if __name__ == "__main__":
    sys.exit(main())
