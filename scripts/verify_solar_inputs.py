"""Verify the declared inputs of a prepared Solar report job without writing files."""

import argparse
import hashlib
import json
from pathlib import Path
import sys

if __name__ == "__main__":
    sys.dont_write_bytecode = True

if __package__:
    from .prepare_combined_solar_job import MANIFEST, REPORT, checked_path, source_file
    from .prepare_solar_job import load_object, require, safe_relative, sha256_field
else:
    from prepare_combined_solar_job import MANIFEST, REPORT, checked_path, source_file
    from prepare_solar_job import load_object, require, safe_relative, sha256_field


def verify(job):
    root = checked_path(job).resolve(strict=True)
    require(root.is_dir(), "Expected a Solar job directory")
    manifest = load_object(source_file(root, MANIFEST))
    require(manifest.get("format") in ("solar-report-job", "combined-solar-report-job")
            and type(manifest.get("schema_version")) is int and manifest["schema_version"] == 1
            and manifest.get("status") == "prepared", "Expected a prepared Solar job manifest version 1")
    files = manifest.get("files")
    require(isinstance(files, dict) and files, "Expected a nonempty job manifest files inventory")
    skill = safe_relative(manifest.get("skill"))
    require(skill in files, "Expected the skill in the job manifest files inventory")

    names = {}
    for name, fingerprint in files.items():
        parts = safe_relative(name).split("/")
        require(parts[0].casefold() not in {MANIFEST, REPORT}, f"Reserved job file path: {name}")
        for length in range(1, len(parts) + 1):
            prefix = "/".join(parts[:length])
            require(names.setdefault(prefix.casefold(), prefix) == prefix,
                    f"Duplicate path with different casing: {prefix}")
        require(isinstance(fingerprint, dict) and type(fingerprint.get("bytes")) is int
                and fingerprint["bytes"] >= 0, f"{name}: invalid byte count")
        expected_hash = sha256_field(fingerprint.get("sha256"), name)

        digest = hashlib.sha256()
        size = 0
        with source_file(root, name).open("rb") as stream:
            for block in iter(lambda: stream.read(1024 * 1024), b""):
                size += len(block)
                digest.update(block)
        require(size == fingerprint["bytes"], f"{name}: byte count mismatch")
        require(digest.hexdigest() == expected_hash, f"{name}: SHA-256 mismatch")

    return {"status": "verified", "verified_files": len(files),
            "skill_sha256": files[skill]["sha256"].lower()}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--job", required=True, type=Path, help="Prepared Solar job directory")
    args = parser.parse_args(argv)
    try:
        result = verify(args.job)
    except (OSError, ValueError, RuntimeError) as error:
        print(f"Cannot verify Solar inputs: {error}", file=sys.stderr)
        return 1
    print(json.dumps(result))
    return 0


if __name__ == "__main__":
    sys.exit(main())
