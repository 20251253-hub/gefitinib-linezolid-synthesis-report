"""Prepare one local Solar Pro 4 report job from verified single-target jobs."""

import argparse
import json
from pathlib import Path
import re
import stat
import sys
from tempfile import TemporaryDirectory

if __package__:
    from .prepare_solar_job import (
        CONTEXT, EVIDENCE, EXPORT_GUIDE, FIGURES, SKILL, Snapshot,
        object_fields, require, safe_relative, sha256_field,
    )
else:
    from prepare_solar_job import (
        CONTEXT, EVIDENCE, EXPORT_GUIDE, FIGURES, SKILL, Snapshot,
        object_fields, require, safe_relative, sha256_field,
    )


MANIFEST = "job-manifest.json"
TASK = "task.md"
REPORT = "report.md"
MODEL = "Solar Pro 4"
MAX_PDF_PAGES = 20
ENTRY_POINTS = {
    "task": TASK, "skill": SKILL, "context": CONTEXT, "evidence": EVIDENCE,
    "figure_manifest": FIGURES,
}
DEVICE_NAME = re.compile(r"(?:con|prn|aux|nul|conin\$|conout\$|(?:com|lpt)[0-9¹²³])", re.IGNORECASE)


def is_device_name(part):
    return DEVICE_NAME.fullmatch(part.split(".", 1)[0].rstrip(" ")) is not None


def checked_path(path, *, allow_missing=False):
    """Walk the original spelling before resolving any parent components."""
    require(not path.anchor or path.is_absolute(), f"Expected an absolute or cwd-relative path: {path}")
    absolute = path if path.is_absolute() else Path.cwd() / path
    current = Path(absolute.anchor)
    for part in absolute.parts[1:]:
        if part == "..":
            require(current.is_dir(), f"Cannot traverse parent of a missing directory: {current}")
            current = current.parent
            continue
        safe_relative(part)
        require(not is_device_name(part), f"Unsafe path component: {part}")
        current = current / part
        try:
            metadata = current.lstat()
        except FileNotFoundError:
            if not allow_missing:
                raise
            continue
        require(not stat.S_ISLNK(metadata.st_mode) and not (
            getattr(metadata, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
        ), f"Symlink or reparse point is not allowed: {current}")
    return current


def source_file(root, name):
    path = checked_path(root / name)
    require(path.is_file() and path.resolve(strict=True).is_relative_to(root),
            f"Expected a regular file inside the source job: {name}")
    return path


def read_manifest(data):
    manifest = json.loads(data, object_pairs_hook=object_fields)
    require(isinstance(manifest, dict), "Expected a job manifest object")
    require(manifest.get("format") == "solar-report-job"
            and type(manifest.get("schema_version")) is int and manifest["schema_version"] == 1,
            "Expected solar-report-job version 1")
    require(manifest.get("status") == "prepared" and manifest.get("job_mode") == "report"
            and manifest.get("evidence_status") == "validated",
            "Expected a prepared report job with validated evidence")
    for key, path in ENTRY_POINTS.items():
        require(manifest.get(key) == path, f"Expected canonical {key} path: {path}")

    files = manifest.get("files")
    require(isinstance(files, dict), "Expected a job manifest files inventory")
    for path in (*ENTRY_POINTS.values(), EXPORT_GUIDE):
        require(path in files, f"Missing declared job file: {path}")
    names = {}
    for name, fingerprint in files.items():
        parts = safe_relative(name).split("/")
        require(not any(is_device_name(part) for part in parts), f"Unsafe relative path: {name!r}")
        require(parts[0].casefold() not in {MANIFEST, REPORT}, f"Reserved job file path: {name}")
        for length in range(1, len(parts) + 1):
            prefix = "/".join(parts[:length])
            require(names.setdefault(prefix.casefold(), prefix) == prefix,
                    f"Duplicate path with different casing: {prefix}")
            require(prefix == name or prefix not in files, f"Job file is also a directory: {prefix}")
        require(isinstance(fingerprint, dict) and type(fingerprint.get("bytes")) is int
                and fingerprint["bytes"] >= 0, f"{name}: invalid byte count")
        sha256_field(fingerprint.get("sha256"), name)
    return files


def copy_job(snapshot, slug, root):
    data = source_file(root, MANIFEST).read_bytes()
    files = read_manifest(data)
    base = f"targets/{slug}"
    for name, fingerprint in files.items():
        source = source_file(root, name)
        size = fingerprint["bytes"]
        require(source.stat().st_size == size, f"{name}: byte count mismatch")
        snapshot.copy(source, f"{base}/{name}", expected_size=size,
                      expected_hash=fingerprint["sha256"].lower())
    snapshot.write(f"{base}/{MANIFEST}", data)
    return {
        "job_manifest": f"{base}/{MANIFEST}",
        **{key: f"{base}/{ENTRY_POINTS[key]}" for key in ("skill", "context", "evidence", "figure_manifest")},
        "export_guide": f"{base}/{EXPORT_GUIDE}",
    }


def render_task(targets):
    first = next(iter(targets.values()))
    rows = "\n".join(
        f"| `{slug}` | `{job['job_manifest']}` | `{job['context']}` | `{job['evidence']}` | "
        f"`{job['figure_manifest']}` |"
        for slug, job in targets.items()
    )
    return f"""# Combined Solar Pro 4 report task

Run this writing task in the combined job root using actual Solar Pro 4. Confirm the model identifier through the execution harness before writing. Read `{first['skill']}` first. The canonical skill copies have identical bytes. Resolve the skill's relative reference links within its target subtree. Use this root task as the report brief. The child task files preserve the original single-target instructions for provenance.

Read `{MANIFEST}` and verify the byte counts and SHA-256 values of declared inputs. Stop if any declared input is missing or changed. Read each target's job manifest, context, validated evidence, and figure manifest:

| Target prefix | Job manifest | Context | Evidence | Figures |
| --- | --- | --- | --- | --- |
{rows}

Resolve linked raw evidence from each target's context directory, and figure outputs from each target's figures directory. Use declared bundled files. Read the export guide and any relevant declared research notes in each target subtree. Use source statuses and locators to qualify claims. A claim that depends on an unresolved link needs independent support.

Write one fresh, natural Korean synthesis report in UTF-8 Markdown at `report.md` in the combined root. Use one coherent structure with both targets and one final conclusion and reference section. The entire rendered PDF must be at most {MAX_PDF_PAGES} pages total, including references. Exactly {MAX_PDF_PAGES} pages is allowed. Cover each target and its selection rationale, the actual forward routes and branches, conditions and yield availability by step, and model limits or failures. Distinguish reaction counts from branch depths, stock membership from experimental feasibility, predictions from literature observations, and both from interpretation.

Prefix displayed step IDs and all dependency references with the target slug, for example `<slug>:<step-id>`. Preserve the original IDs and bytes in the inputs, and preserve each route's forward order and dependencies. Use report-root-relative image paths `targets/<slug>/figures/<image>` for route PNG or JPEG files declared by that target's figure manifest. Additional-analysis images may use `targets/<slug>/research/...` paths only when included in the verified job file inventory and supported by the supplied notes. Explain the actual structure, method and limitations; do not present a display viewpoint as transition-state evidence. Follow the export guide's Markdown subset and place captions in separate paragraphs.

Keep all validated yield values null and label them unavailable with their recorded status. Raw exploratory yield values may be shown separately with their model, input scenario, units, and applicability limits. Include useful sensitivity analysis when the supplied evidence supports it, and label it as exploratory without promoting any diagnostic value to a validated, experimental, or expected yield. The full Parrot and ASKCOS candidate sets remain in the supplied evidence. In the report, show rank 1 from each model for each step and at most two optional alternatives total, with their own scores, units, and source locators. Leave unsupported conditions and amounts unavailable.

Write only the combined `report.md`. The separate execution record must capture the actual model identifier, transcript, and report hash. The later PDF export must verify the total page count and inspect the table and figure layout.
"""


def prepare(jobs, out):
    require(len(jobs) >= 2, "Supply at least two --job TARGET=PATH inputs")
    sources = {}
    for value in jobs:
        slug, separator, path = value.partition("=")
        require(separator and path, f"Expected --job TARGET=PATH: {value!r}")
        require(re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", slug) and len(slug) <= 64
                and not is_device_name(slug), f"Unsafe target slug: {slug!r}")
        require(slug not in sources, f"Duplicate target slug: {slug}")
        root = checked_path(Path(path)).resolve(strict=True)
        require(root.is_dir(), f"Expected a source job directory: {root}")
        require(root not in sources.values(), f"Duplicate source job directory: {root}")
        sources[slug] = root

    out = checked_path(out, allow_missing=True)
    require(not out.exists(), f"Output directory already exists: {out}")
    staging_parent = out.parent
    while not staging_parent.exists():
        staging_parent = staging_parent.parent
    out = staging_parent.resolve(strict=True) / out.relative_to(staging_parent)
    require(not any(out.is_relative_to(root) for root in sources.values()),
            "Output directory must be outside every source job")

    with TemporaryDirectory(prefix=".combined-solar-job-", dir=staging_parent) as staging:
        snapshot = Snapshot(Path(staging))
        targets = {}
        shared_skill = None
        for slug, root in sources.items():
            try:
                job = copy_job(snapshot, slug, root)
                skill = (snapshot.root / job["skill"]).read_bytes()
                require(shared_skill is None or skill == shared_skill, "Canonical skill bytes differ across jobs")
            except (OSError, ValueError, RuntimeError) as error:
                raise ValueError(f"{slug}: {error}") from error
            shared_skill = skill
            targets[slug] = job

        snapshot.write(TASK, render_task(targets).encode("utf-8"))
        manifest = {
            "format": "combined-solar-report-job", "schema_version": 1, "status": "prepared",
            "requested_model": MODEL, "task": TASK, "requested_output": REPORT,
            "max_pdf_pages": MAX_PDF_PAGES, "skill": next(iter(targets.values()))["skill"],
            "targets": targets, "files": snapshot.files,
        }
        (snapshot.root / MANIFEST).write_bytes((json.dumps(manifest, indent=2, ensure_ascii=False) + "\n").encode("utf-8"))
        checked_path(out, allow_missing=True)
        out.mkdir(parents=True, exist_ok=False)
        for name in ("targets", TASK, MANIFEST):
            (snapshot.root / name).rename(out / name)
    return out / MANIFEST


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--job", action="append", required=True, metavar="TARGET=PATH",
                        help="Prepared single-target report job. Repeat for each target.")
    parser.add_argument("--out", type=Path, required=True, help="New combined job directory")
    args = parser.parse_args(argv)
    try:
        manifest = prepare(args.job, args.out)
    except (OSError, ValueError, RuntimeError) as error:
        print(f"Cannot prepare combined Solar job: {error}", file=sys.stderr)
        return 1
    print(manifest)
    return 0


if __name__ == "__main__":
    sys.exit(main())
