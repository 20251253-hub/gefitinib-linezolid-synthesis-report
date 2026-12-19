"""Validate a version 1 evidence bundle and the local files it references."""

import argparse
from decimal import Decimal, InvalidOperation
import hashlib
import json
import math
from pathlib import Path
import re
import sys
from urllib.parse import urlsplit


class ValidationError(ValueError):
    """The bundle could not be read or violates the evidence contract."""


def require(condition, location, message):
    if not condition:
        raise ValidationError(f"{location}: {message}")


def check_object(value, location, required, optional=()):
    require(isinstance(value, dict), location, "expected a JSON object")
    missing = set(required) - value.keys()
    extra = value.keys() - set(required) - set(optional)
    if missing:
        raise ValidationError(f"{location}: missing fields: {', '.join(sorted(missing))}")
    if extra:
        raise ValidationError(f"{location}: unexpected fields: {', '.join(sorted(extra))}")


def check_list(value, location):
    require(isinstance(value, list), location, "expected a JSON array")


def check_text(value, location):
    require(isinstance(value, str) and value.strip(), location, "expected nonblank text")


def check_choice(value, location, choices):
    require(value in choices, location, f"expected one of {', '.join(choices)}")


def check_unique_id(records, identifier, location):
    check_text(identifier, location)
    require(identifier not in records, location, f"duplicate ID {identifier!r}")


def lookup(records, identifier, location):
    check_text(identifier, location)
    require(identifier in records, location, f"unknown ID {identifier!r}")
    return records[identifier]


def check_local_source(source, digest, base, location):
    check_text(source, f"{location}.source")
    check_text(digest, f"{location}.sha256")
    require(re.fullmatch(r"[0-9a-fA-F]{64}", digest), f"{location}.sha256",
            "expected 64 hexadecimal digits")
    parts = source.split("/")
    require("\\" not in source and ":" not in source
            and not any(ord(char) < 32 for char in source)
            and all(part and not part.endswith((".", " ")) for part in parts),
            f"{location}.source", "expected a relative file path without traversal")
    try:
        raw_path = base.joinpath(*parts).resolve(strict=True)
        require(base in raw_path.parents, f"{location}.source", "path escapes bundle directory")
        require(raw_path.is_file(), f"{location}.source", "expected a regular file")
        sha256 = hashlib.sha256()
        with raw_path.open("rb") as stream:
            for chunk in iter(lambda: stream.read(64 * 1024), b""):
                sha256.update(chunk)
    except ValidationError:
        raise
    except (OSError, ValueError, RuntimeError) as error:
        raise ValidationError(f"{location}.source: cannot read raw file: {error}") from error
    require(sha256.hexdigest() == digest.lower(), f"{location}.sha256", "raw file hash mismatch")


def check_url(source, location):
    check_text(source, location)
    try:
        url = urlsplit(source)
        port = url.port
        valid = (
            url.scheme in ("https", "http") and url.hostname and url.username is None
            and (port is None or port > 0)
            and not any(char.isspace() or ord(char) < 32 or char == "\\" for char in source)
        )
    except ValueError:
        valid = False
    require(valid, location, "expected an absolute HTTP(S) URL without credentials")


def validate_runs(items, base):
    check_list(items, "runs")
    runs = {}
    for index, run in enumerate(items):
        location = f"runs[{index}]"
        check_object(run, location, ("run_id", "model", "model_version", "status", "source", "sha256"))
        run_id = run["run_id"]
        check_unique_id(runs, run_id, f"{location}.run_id")
        check_text(run["model"], f"{location}.model")
        status = run["status"]
        check_choice(status, f"{location}.status", ("success", "failed", "unsupported", "not_run"))
        if status == "success" or run["model_version"] is not None:
            check_text(run["model_version"], f"{location}.model_version")
        if status == "success" or run["source"] is not None or run["sha256"] is not None:
            check_local_source(run["source"], run["sha256"], base, location)
        runs[run_id] = run
    return runs


def validate_steps(items):
    check_list(items, "steps")
    steps = {}
    for index, step in enumerate(items):
        location = f"steps[{index}]"
        check_object(step, location, ("step_id", "reactants", "product", "reaction_class"))
        step_id = step["step_id"]
        check_unique_id(steps, step_id, f"{location}.step_id")
        check_list(step["reactants"], f"{location}.reactants")
        require(step["reactants"], f"{location}.reactants", "expected at least one reactant")
        for reactant_index, reactant in enumerate(step["reactants"]):
            check_text(reactant, f"{location}.reactants[{reactant_index}]")
        check_text(step["product"], f"{location}.product")
        check_text(step["reaction_class"], f"{location}.reaction_class")
        steps[step_id] = step
    return steps


def check_measurement(value, unit, quantity, location):
    if unit is not None or value is not None:
        check_text(unit, f"{location}.unit")
        if quantity == "yield":
            check_choice(unit, f"{location}.unit", ("percent",))
        elif quantity == "temperature":
            check_choice(unit, f"{location}.unit", ("K", "C"))

    if value is None:
        return
    require(type(value) in (int, Decimal), f"{location}.value", "expected a JSON number or null")
    try:
        finite = math.isfinite(value)
    except OverflowError:
        finite = False
    require(finite, f"{location}.value", "expected a finite number in float range")
    if quantity == "yield":
        require(0 <= value <= 100, f"{location}.value", "yield must be within 0 to 100 percent")
    elif quantity == "temperature":
        kelvin = value + Decimal("273.15") if unit == "C" else value
        require(kelvin >= 0, f"{location}.value", "temperature must be at or above absolute zero")


def validate_estimates(items, runs, steps):
    check_list(items, "estimates")
    for index, estimate in enumerate(items):
        location = f"estimates[{index}]"
        check_object(
            estimate, location,
            ("step_id", "run_id", "quantity", "evidence_kind", "applicability", "rationale",
             "source_locator"),
            ("value", "unit", "source"),
        )
        lookup(steps, estimate["step_id"], f"{location}.step_id")
        run = lookup(runs, estimate["run_id"], f"{location}.run_id")
        quantity = estimate["quantity"]
        check_text(quantity, f"{location}.quantity")
        require(re.fullmatch(r"[a-z][a-z0-9_]*", quantity), f"{location}.quantity",
                "expected a lowercase quantity identifier")
        kind = estimate["evidence_kind"]
        check_choice(kind, f"{location}.evidence_kind", ("prediction", "literature"))
        applicability = estimate["applicability"]
        check_choice(applicability, f"{location}.applicability",
                     ("supported", "out_of_domain", "unknown"))
        check_text(estimate["rationale"], f"{location}.rationale")

        value = estimate.get("value")
        if kind == "prediction" and value is not None:
            require(run["status"] == "success", f"{location}.value",
                    "numeric predictions require a successful run")
            if quantity == "yield":
                require(applicability == "supported", f"{location}.applicability",
                        "numeric yield predictions require supported applicability")

        locator = estimate["source_locator"]
        if "source" in estimate:
            require(kind == "literature", f"{location}.source", "only literature may specify a URL")
            check_url(estimate["source"], f"{location}.source")
            check_text(locator, f"{location}.source_locator")
        elif run["source"] is not None:
            check_text(locator, f"{location}.source_locator")
        else:
            require(kind == "prediction" and value is None and locator is None,
                    f"{location}.source_locator", "evidence needs a source and locator")

        check_measurement(value, estimate.get("unit"), quantity, location)


def validate_failures(items, runs, steps):
    check_list(items, "failures")
    for index, failure in enumerate(items):
        location = f"failures[{index}]"
        check_object(failure, location, ("run_id", "message"), ("step_id",))
        lookup(runs, failure["run_id"], f"{location}.run_id")
        if "step_id" in failure:
            lookup(steps, failure["step_id"], f"{location}.step_id")
        check_text(failure["message"], f"{location}.message")


def unique_object(pairs):
    record = {}
    for key, value in pairs:
        require(key not in record, "JSON", f"duplicate object key {key!r}")
        record[key] = value
    return record


def reject_constant(constant):
    raise ValidationError(f"JSON: non-finite constant {constant!r}")


def validate_bundle(bundle_path):
    """Raise ValidationError for invalid JSON or inconsistent evidence."""
    path = Path(bundle_path)
    try:
        base = path.absolute().parent.resolve(strict=True)
        with path.open(encoding="utf-8") as stream:
            bundle = json.load(
                stream, object_pairs_hook=unique_object, parse_constant=reject_constant,
                parse_float=Decimal,
            )
    except ValidationError:
        raise
    except (OSError, ValueError, RuntimeError, InvalidOperation) as error:
        raise ValidationError(f"bundle: {error}") from error

    check_object(bundle, "bundle", ("schema_version", "target", "runs", "steps", "estimates", "failures"))
    version = bundle["schema_version"]
    require(type(version) is int and version == 1, "schema_version", "expected integer 1")
    target = bundle["target"]
    check_object(target, "target", ("name", "smiles"))
    check_text(target["name"], "target.name")
    check_text(target["smiles"], "target.smiles")

    runs = validate_runs(bundle["runs"], base)
    steps = validate_steps(bundle["steps"])
    validate_estimates(bundle["estimates"], runs, steps)
    validate_failures(bundle["failures"], runs, steps)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("bundle", help="path to the JSON evidence bundle")
    args = parser.parse_args(argv)
    try:
        validate_bundle(args.bundle)
    except ValidationError as error:
        print(f"Invalid evidence bundle: {error}", file=sys.stderr)
        return 1
    print("Evidence bundle passed schema, reference, bounds, and local hash checks.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
