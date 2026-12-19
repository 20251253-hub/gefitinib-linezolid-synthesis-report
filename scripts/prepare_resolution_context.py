"""Build a diagnostic report context from a completed target resolution without a handoff."""

import argparse
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

if __package__:
    from .prepare_combined_solar_job import source_file
    from .prepare_solar_job import Snapshot, load_object, require, sha256_field
else:
    from prepare_combined_solar_job import source_file
    from prepare_solar_job import Snapshot, load_object, require, sha256_field


RESOLUTION = "resolution.json"
CONTEXT = "solar-context.json"
RAW = "raw/resolution"
QUERY_KINDS = {"name": ("name", "cas"), "cid": ("cid",), "smiles": ("smiles",)}


def validate_resolution(record):
    require(record.get("format") == "target-resolution" and type(record.get("schema_version")) is int
            and record["schema_version"] == 1, "Expected target-resolution version 1")
    require(record.get("status") in ("failed", "ambiguous", "unverified")
            and record.get("handoff_ready") is False and "selected" in record and record["selected"] is None
            and isinstance(record.get("finished_at_utc"), str) and bool(record["finished_at_utc"]),
            "Expected a completed resolution with no ready handoff or selected candidate")
    query = record.get("query")
    require(isinstance(query, dict) and isinstance(query.get("mode"), str)
            and query.get("submitted_kind") in QUERY_KINDS.get(query["mode"], ())
            and isinstance(query.get("value"), str), "Invalid resolution query")
    failure = record.get("failure")
    require(isinstance(failure, dict) and failure.get("source") == "target_resolution"
            and all(isinstance(failure.get(key), str) and failure[key].strip() for key in ("code", "message")),
            "Missing or invalid target resolution failure")
    require(isinstance(record.get("returned_cids"), list) and isinstance(record.get("candidates"), list)
            and all(isinstance(candidate, dict) for candidate in record["candidates"]),
            "Invalid resolution candidate inventory")
    require(isinstance(record.get("responses"), list)
            and (query["mode"] != "smiles" or not record["responses"]), "Invalid resolution HTTP inventory")


def copy_evidence(source, snapshot):
    name = f"{RAW}/{RESOLUTION}"
    record = load_object(snapshot.copy(source_file(source, RESOLUTION), name))
    validate_resolution(record)
    for index, attempt in enumerate(record["responses"], 1):
        require(isinstance(attempt, dict), "Invalid resolution HTTP attempt")
        if "raw_file" not in attempt:
            require(not {"response_url", "http_status", "body_complete", "bytes", "sha256"} & attempt.keys(),
                    "HTTP response metadata is missing its raw_file")
            continue
        filename = f"http-{index:02d}.body"
        require(attempt["raw_file"] == filename, f"Expected response {index} to declare {filename}")
        size = attempt.get("bytes")
        require(type(size) is int and size >= 0, f"{filename}: invalid byte count")
        digest = sha256_field(attempt.get("sha256"), filename)
        snapshot.copy(source_file(source, filename), f"{RAW}/{filename}", expected_hash=digest, expected_size=size)
    return record


def prepare(resolution_run, out):
    source = resolution_run.resolve(strict=True)
    require(source.is_dir(), "Expected a target resolution run directory")
    require(not os.path.lexists(out), f"Output directory already exists: {out}")
    out.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix=".resolution-context-", dir=out.parent) as stage:
        snapshot = Snapshot(Path(stage))
        record = copy_evidence(source, snapshot)
        query = record["query"]
        context = {
            "format": "solar-report-context", "schema_version": 1,
            "target_resolution": record,
            "target": {
                "name": query["value"] if query["mode"] == "name" else None,
                "submitted_smiles": query["value"] if query["mode"] == "smiles" else None,
                "validated": None,
            },
            "requested_route_index": None, "route_run": None, "route_status": "not_run",
            "selected_route": None, "exported_route_count": None, "exported_stock_solved_route_count": None,
            "condition_run": {"status": "not_run"},
            "yield_run": {"status": "not_run", "applicability": "unknown", "value": None},
            "raw_artifacts": {"resolution": {
                Path(name).name: {"source": name, **fingerprint}
                for name, fingerprint in snapshot.files.items()
            }},
            "errors": [],
            "evidence_bundle": {"status": "unavailable", "reason": "no validated target structure"},
        }
        snapshot.write(CONTEXT, (json.dumps(context, indent=2) + "\n").encode("utf-8"))
        out.mkdir(exist_ok=False)
        (snapshot.root / "raw").rename(out / "raw")
        (snapshot.root / CONTEXT).rename(out / CONTEXT)
    return out / CONTEXT


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--resolution-run", type=Path, required=True, help="Directory containing resolution.json")
    parser.add_argument("--out", type=Path, required=True, help="New context directory")
    args = parser.parse_args(argv)
    try:
        context = prepare(args.resolution_run, args.out)
    except (OSError, ValueError, RuntimeError) as error:
        print(f"Cannot prepare resolution context: {error}", file=sys.stderr)
        return 1
    print(context)
    return 0


if __name__ == "__main__":
    sys.exit(main())
