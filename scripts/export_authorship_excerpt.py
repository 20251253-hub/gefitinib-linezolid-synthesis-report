"""Replay report edits from a local OpenCode export and emit public evidence."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
import re
import sys

if __name__ == "__main__":
    sys.dont_write_bytecode = True

if __package__:
    from .prepare_combined_solar_job import MANIFEST, source_file
else:
    from prepare_combined_solar_job import MANIFEST, source_file


MODEL = {"providerID": "upstage", "id": "solar-pro4", "variant": "default"}
APPROVED_VARIANTS = ("default", "high")
SKILL = "synthesis-report"
MESSAGE_TYPES = {"assistant", "agent-switched", "user", "idle"}
TOOL_NAMES = {"edit", "glob", "grep", "read", "shell", "skill", "write"}
INPUT_FIELDS = {"write": {"path", "content"}, "edit": {"path", "oldString", "newString"}}
ABSOLUTE_PATH = re.compile(
    r'(?i)\bfile\s*:\s*/|(?<!\w)[a-z]:[\\/]|\\\\[^\\\s]'
    r'|(?<![\w\\])\\[\w.~%-]+\\[\w.~%-]+'
    r'|(?<![\w:/])/(?!/)[\w.~%-]+(?:/[\w.~%+-]*)*'
    r'|(?<![\w:/])//[\w.-]+/[\w.-]+'
)
PUBLIC_NOTATION = re.compile(
    r"`(?:\#/[0-9]+(?:/candidates/(?:[0-9]+|\.\.\.))?|/[0-9]+/candidates/[0-9]+)`"
    r"|(?<!\S)\#/[0-9]+/candidates/[0-9]+(?=$|[\s|])"
    r"|(?<!`)`(?:\#/[0-9]+/candidates/0/reagents|\#/N/candidates/0)`(?!`)"
    r"|`targets/<(?:target|slug)>/context/raw/"
    r"(?:condition/conditions\.csv|askcos/results\.json|yield/raw-predictions\.json)`"
    r"|(?<!`)`targets/<slug>/figures/<image>`(?!`)"
    r"|(?<![\w/])[0-9]+(?:\.[0-9]+)?%/[0-9]+(?:\.[0-9]+)?%(?![0-9%./\\])"
    r"|(?<=[0-9]′)/[0-9]+\b(?!/)"
    r"|(?<![\w/\\])카보닐-/페놀-산염기(?![\w/\\])"
)
PARENT_MARKDOWN_REF = re.compile(
    r"(?<=\]\()\.\./(?P<path>(?:targets/[a-z0-9-]+/)?references/[A-Za-z0-9][A-Za-z0-9._-]*\.md"
    r"|targets/[a-z0-9-]+/research/linked/[0-9]+/[A-Za-z0-9][A-Za-z0-9._-]*\.out)(?=\))"
)
JSON_SOURCE_NOTATION = re.compile(
    r"(?<!\S)(?:JSON 포인터\(\#/배열인덱스/candidates/배열인덱스\)(?=로 표시)"
    r"|report-facts json\(/runs/0/model_version\)(?=에 기록)"
    r"|targets/gefitinib/research/controls/drfp-versions\.json\(/versions/drfp\)(?=에 기록)"
    r"|\#/0/candidates/0\([GL]1\)(?=$|[\s,|])"
    r"|\#/1/candidates/0\([GL]2\)(?=$|[\s,|])"
    r"|\#/2/candidates/0\(L3\)(?=$|[\s,|])"
    r"|\(targets/gefitinib/research/geometry/accessibility-probe\.json, /rdkit_version, /method\)"
    r"(?=$|\s|\.(?=$|\s)))"
)
HUNK = re.compile(r"@@ -(\d+),(\d+) \+(\d+),(\d+) @@")


class ExcerptError(ValueError):
    pass


def require(condition, message):
    if not condition:
        raise ExcerptError(message)


def unique_object(pairs):
    result = dict(pairs)
    require(len(result) == len(pairs), "Duplicate JSON object key.")
    return result


def timestamp_record(time, fields, label):
    require(isinstance(time, dict) and time.keys() == set(fields),
            f"Unsupported {label} timestamps.")
    values = [time[key] for key in fields]
    require(all(type(value) is int and value >= 0 for value in values)
            and values == sorted(values), f"Invalid {label} timestamps.")
    return time


def recorded_variant(model):
    if isinstance(model, dict) and model.get("variant") in APPROVED_VARIANTS:
        variant = model["variant"]
        if model == {**MODEL, "variant": variant}:
            return variant
    return None


def is_known_reasoning_part(part, variant):
    if (variant != "high" or part.get("type") != "reasoning"
            or part.keys() != {"type", "text", "state", "time"}
            or not isinstance(part["text"], str) or part["state"] != {"reasoningField": "reasoning"}):
        return False
    time = part["time"]
    return (isinstance(time, dict) and time.keys() == {"created", "completed"}
            and type(time["created"]) is int and type(time["completed"]) is int
            and 0 <= time["created"] <= time["completed"])


def declared_reference(job, name):
    try:
        manifest = json.loads(source_file(job, MANIFEST).read_bytes(), object_pairs_hook=unique_object)
        if (not isinstance(manifest, dict)
                or manifest.get("format") not in ("solar-report-job", "combined-solar-report-job")
                or type(manifest.get("schema_version")) is not int or manifest["schema_version"] != 1
                or manifest.get("status") != "prepared" or not isinstance(manifest.get("files"), dict)):
            return False
        fingerprint = manifest["files"].get(name)
        if not isinstance(fingerprint, dict) or type(fingerprint.get("bytes")) is not int:
            return False
        path = source_file(job, name)
        data = path.read_bytes()
        return len(data) == fingerprint["bytes"] and sha256(data).hexdigest() == fingerprint.get("sha256")
    except (OSError, ValueError, RuntimeError):
        return False


def public_text(value, job):
    # Mask verified notation for the privacy scan only. Replay uses the original text.
    scan = JSON_SOURCE_NOTATION.sub(lambda match: " " * len(match[0]), value)
    scan = PUBLIC_NOTATION.sub(lambda match: " " * len(match[0]), scan)
    scan = PARENT_MARKDOWN_REF.sub(
        lambda match: " " * len(match[0]) if declared_reference(job, match["path"]) else match[0], scan)
    require(not ABSOLUTE_PATH.search(scan),
            "Potential absolute path in authored text. No excerpt was produced.")


def patch_result(text, metadata, *, single_hunk=False):
    """Apply a recorded report patch to corroborate the tool's edit."""
    files = metadata.get("files") if isinstance(metadata, dict) else None
    require(isinstance(files, list) and len(files) == 1 and isinstance(files[0], dict),
            "Report edit has no single-file patch for corroboration.")
    file = files[0]
    patch = file.get("patch")
    require(file.get("file") == "report.md" and file.get("status") == "modified"
            and isinstance(patch, str), "Unsupported report edit patch.")
    headers = patch.split("\n", 4)
    require(len(headers) == 5 and headers[2:4] == ["--- report.md", "+++ report.md"],
            "Unsupported report edit patch headers.")
    source = text.split("\n")
    output = []
    cursor = old_end = new_end = hunks = 0
    for record in headers[4].removesuffix("\n").split("\n"):
        hunk = HUNK.fullmatch(record)
        if hunk:
            require(not (single_hunk and hunks), "Unsupported multi-hunk whitespace edit.")
            require(cursor == old_end and len(output) == new_end, "Incomplete report edit hunk.")
            start, old_count, new_start, new_count = map(int, hunk.groups())
            require(cursor < start <= len(source) and old_count > 0,
                    "Invalid report edit hunk position.")
            output.extend(source[cursor:start - 1])
            require(len(output) == new_start - 1, "Invalid report edit output position.")
            cursor = start - 1
            old_end = cursor + old_count
            new_end = len(output) + new_count
            hunks += 1
            continue
        require(hunks and record[:1] in {" ", "-", "+"}, "Unsupported report edit hunk record.")
        marker, line = record[0], record[1:]
        if marker in {" ", "-"}:
            require(cursor < old_end and cursor < len(source) and source[cursor] == line,
                    "Report edit patch does not match prior report content.")
            cursor += 1
        if marker in {" ", "+"}:
            output.append(line)
    require(hunks and cursor == old_end and len(output) == new_end,
            "Incomplete report edit patch.")
    return "\n".join(output + source[cursor:])


def replay_edit(text, old, new, metadata, *, replace_all=False):
    require(text is not None and old and old != new, "Invalid report edit inputs or order.")
    position = text.find(old)
    if replace_all:
        require(position >= 0, "Global report edit has no literal match.")
        return text.replace(old, new), "literal-all"
    if position >= 0:
        require(text.find(old, position + 1) < 0, "Ambiguous literal report edit.")
        return text.replace(old, new, 1), "literal"

    old_lines = [line.strip() for line in old.split("\n")]
    lines = text.split("\n")
    trimmed = [line.strip() for line in lines]
    width = len(old_lines)
    matches = [start for start in range(len(lines) - width + 1)
               if trimmed[start:start + width] == old_lines]
    require(len(matches) == 1, "Unsupported report edit with no unique whitespace match.")
    start = matches[0]
    expected = "\n".join(lines[:start] + [new] + lines[start + width:])
    require(expected == patch_result(text, metadata, single_hunk=True),
            "Whitespace edit replay differs from the recorded patch.")
    return expected, "whitespace"


def report_tool_path(value, info, target):
    require(isinstance(value, str) and "\0" not in value, "Unsupported report tool path.")
    path = Path(value)
    if path.is_absolute():
        return path.resolve()
    location = info.get("location")
    directory = location.get("directory") if isinstance(location, dict) else None
    require(value == "report.md" and target.name == "report.md"
            and isinstance(directory, str) and "\0" not in directory, "Unsupported report tool path.")
    cwd = Path(directory)
    require(cwd.is_absolute() and ".." not in cwd.parts and cwd.resolve() == target.parent,
            "Unsupported report tool path.")
    return target


def _replay_authorship(raw, report_bytes, target, *, excerpt_input=None):
    session = json.loads(raw.decode("utf-8"), object_pairs_hook=unique_object)
    require(isinstance(session, dict) and session.keys() == {"info", "messages"}
            and isinstance(session["info"], dict) and isinstance(session["messages"], list),
            "Unsupported OpenCode session export schema.")

    target = target.resolve()
    assistants, skills, actions = [], [], []
    replayed = None
    unchecked_patch = None
    for index, message in enumerate(session["messages"], 1):
        require(isinstance(message, dict) and isinstance(message.get("type"), str)
                and message["type"] in MESSAGE_TYPES, f"Unsupported session message {index}.")
        if message["type"] != "assistant":
            require("model" not in message and "content" not in message,
                    f"Unexpected assistant fields on session message {index}.")
            continue
        model = message.get("model")
        variant = recorded_variant(model)
        require(variant is not None,
                f"Unexpected model metadata on assistant message {index}. "
                "Expected upstage/solar-pro4 with variant default or high.")
        require(not assistants or variant == assistants[0]["model"]["variant"],
                f"Mixed Solar Pro 4 variants on assistant message {index}.")
        time = timestamp_record(message.get("time"), ("created", "streamed", "completed"), "assistant")
        assistants.append({"message_index": index, "model": model, "time": time})
        require(isinstance(message.get("content"), list), "Unsupported assistant content schema.")
        for number, part in enumerate(message["content"], 1):
            if isinstance(part, dict) and is_known_reasoning_part(part, variant):
                continue
            require(isinstance(part, dict) and part.get("type") in ("text", "tool"),
                    "Unsupported assistant content part.")
            if part["type"] == "text":
                continue
            name, state = part.get("name"), part.get("state")
            require(isinstance(name, str) and name in TOOL_NAMES and isinstance(state, dict),
                    f"Unsupported tool schema at message {index}, part {number}.")
            require(state.get("status") in ("completed", "error"), "Unsupported tool status.")
            if state["status"] == "error" or (name not in INPUT_FIELDS and name != "skill"):
                continue

            inputs = state.get("input")
            require(isinstance(inputs, dict), "Unsupported tool input schema.")
            record = {"message_index": index, "part_index": number, "tool": name,
                      "status": "completed"}
            if name == "skill":
                require(inputs.keys() == {"id"} and isinstance(inputs["id"], str),
                        "Unsupported skill input schema.")
                if inputs["id"] == SKILL:
                    record["time"] = timestamp_record(
                        part.get("time"), ("created", "ran", "completed"), "tool")
                    skills.append({**record, "skill": SKILL})
                continue

            fields = INPUT_FIELDS[name]
            optional = {"replaceAll"} if name == "edit" and "replaceAll" in inputs else set()
            replace_all = inputs.get("replaceAll", False)
            require(inputs.keys() == fields | optional and type(replace_all) is bool
                    and all(isinstance(inputs[key], str) for key in fields),
                    f"Unsupported {name} inputs at message {index}, part {number}.")
            if report_tool_path(inputs["path"], session["info"], target) != target:
                continue
            record["time"] = timestamp_record(part.get("time"), ("created", "ran", "completed"), "tool")
            started = record["time"]["ran"]
            overlapping = actions and actions[-1]["time"]["completed"] > started
            literal_match = "literal-all" if replace_all else "literal"
            if overlapping:
                previous = actions[-1]
                require(name == "edit" and previous.get("match") == literal_match
                        and previous["message_index"] == index
                        and previous["time"]["ran"] < started
                        and previous["time"]["completed"] < record["time"]["completed"],
                        "Report tool actions overlap or are out of order.")
                patch_error = ("Overlapping global report edit differs from the recorded patch."
                               if replace_all else "Overlapping literal report edit differs from the recorded patch.")
                if unchecked_patch is not None:
                    require(replayed == patch_result(*unchecked_patch), patch_error)
            unchecked_patch = None
            if excerpt_input is not None:
                record["input"] = excerpt_input(inputs, fields - {"path"}, target.parent)
            if name == "write":
                replayed = inputs["content"]
            else:
                before, metadata = replayed, state.get("metadata")
                replayed, record["match"] = replay_edit(
                    before, inputs["oldString"], inputs["newString"], metadata,
                    replace_all=replace_all)
                if overlapping:
                    require(record["match"] == literal_match, "Report tool actions overlap or are out of order.")
                    require(replayed == patch_result(before, metadata), patch_error)
                else:
                    # Retain the prior edit's inputs for patch verification if the next edit overlaps.
                    unchecked_patch = (before, metadata)
            actions.append(record)

    require(assistants, "No assistant model metadata found.")
    require(skills, "No completed synthesis-report skill invocation found.")
    require(actions and actions[0]["tool"] == "write", "No initial write on the exact authored report path.")
    require(any(skill["time"]["completed"] <= actions[0]["time"]["ran"] for skill in skills),
            "No completed synthesis-report skill invocation before the first report write.")
    require(replayed.encode("utf-8") == report_bytes, "Replay bytes differ from the supplied Markdown.")
    verification = {
        "session_sha256": sha256(raw).hexdigest(),
        "report_sha256": sha256(report_bytes).hexdigest(),
        "replay": "utf8-byte-exact",
        "assistant_messages": assistants,
        "skill_invocations": skills,
    }
    return verification, actions


def verify_authorship(raw, report_bytes, target):
    """Verify local byte-exact authorship and return metadata only."""
    verification, actions = _replay_authorship(raw, report_bytes, target)
    return {
        "schema": "opencode-authorship-verification-v1",
        **verification,
        "report_action_count": len(actions),
    }


def export_excerpt(raw, report_bytes, authored_report):
    def checked_input(inputs, text_fields, job):
        for key in text_fields:
            public_text(inputs[key], job)
        return {"path": "report.md", **{key: value for key, value in inputs.items() if key != "path"}}

    verification, actions = _replay_authorship(raw, report_bytes, authored_report, excerpt_input=checked_input)
    return {
        "schema": "opencode-authorship-excerpt-v1",
        "description": "Derived privacy-filtered excerpt of a local OpenCode session export.",
        "scope": "Replays recorded report tool inputs and reports local model metadata. Provider identity is unauthenticated.",
        "session_sha256": verification["session_sha256"],
        "report_sha256": verification["report_sha256"],
        "report_path": "report.md",
        "replay": verification["replay"],
        "assistant_messages": verification["assistant_messages"],
        "skill_invocations": verification["skill_invocations"],
        "report_actions": actions,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--session", required=True, type=Path, help="Local OpenCode session-export.json")
    parser.add_argument("--report", required=True, type=Path, help="Markdown bytes to verify")
    parser.add_argument("--authored-report", type=Path,
                        help="Exact tool target path when --report supplies a separate snapshot")
    parser.add_argument("--out", required=True, type=Path, help="New excerpt JSON file")
    args = parser.parse_args()
    try:
        excerpt = export_excerpt(args.session.read_bytes(), args.report.read_bytes(),
                                 args.authored_report or args.report)
        data = (json.dumps(excerpt, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
        with args.out.open("xb") as stream:
            stream.write(data)
    except ExcerptError as error:
        print(f"Authorship excerpt: {error}", file=sys.stderr)
        return 1
    except (UnicodeError, json.JSONDecodeError):
        print("Authorship excerpt: Invalid UTF-8 or JSON.", file=sys.stderr)
        return 1
    except FileExistsError:
        print("Authorship excerpt: Output file already exists.", file=sys.stderr)
        return 1
    except OSError:
        print("Authorship excerpt: Could not access an input or output file.", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
