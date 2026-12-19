"""Prepare and verify a fresh OpenCode 2.0.18 Solar report run."""

import argparse
from datetime import datetime, timezone
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import signal
import subprocess
import sys
from tempfile import TemporaryDirectory
import time

if __name__ == "__main__":
    sys.dont_write_bytecode = True

if __package__:
    from .export_authorship_excerpt import APPROVED_VARIANTS, SKILL, verify_authorship, report_tool_path
    from .prepare_combined_solar_job import MANIFEST, REPORT, checked_path, source_file
    from .prepare_solar_job import PICTURE_TYPES, Snapshot, load_object, object_fields, require, safe_relative
    from .verify_solar_inputs import verify
else:
    from export_authorship_excerpt import APPROVED_VARIANTS, SKILL, verify_authorship, report_tool_path
    from prepare_combined_solar_job import MANIFEST, REPORT, checked_path, source_file
    from prepare_solar_job import PICTURE_TYPES, Snapshot, load_object, object_fields, require, safe_relative
    from verify_solar_inputs import verify


SCRIPTS = Path(__file__).resolve().parent
VERSION = "2.0.18"
VERSION_OUTPUTS = (VERSION, f"opencode v{VERSION}")


def set_harness_version(version):
    """Accept a native OpenCode build other than the pinned VERSION.

    Only the pinned build is verified. A substitute is recorded in the run's
    protocol as required_harness_version so the report states what it used.
    """
    global VERSION, VERSION_OUTPUTS
    VERSION = version
    VERSION_OUTPUTS = (version, f"opencode v{version}")


MODEL = "upstage/solar-pro4"
TEMPERATURE = 0.2
AGENT = "synthesis-writer"
CONFIG = "opencode.json"
WRAPPERS = ("verify_inputs.py", "check_report.py")
CONFIG_NAMES = {CONFIG, "opencode.jsonc", ".opencode"}
RESERVED = CONFIG_NAMES | set(WRAPPERS) | {REPORT, ".git"}
CONFIG_ENV = {"OPENCODE_CONFIG", "OPENCODE_CONFIG_DIR", "OPENCODE_CONFIG_CONTENT"}
SHELL_META = re.compile(r'[&|<>;^%!$`()\[\]{}"\r\n\x00]')
CHECKER_FILES = ("run_solar_writer.py", "check_report.py", "export_report.py", "export_pdf.ps1",
                 "verify_solar_inputs.py", "prepare_solar_job.py", "prepare_combined_solar_job.py", "condition_display.py",
                 "validate_evidence.py", "export_authorship_excerpt.py")
CHECKER_DIR = "checker"
RESEARCH_FACTS = "report-facts/research-facts.json"
OPENCODE_READ_LINE_LIMIT = 2_000
PROMPT = (
    "Your first tool call must invoke the skill tool with name synthesis-report. "
    "A completed skill invocation is required before writing; reading its file alone is not that invocation. "
    "Then follow the root task.md. This is a fresh writing session. "
    "The shell already starts in the job root. Read task.md directly; directory listing is unnecessary. "
    "Use only current declared inputs. Invoke the shell tool with the exact command "
    "python -B verify_inputs.py first, with no cd, shell prefix, chaining, or extra arguments. "
    "Use the root report.md as the only output, then run python -B check_report.py "
    "as that exact shell command, without arguments or a shell prefix, and fix your own report until the supplied check passes. "
    "After the first passing check, locate a declared references/draft-review.md in job-manifest.json, "
    "read that exact declared file and follow its same-session review before finishing. "
    "For combined jobs, one declared copy of that guide is sufficient; its current draft means root report.md. "
    "Read the whole current draft, reread the guide's declared evidence sections, correct supported issues, "
    "then run a new python -B check_report.py even when no edit was needed. "
    "Only edit a passage when the review identifies a concrete, evidence-supported correction. "
    "If no correction is needed, do not call edit; run the final check and finish. Never submit an edit "
    "whose old and new text are identical. "
    "Read declared report-facts first when available. Follow every truncated-read continuation offset "
    "until the required input is fully read; an omitted tail is not absent evidence. "
    "For diagnostic_only jobs, write only the submitted input, observed failure, downstream not-run stages "
    "and corrective next step in one or two pages; omit synthesis tables and empty analysis chapters. "
    "Use separate Parrot and ASKCOS tables with rank 1 for every step, at most two optional alternatives total. "
    "Keep SMILES and JSON locators in single-line backtick spans; keep HTTP(S) citations outside code. "
    "Before checking, compare every bond-change description with the declared structure facts and figure. "
    "In the conditions section, present candidate components in the required tables only; "
    "do not repeat or group step-specific solvents, bases or copper identities in prose. "
    "Keep Parrot's explicit slots separate from ASKCOS's unassigned roles, including in conclusions. "
    "For geometry, distinguish the conformers used for numerical comparison from the conformer IDs of the images; "
    "give the probe formula once without paraphrasing its vector direction. "
    "Prediction/measurement differences have an unverified cause unless the declared evidence establishes one. "
    "State the actual yield-model inputs, including whether conditions and scale were supplied, "
    "and distinguish completed raw inference from applicability and validated yield. "
    "Write a chemistry report for the reader, not a narration of these writing instructions. "
    "For synthesis assessments supported by route evidence, use the skill's four-row supplementary-criteria table with each criterion's "
    "selection reason and evidence limits; do not replace this with another summary of results. "
    "Attribute geometry distances to the declared calculation tool separately from image rendering. "
    "For historical harness comparisons, state all declared parity limits, including unverified wire requests. "
    "When supplied, reread literature_crosswalk immediately before its table and copy source_cell and conditions_cell "
    "exactly, without translation or punctuation changes. Use yield_input_distinction.current_generic_percent for "
    "the current exploratory percentage table, not normalized diagnostic predictions. Use physical_control's "
    "named estimated/measured pairs for its substance; do not substitute values from adjacent raw records. "
    "Do not rerun inference, use prior "
    "reports or child task instructions, or copy instructions into the report."
)
CORRECTION_PROMPT = (
    "Continue as the author of the current root report.md in this same job. "
    "Read the root task.md and current report.md. Run python -B verify_inputs.py and then "
    "python -B check_report.py, each as an exact shell command without arguments or a prefix. "
    "Correct the reported Markdown citation formatting in report.md. Use clickable HTTP(S) citations "
    "and literal local paths or locators. Preserve the evidence and consult only current declared sources. "
    "Perform the draft and source review specified by the task and bundled skill, following any truncated "
    "reads to completion. Edit only report.md and run a fresh python -B check_report.py before finishing."
)


def digest(data):
    return sha256(data).hexdigest()


def write_new(path, data):
    with path.open("xb") as stream:
        stream.write(data)


def write_json(path, data):
    write_new(path, (json.dumps(data, indent=2) + "\n").encode("utf-8"))


def declared_file(job, files, name):
    name = safe_relative(name)
    require(name in files, f"Missing declared input: {name}")
    return source_file(job, name)


def writer_input(name):
    parts = name.casefold().split("/")
    return (name == "task.md" or parts[-1] != "task.md") and ("raw", "merge-input") not in zip(parts, parts[1:])


def check_research_readability(job, manifest):
    sections = manifest.get("research_sections", [])
    require(isinstance(sections, list), "Expected research_sections to be a list of declared paths")
    files = manifest["files"]
    for name in sections:
        raw = declared_file(job, files, name).read_bytes()
        fingerprint = files[name]
        require(len(raw) == fingerprint["bytes"] and digest(raw) == fingerprint["sha256"].lower(),
                f"{name}: research section fingerprint mismatch")
        for number, line in enumerate(raw.decode("utf-8-sig").split("\n"), 1):
            units = len(line.removesuffix("\r").encode("utf-16-le")) // 2
            require(units < OPENCODE_READ_LINE_LIMIT,
                    f"{name}:{number} reaches OpenCode's 2,000-character read limit. "
                    "Re-prepare enriched with --section-format pretty.")


def required_images(job, manifest, additional, *, include_all_supplements=False):
    files = manifest["files"]
    diagnostic = manifest.get("job_mode") == "diagnostic_only"
    if manifest["format"] == "combined-solar-report-job":
        targets = manifest.get("targets")
        require(isinstance(targets, dict) and len(targets) >= 2, "Combined job requires at least two targets")
        figure_names = []
        for slug, target in targets.items():
            require(isinstance(target, dict) and safe_relative(slug) == slug and "/" not in slug,
                    "Invalid combined target entry")
            name = f"targets/{slug}/figures/manifest.json"
            require(target.get("figure_manifest") == name, "Unexpected combined figure manifest path")
            figure_names.append(name)
    else:
        require(manifest.get("job_mode") in ("report", "diagnostic_only"), "Unknown single-target job mode")
        require(manifest.get("figure_manifest") == "figures/manifest.json", "Unexpected figure manifest path")
        figure_names = [manifest["figure_manifest"]]

    images = []
    for name in figure_names:
        figures = load_object(declared_file(job, files, name))
        require("target" in figures and isinstance(figures.get("steps"), list)
                and isinstance(figures.get("outputs"), dict), "Invalid figure manifest")
        target, steps = figures["target"], figures["steps"]
        if diagnostic:
            require(target is None and not steps, "Diagnostic job must not declare route figures")
        else:
            require(isinstance(target, dict), "Report job is missing its target figure")
            for entry in [target, *steps]:
                require(isinstance(entry, dict), "Invalid figure entry")
                image = safe_relative(entry.get("image"))
                image_path = (Path(name).parent / image).as_posix()
                source = declared_file(job, files, image_path)
                require(source.suffix.lower() in PICTURE_TYPES
                        and figures["outputs"].get(image) == files[image_path]["sha256"],
                        f"Figure hash or type mismatch: {image_path}")
                require(image_path not in images, f"Figure path serves multiple target or step entries: {image_path}")
                images.append(image_path)
    supplemental_options = []
    if RESEARCH_FACTS in files:
        path = declared_file(job, files, RESEARCH_FACTS)
        raw = path.read_bytes()
        fingerprint = files[RESEARCH_FACTS]
        require(len(raw) == fingerprint["bytes"] and digest(raw) == fingerprint["sha256"].lower(),
                "Research facts index fingerprint mismatch")
        index = json.loads(raw, object_pairs_hook=object_fields)
        require(isinstance(index, dict), "Invalid research facts index")
        entries = index.get("additional_analysis_figures", [])
        require(isinstance(entries, list) and all(isinstance(entry, dict) for entry in entries),
                "Invalid research facts additional_analysis_figures")
        supplemental_options.extend(safe_relative(entry.get("image")) for entry in entries)
    else:
        supplemental_options.extend(name for name in files
                                    if name.startswith("research/") and Path(name).suffix.lower() in PICTURE_TYPES)
    supplemental_options = list(dict.fromkeys(supplemental_options))
    for name in supplemental_options:
        path = declared_file(job, files, name)
        require(path.suffix.lower() in PICTURE_TYPES and writer_input(name),
                f"Invalid supplemental image: {name}")
    supplements = supplemental_options if include_all_supplements else list(dict.fromkeys(additional))
    require(set(supplements) <= set(supplemental_options),
            "Selected supplemental images must be declared in research facts")
    require(not diagnostic or not supplements, "Diagnostic jobs cannot require supplemental images")
    for name in supplements:
        images.append(name)
    return list(dict.fromkeys(images)), diagnostic


def check_output(job, required, diagnostic, check_pdf):
    """Wrapper entry point used with the exact no-argument shell command."""
    if __package__:
        from .check_report import main as check
        from .export_report import export_pdf, markdown_document, report_image_paths
    else:
        from check_report import main as check
        from export_report import export_pdf, markdown_document, report_image_paths

    try:
        report = source_file(job, REPORT)
        files = load_object(source_file(job, MANIFEST))["files"]
        text = report.read_bytes().decode("utf-8-sig")
        for name in report_image_paths(text):
            require(not diagnostic, "Diagnostic report must not include images")
            require(writer_input(name) and declared_file(job, files, name).suffix.lower() in PICTURE_TYPES,
                    f"Report image is outside the allowed image inventory: {name}")
        args = ["--markdown", str(report)]
        for name in required:
            args.extend(["--required-image", name])
        code = check(args)
        if code:
            return code
        if check_pdf:
            with TemporaryDirectory(prefix="solar-layout-") as directory:
                docx = Path(directory) / "layout.docx"
                markdown_document(text, report, False).save(docx)
                pages = export_pdf(docx, docx.with_suffix(".pdf"))
            print(f"FORMAT AND LAYOUT PASS: {pages}/20 pages. Scientific review is separate.")
        else:
            print("FORMAT PASS: required images checked. PDF layout review is separate.")
    except (OSError, ValueError, RuntimeError) as error:
        print(f"Solar report check failed: {error}", file=sys.stderr)
        return 1
    return 0


def make_config(job, manifest, variant):
    specification = MODEL if variant == "default" else f"{MODEL}#{variant}"
    rules = [{"action": "*", "resource": "*", "effect": "deny"}]
    readable = [MANIFEST, *WRAPPERS, REPORT, *(name for name in manifest["files"] if writer_input(name))]
    rules.extend({"action": "read", "resource": name, "effect": "allow"} for name in readable)
    rules.extend([
        {"action": "skill", "resource": SKILL, "effect": "allow"},
        {"action": "edit", "resource": REPORT, "effect": "allow"},
    ])
    for name in WRAPPERS:
        path = job / name
        spellings = {name}
        for value in (str(path), path.as_posix()):
            if not SHELL_META.search(value):
                spellings.add(f'"{value}"')
                if not any(character.isspace() for character in value):
                    spellings.add(value)
        rules.extend({"action": "shell", "resource": f"python -B {value}", "effect": "allow"}
                     for value in sorted(spellings))
    return {
        "model": specification, "default_agent": AGENT, "warming": False, "compaction": {"auto": False},
        "providers": {"upstage": {"models": {"solar-pro4": {"body": {"temperature": TEMPERATURE}}}}},
        "skills": [(job / manifest["skill"]).parents[1].as_posix()],
        "agents": {
            AGENT: {"description": "Writes a report from verified job inputs", "mode": "primary",
                    "model": specification, "system": PROMPT, "permissions": rules, "steps": 120},
            **{name: {"model": specification} for name in ("title", "summary", "compaction")},
        },
    }


def prepare(source, out, variant, additional, check_pdf):
    source = checked_path(source).resolve(strict=True)
    out = checked_path(out, allow_missing=True)
    require(source.is_dir() and not os.path.lexists(out) and not out.is_relative_to(source),
            "Use a prepared source job and a new output directory outside it")
    require(not any(os.path.lexists(source / name) for name in RESERVED),
            "Source job already contains a report, configuration, or a runtime wrapper")
    for parent in out.parents:
        require(not any(os.path.lexists(parent / name) for name in CONFIG_NAMES),
                "Output directory would inherit an existing OpenCode project configuration")
    manifest_path = source_file(source, MANIFEST)
    raw = manifest_path.read_bytes()
    verified = verify(source)
    manifest = json.loads(raw, object_pairs_hook=object_fields)
    require(manifest_path.read_bytes() == raw, "Source manifest changed while verifying")
    files = manifest["files"]
    require(manifest.get("task") == "task.md" and "task.md" in files
            and manifest.get("requested_output") == REPORT
            and manifest.get("requested_model") == "Solar Pro 4" and manifest.get("max_pdf_pages") == 20,
            "Unexpected prepared writer task settings")
    require(Path(manifest["skill"]).parts[-3:] == ("skills", "synthesis-report", "SKILL.md"),
            "Expected a canonical bundled skill")
    require(not any(RESERVED.intersection(part.casefold() for part in name.split("/")) for name in files),
            "Declared inputs contain reserved runtime paths")
    check_research_readability(source, manifest)
    images, diagnostic = required_images(source, manifest, additional)

    out.mkdir(parents=True, exist_ok=False)
    job = out / "job"
    job.mkdir()
    snapshot = Snapshot(job)
    for name, fingerprint in files.items():
        snapshot.copy(source_file(source, name), name, expected_size=fingerprint["bytes"],
                      expected_hash=fingerprint["sha256"].lower())
    write_new(job / MANIFEST, raw)
    require(verify(job) == verified, "Runtime job input verification failed")
    checker = out / CHECKER_DIR
    checker.mkdir()
    source_hashes = {}
    for name in CHECKER_FILES:
        data = source_file(SCRIPTS, name).read_bytes()
        write_new(checker / name, data)
        source_hashes[name] = digest(data)
    prelude = ("import sys\nfrom pathlib import Path\nsys.dont_write_bytecode = True\n"
               "root = Path(__file__).resolve().parent\n"
               f"sys.path.insert(0, str(root.parent / {CHECKER_DIR!r}))\n"
               "if len(sys.argv) != 1:\n    raise SystemExit('Run this job wrapper without arguments.')\n")
    verify_wrapper = prelude + 'from verify_solar_inputs import main\nraise SystemExit(main(["--job", str(root)]))\n'
    check_wrapper = (prelude + "from run_solar_writer import check_output\n"
                     f"raise SystemExit(check_output(root, {images!r}, {diagnostic!r}, {check_pdf!r}))\n")
    write_new(job / WRAPPERS[0], verify_wrapper.encode("utf-8"))
    write_new(job / WRAPPERS[1], check_wrapper.encode("utf-8"))
    write_json(job / CONFIG, make_config(job, manifest, variant))
    write_new(out / "prompt.txt", PROMPT.encode("utf-8"))
    helpers = {name: digest(source_file(job, name).read_bytes()) for name in (*WRAPPERS, CONFIG)}
    protocol = {
        "harness": "OpenCode", "required_harness_version": VERSION,
        "requested_model": MODEL, "requested_variant": variant, "standalone": True,
        "requested_temperature": TEMPERATURE,
        "job_manifest_sha256": digest(raw), "skill_sha256": verified["skill_sha256"],
        "verified_files": verified["verified_files"], "required_images": images,
        "pdf_layout_check": check_pdf, "runtime_helpers_sha256": helpers,
        "checker_source_sha256": source_hashes,
        "prompt_sha256": digest(PROMPT.encode("utf-8")),
    }
    return job, out, protocol


def stop_owned(process):
    if process.poll() is not None:
        return
    if os.name == "nt":
        try:
            subprocess.run(["taskkill.exe", "/PID", str(process.pid), "/T", "/F"],
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=10, check=False)
        except (OSError, subprocess.TimeoutExpired):
            pass
    else:
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
    if process.poll() is None:
        process.kill()
    process.wait(timeout=10)


def rate_limit_event(data):
    for line in data.splitlines():
        try:
            event = json.loads(line, object_pairs_hook=object_fields)
        except (ValueError, UnicodeDecodeError):
            continue
        error = event.get("error") if isinstance(event, dict) else None
        response = error.get("response") if isinstance(error, dict) else None
        if (event.get("type") == "retry" and isinstance(error, dict)
                and (error.get("status") == 429 or (isinstance(response, dict) and response.get("status") == 429))):
            return event
    return None


def logged(command, job, out, stdout_name, stderr_name, timeout, env, *, stop_on_rate_limit=False):
    start = time.monotonic()
    with (out / stdout_name).open("xb") as stdout, (out / stderr_name).open("xb") as stderr:
        process = subprocess.Popen(command, cwd=job, env=env, stdout=stdout, stderr=stderr,
                                   start_new_session=os.name != "nt")
        status = "exited"
        matched = None
        cursor = 0
        pending = b""
        deadline = start + timeout
        try:
            while process.poll() is None:
                if stop_on_rate_limit:
                    with (out / stdout_name).open("rb") as stream:
                        stream.seek(cursor)
                        pending += stream.read()
                        cursor = stream.tell()
                    matched = rate_limit_event(pending)
                    if matched:
                        status = "rate_limited"
                        stop_owned(process)
                        break
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    status = "timeout"
                    stop_owned(process)
                    break
                time.sleep(min(0.05, remaining))
            if stop_on_rate_limit and matched is None:
                with (out / stdout_name).open("rb") as stream:
                    stream.seek(cursor)
                    pending += stream.read()
                matched = rate_limit_event(pending)
                if matched:
                    status = "rate_limited"
        except KeyboardInterrupt:
            status = "interrupted"
            stop_owned(process)
    return {"status": status, "returncode": process.returncode,
            "elapsed_seconds": round(time.monotonic() - start, 3),
            **({"rate_limit_event": matched} if matched else {})}


def session_id(events):
    sessions = set()
    has_error = False
    with events.open(encoding="utf-8-sig") as stream:
        for line in stream:
            if line.strip():
                event = json.loads(line, object_pairs_hook=object_fields)
                name = event.get("sessionID") if isinstance(event, dict) else None
                require(isinstance(name, str) and re.fullmatch(r"ses_[a-zA-Z0-9_-]+", name),
                        "Unexpected OpenCode event session identity")
                sessions.add(name)
                has_error |= event.get("type") == "error"
    require(len(sessions) == 1, "Expected exactly one new OpenCode session in the run log")
    return sessions.pop(), has_error


def verify_runtime(job, protocol):
    require(digest(source_file(job, MANIFEST).read_bytes()) == protocol["job_manifest_sha256"],
            "Runtime job manifest changed")
    require(all(digest(source_file(job, name).read_bytes()) == value
                for name, value in protocol["runtime_helpers_sha256"].items()),
            "Runtime helper or configuration changed")
    checker = job.parent / CHECKER_DIR
    require(all(digest(source_file(checker, name).read_bytes()) == value
                for name, value in protocol["checker_source_sha256"].items()),
            "Staged checker source changed during the run")


def replay_session(raw, report, job, session, variant):
    path = job / REPORT
    transcript = json.loads(raw, object_pairs_hook=object_fields)
    require(isinstance(transcript, dict), "Unsupported OpenCode session export schema.")
    info = transcript.get("info")
    require(isinstance(info, dict) and info.get("id") == session
            and isinstance(info.get("location"), dict)
            and isinstance(info["location"].get("directory"), str)
            and Path(info["location"]["directory"]) == job, "Export session or job identity mismatch")
    excerpt = verify_authorship(raw, report, path)
    require(all(row["model"]["variant"] == variant for row in excerpt["assistant_messages"]),
            "Recorded assistant variant differs from the requested variant")
    messages = transcript["messages"]
    expected_skill = (job / load_object(source_file(job, MANIFEST))["skill"]).parent
    for occurrence in excerpt["skill_invocations"]:
        metadata = messages[occurrence["message_index"] - 1]["content"][occurrence["part_index"] - 1][
            "state"].get("metadata")
        require(isinstance(metadata, dict) and metadata.get("name") == SKILL
                and isinstance(metadata.get("directory"), str)
                and Path(metadata["directory"]) == expected_skill, "Recorded skill location differs from the bundled skill")
    for message in messages:
        for part in message.get("content", []):
            if part.get("type") == "tool" and part["name"] in {"write", "edit"}:
                state = part["state"]
                if state["status"] == "completed":
                    require(report_tool_path(state["input"]["path"], info, path) == path,
                            "Recorded successful write or edit outside the runtime report")
    return messages, excerpt


def stopped_normally(messages, has_error):
    assistants = [message for message in messages if message["type"] == "assistant"]
    return (not has_error and messages[-1].get("type") == "idle" and messages[-1].get("outcome") == "succeeded"
            and assistants[-1].get("finish") == assistants[-1].get("rawFinish") == "stop"
            and all(not message.get("error") and message.get("agent") == AGENT for message in assistants))


def verify_correction_turn(messages, preceding, prompt=CORRECTION_PROMPT):
    require(messages[:len(preceding)] == preceding and len(messages) > len(preceding),
            "Correction export did not extend the verified session history")
    continuation = messages[len(preceding):]
    marker = None
    # Native 2.0.18 can record a no-op agent selection before a resumed user turn.
    # Permit exactly this bounded record, never a change of agent or extra history.
    if continuation[0].get("type") == "agent-switched":
        marker = continuation.pop(0)
        require(marker.keys() == {"type", "id", "time", "agent", "previous"}
                and marker["agent"] == marker["previous"] == AGENT
                and isinstance(marker["id"], str) and re.fullmatch(r"msg_[a-zA-Z0-9_-]+", marker["id"])
                and isinstance(marker["time"], dict) and type(marker["time"].get("created")) is int
                and all(message.get("id") != marker["id"] for message in preceding),
                "Correction export contains an unexpected agent selection")
    require(bool(continuation), "Correction export lacks a user turn")
    user, *replies = continuation
    # OpenCode 2.0.18 may retain the surrounding quotes of a positional prompt.
    submitted_texts = (prompt, f'"{prompt}"')
    require(user.keys() == {"type", "id", "text", "time", "files"}
            and user["type"] == "user" and user["text"] in submitted_texts and user["files"] == []
            and isinstance(user["id"], str) and re.fullmatch(r"msg_[a-zA-Z0-9_-]+", user["id"])
            and isinstance(user["time"], dict) and type(user["time"].get("created")) is int
            and (marker is None or (user["id"] != marker["id"]
                                   and user["time"]["created"] >= marker["time"]["created"]))
            and all(message.get("id") != user["id"] for message in preceding),
            "Correction export did not begin with the exact submitted user turn")
    require(len(replies) >= 2 and replies[-1]["type"] == "idle"
            and all(message["type"] == "assistant" for message in replies[:-1]),
            "Correction export contains missing replies or intervening turns")


def correction_eligible(attempt, final):
    if (final["status"] != "exited" or final["returncode"] != 1
            or (attempt / "final-check.stderr.log").read_bytes()):
        return False
    try:
        result = json.loads((attempt / "final-check.log").read_bytes(), object_pairs_hook=object_fields)
    except ValueError:
        return False
    # This checker diagnostic is strictly about citation syntax. Unknown diagnostics fail closed.
    return (isinstance(result, dict)
            and result.keys() == {"status", "minimum_images", "image_count", "coded_link_lines", "error"}
            and result["status"] == "fail" and result["minimum_images"] == 0 and result["image_count"] is None
            and isinstance(result["error"], str)
            and isinstance(result["coded_link_lines"], list) and bool(result["coded_link_lines"])
            and all(type(line) is int and line > 0 for line in result["coded_link_lines"]))


REVIEW_PROMPT = (
    "Begin the same-session draft review now. First read the whole current root report.md. "
    "Then read job-manifest.json and one declared references/draft-review.md. "
    "For a synthesis report, use the actual manifest-declared paths and fully read each listed section that is declared "
    "before editing or checking. The section basenames are chemical_interpretation.json, structure_class_facts.json, "
    "required_model_results.json, "
    "target_physical_properties.json, physical_control.json, required_method_sources.json, harness_comparison.json, "
    "approach_geometry.json, supplementary_assessment.json, and yield_input_distinction.json. "
    "For an absent section, use available declared evidence for the claim. "
    "For a diagnostic_only job, reread the declared evidence for the failure, downstream stages not run, "
    "and the corrective next step in place of the synthesis sections. "
    "Use actual read-tool continuation offsets until each file is complete. Use only this job's declared inputs "
    "and current draft. Do not access earlier reports or sessions. "
    "Compare the draft's facts, methods, sources, uncertainty and Korean prose against the evidence. "
    "Remove copied writer instructions. "
    "Edit only supported passages of the current report.md. Do not rewrite the whole report. "
    "Run the exact shell command python -B check_report.py after the review, even if no edit was needed. "
    "Fix any checker failures and run a fresh final check. Format success is not scientific approval."
)


def require_review_guide(job):
    files = load_object(source_file(job, MANIFEST))["files"]
    names = [name for name in files if name.split("/")[-2:] == ["references", "draft-review.md"]
             and writer_input(name)]
    require(bool(names), "Draft review requires a declared readable review guide")
    for name in names:
        raw = declared_file(job, files, name).read_bytes()
        require(len(raw) == files[name]["bytes"] and digest(raw) == files[name]["sha256"].lower(),
                "Draft review guide fingerprint mismatch")
        require(bool(raw.decode("utf-8-sig").strip()), "Draft review guide is empty")


def run_writer(exe, job, out, protocol, timeout, *, correction_attempts=0, review_draft=False):
    require(correction_attempts in (0, 1, 2), "Allow at most two correction attempts")
    require(type(review_draft) is bool, "Review draft must be boolean")
    continued = bool(correction_attempts or review_draft)
    if review_draft:
        require_review_guide(job)
    env = {**os.environ, "PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8",
           "PATH": str(Path(sys.executable).parent) + os.pathsep + os.environ.get("PATH", "")}
    deadline = time.monotonic() + timeout

    def run(command, destination, stdout, stderr, limit):
        if continued:
            limit = min(limit, deadline - time.monotonic())
            require(limit > 0, "OpenCode writer time budget exhausted")
        return logged(command, job, destination, stdout, stderr, limit, env,
                      stop_on_rate_limit=stdout == "events.jsonl")

    version = run([exe, "--version"], out, "version.log", "version.stderr.log", 15)
    require(version["status"] == "exited" and version["returncode"] == 0
            and (out / "version.log").read_text(encoding="utf-8-sig").strip() in VERSION_OUTPUTS,
            f"Expected OpenCode {VERSION}")
    verify_runtime(job, protocol)
    path = job / REPORT
    require(not os.path.lexists(path), "Runtime report already exists before generation")
    variant = protocol["requested_variant"]
    model = MODEL if variant == "default" else f"{MODEL}#{variant}"
    command = [exe, "run", "--standalone", "--model", model, "--agent", AGENT, "--format", "json"]
    session, messages = None, []
    next_prompt = None
    review_started = False
    corrections_used = 0
    for index in range(correction_attempts + 1 + int(review_draft)):
        attempt = out
        if continued:
            attempt = out / f"attempt-{index + 1:02d}"
            attempt.mkdir()
        if session is None:
            arguments = ["--title", "Solar synthesis report", PROMPT]
        else:
            arguments = ["--session", session, next_prompt]
            write_new(attempt / "prompt.txt", next_prompt.encode("utf-8"))
        process = run([*command, *arguments], attempt, "events.jsonl", "stderr.log", timeout)
        if process["status"] == "rate_limited":
            write_json(attempt / "process.json", process)
            event_path = attempt / "events.jsonl"
            write_json(out / "attempt-status.json", {
                "schema": "writer-attempt-status-v1", "status": "blocked_provider_rate_limit",
                "open_code_version": VERSION, "requested_model": MODEL,
                "source_job_manifest_sha256": protocol["job_manifest_sha256"],
                "skill_sha256": protocol["skill_sha256"], "retry_events": 1,
                "http_status": 429, "error_type": "too_many_requests",
                "report_created": os.path.lexists(path), "generation_manifest_created": False,
                "event_log": {"path": event_path.relative_to(out).as_posix(),
                              "sha256": digest(event_path.read_bytes()), "bytes": event_path.stat().st_size},
                "runner": str(Path(__file__).resolve()),
                "next": "Stop further provider retries until the rate limit resets.",
            })
            return True
        report = source_file(job, REPORT).read_bytes() if os.path.lexists(path) else None
        if report is not None:
            write_new(attempt / "report-original.md", report)
            process["report_sha256"] = digest(report)
        write_json(attempt / "process.json", process)
        require(process["status"] == "exited" and process["returncode"] == 0 and report,
                "OpenCode run did not exit successfully with a report. See the run logs.")
        verify_runtime(job, protocol)
        recorded_session, has_error = session_id(attempt / "events.jsonl")
        require(session is None or recorded_session == session, "Correction changed OpenCode session identity")
        session = recorded_session
        result = run([exe, "session", "export", "--standalone", session], attempt,
                     "session-export.json", "session-export.stderr.log", 120)
        require(result["status"] == "exited" and result["returncode"] == 0, "OpenCode session export failed")
        raw = (attempt / "session-export.json").read_bytes()
        preceding = messages
        messages, excerpt = replay_session(raw, report, job, session, variant)
        if index:
            verify_correction_turn(messages, preceding, next_prompt)
            require(stopped_normally(messages, has_error),
                    "Correction did not record a normal stop by the requested agent")

        verify_runtime(job, protocol)
        verified = verify(job)
        require(verified["skill_sha256"] == protocol["skill_sha256"], "Bundled skill changed")
        final = run([sys.executable, "-B", job / WRAPPERS[1]], attempt, "final-check.log",
                    "final-check.stderr.log", 180 if protocol["pdf_layout_check"] else 30)
        require(source_file(job, REPORT).read_bytes() == report, "Report changed after the run")
        verify_runtime(job, protocol)
        require(verify(job) == verified, "Declared job inputs changed during the final check")
        if final["status"] == "exited" and final["returncode"] == 0:
            if review_draft and not review_started:
                require(stopped_normally(messages, has_error), "Draft did not record a normal stop before review")
                review_started = True
                next_prompt = REVIEW_PROMPT
                continue
            break
        require(corrections_used < correction_attempts and stopped_normally(messages, has_error)
                and correction_eligible(attempt, final),
                "Final report check failed")
        corrections_used += 1
        next_prompt = CORRECTION_PROMPT
        require(time.monotonic() < deadline, "OpenCode writer time budget exhausted")

    if continued:
        require(time.monotonic() < deadline, "OpenCode writer time budget exhausted")
        write_new(out / "report-original.md", report)
        write_new(out / "session-export.json", raw)
    if __package__:
        from .export_report import WRITER_GENERATION_SCHEMA, report_image_paths
    else:
        from export_report import WRITER_GENERATION_SCHEMA, report_image_paths

    files = load_object(source_file(job, MANIFEST))["files"]
    image_hashes = {name: files[name]["sha256"] for name in report_image_paths(report.decode("utf-8-sig"))}
    generation = {
        "schema": WRITER_GENERATION_SCHEMA, "model": MODEL, "variants": [variant], "session": session,
        "markdown_sha256": excerpt["report_sha256"], "transcript_path": "session-export.json",
        "transcript_sha256": excerpt["session_sha256"], "image_sha256": image_hashes,
        "assistant_messages_checked": len(excerpt["assistant_messages"]),
        "skill_invocation": "completed", "declared_input_hashes_verified": verified["verified_files"],
        "writer_input_verification_order": "not_checked",
        "pdf_layout_check": "passed" if protocol["pdf_layout_check"] else "not_run",
        "scientific_review": "pending",
        "publication_review_required": True,
    }
    if review_draft:
        generation["same_session_review"] = {
            "status": "completed_turn", "prompt_sha256": digest(REVIEW_PROMPT.encode("utf-8")),
            "read_order": "not_attested", "scientific_acceptance": "not_established",
        }
    write_json(out / "generation.json", generation)
    return False


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--job", type=Path, required=True, help="Fresh prepared source job")
    parser.add_argument("--out", type=Path, required=True, help="New run directory outside the source job")
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument("--opencode", type=Path, help=f"Local OpenCode {VERSION} executable")
    action.add_argument("--prepare-only", action="store_true", help="Prepare a runtime for offline inspection")
    parser.add_argument("--opencode-version", default=VERSION, metavar="VERSION",
                        help=f"Accept this native OpenCode version instead of the pinned {VERSION}. "
                             "Only the pinned version is verified; record any substitute with the run.")
    parser.add_argument("--variant", choices=APPROVED_VARIANTS, default="default")
    parser.add_argument("--required-image", action="append", default=[], metavar="JOB_RELATIVE_PATH",
                        help="Select a declared supplemental image for required embedding; repeat as needed")
    parser.add_argument("--check-pdf", action="store_true", help="Require temporary Word PDF layout checks")
    parser.add_argument("--timeout", type=int, default=1800, help="Writer deadline in seconds")
    parser.add_argument("--correction-attempts", type=int, choices=(0, 1, 2), default=0,
                        help="Allow this many same-session Markdown corrections within the writer deadline")
    parser.add_argument("--review-draft", action="store_true",
                        help="After format success, request one review turn in the verified writing session")
    args = parser.parse_args(argv)
    try:
        require(args.timeout > 0, "Timeout must be positive")
        if args.opencode_version != VERSION:
            require(re.fullmatch(r"\d+\.\d+\.\d+", args.opencode_version), "Invalid OpenCode version")
            set_harness_version(args.opencode_version)
        require(not args.check_pdf or os.name == "nt" or args.prepare_only, "PDF checks require Windows and Word")
        exe = None
        if args.opencode:
            require(not CONFIG_ENV.intersection(os.environ), "Unset OpenCode configuration overrides for this run")
            exe = args.opencode.resolve(strict=True)
            require(exe.is_file() and (os.name != "nt" or exe.suffix.lower() == ".exe"),
                    "Supply the native OpenCode executable")
            if __package__:
                from . import check_report  # noqa: F401 - check runtime dependencies before calling Solar
            else:
                import check_report  # noqa: F401
        job, out, protocol = prepare(args.job, args.out, args.variant, args.required_image, args.check_pdf)
        if args.review_draft:
            require_review_guide(job)
        protocol["started_utc"] = datetime.now(timezone.utc).isoformat()
        protocol["timeout_seconds"] = args.timeout
        if args.correction_attempts:
            protocol["correction_attempts"] = args.correction_attempts
            protocol["correction_prompt_sha256"] = digest(CORRECTION_PROMPT.encode("utf-8"))
        if args.review_draft:
            protocol["review_draft"] = True
            protocol["review_prompt_sha256"] = digest(REVIEW_PROMPT.encode("utf-8"))
        protocol["prepare_only"] = args.prepare_only
        write_json(out / "protocol.json", protocol)
        rate_limited = False
        if exe is not None:
            rate_limited = run_writer(exe, job, out, protocol, args.timeout,
                                      correction_attempts=args.correction_attempts,
                                      review_draft=args.review_draft)
        if rate_limited:
            print(out / "attempt-status.json")
            return 0
    except (OSError, ValueError, RuntimeError, ImportError, subprocess.SubprocessError) as error:
        print(f"Solar writer handoff failed: {error}", file=sys.stderr)
        return 1
    print(out / ("protocol.json" if args.prepare_only else "generation.json"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
