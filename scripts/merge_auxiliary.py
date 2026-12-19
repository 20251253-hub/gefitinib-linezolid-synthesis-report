"""Add hash-checked condition sets and exploratory yield diagnostics to a route context."""

import argparse
import json
import math
from pathlib import Path
import sys

if __package__:
    from .build_report_context import keyed_inputs, match_condition_inputs
    from .context_evidence import model_run
    from .predict_askcos import MODEL_ID, OUTPUT_ARTIFACTS
    from .predict_yield import MODEL, PINS, REVISION, SCALING, SCENARIO
    from .prepare_solar_job import Snapshot, local_file, object_fields, require, safe_relative, sha256_field
    from .validate_evidence import validate_bundle
else:
    from build_report_context import keyed_inputs, match_condition_inputs
    from context_evidence import model_run
    from predict_askcos import MODEL_ID, OUTPUT_ARTIFACTS
    from predict_yield import MODEL, PINS, REVISION, SCALING, SCENARIO
    from prepare_solar_job import Snapshot, local_file, object_fields, require, safe_relative, sha256_field
    from validate_evidence import validate_bundle


def forbidden_constant(value):
    raise ValueError(f"Nonfinite JSON constant: {value}")


def load(path, expected):
    value = json.loads(path.read_bytes(), object_pairs_hook=object_fields, parse_constant=forbidden_constant)
    require(isinstance(value, expected), f"{path.name}: expected {expected.__name__}")
    return value


def write(path, value):
    path.write_text(json.dumps(value, indent=2, ensure_ascii=False, allow_nan=False) + "\n", encoding="utf-8")


def checked_copy(snapshot, base, name, expected):
    size = expected.get("bytes")
    require(type(size) is int and size >= 0, f"{name}: invalid byte count")
    snapshot.copy(local_file(base, name), name, expected_size=size,
                  expected_hash=sha256_field(expected.get("sha256"), name))


def base_context(snapshot, path):
    path = path.resolve(strict=True)
    source = path.parent
    copied = snapshot.copy(path, "raw/merge-input/solar-context.json")
    context = load(copied, dict)
    require(context.get("format") == "solar-report-context" and type(context.get("schema_version")) is int
            and context["schema_version"] == 1 and context.get("errors") == [],
            "Expected a generic context v1 with no rejected artifacts")
    require("auxiliary_runs" not in context, "Supply the original generic context and both auxiliary run paths")
    inventory = context.get("raw_artifacts")
    require(isinstance(inventory, dict), "Context raw artifact inventory must be an object")
    for group in inventory.values():
        require(isinstance(group, dict), "Context raw artifact group must be an object")
        for entry in group.values():
            require(isinstance(entry, dict), "Context raw artifact entry must be an object")
            name = safe_relative(entry.get("source"))
            require(name.startswith("raw/"), f"{name}: expected a raw artifact path")
            checked_copy(snapshot, source, name, entry)
    require(context.get("evidence_bundle") == {"status": "validated", "path": "evidence.json"},
            "A validated base evidence.json is required")
    evidence_path = local_file(source, "evidence.json")
    evidence_copy = snapshot.copy(evidence_path, "raw/merge-input/evidence.json")
    evidence = load(evidence_copy, dict)
    for run in evidence["runs"]:
        if run["source"] is not None:
            require(run["source"] in snapshot.files and
                    snapshot.files[run["source"]]["sha256"] == sha256_field(run.get("sha256"), run["source"]),
                    "Base evidence source does not match the verified raw inventory")
    staged = snapshot.root / "evidence.json.tmp"
    try:
        staged.write_bytes(evidence_copy.read_bytes())
        validate_bundle(staged)
    finally:
        staged.unlink(missing_ok=True)
    target = context["target"]
    smiles = target["validated"]["canonical_isomeric_smiles"]
    label = target.get("name")
    if not isinstance(label, str) or not label.strip():
        label = smiles
    steps = (context["selected_route"] or {}).get("steps", [])
    fields = ("step_id", "reactants", "product")
    require(evidence["target"] == {"name": label, "smiles": smiles}
            and [[step[field] for field in fields] for step in evidence["steps"]]
            == [[step[field] for field in fields] for step in steps],
            "Base evidence target or steps differ from the context")
    require(all(step["reaction_smiles"] == ".".join(step["reactants"]) + ">>" + step["product"]
                for step in steps), "Base forward reaction differs from its recorded reactants and product")
    expected = keyed_inputs([dict(target=label, step_id=step["step_id"], reaction_smiles=step["reaction_smiles"])
                             for step in steps], "selected route")
    inventory["merge_input"] = {
        name: {"source": f"raw/merge-input/{name}", **snapshot.files[f"raw/merge-input/{name}"]}
        for name in ("solar-context.json", "evidence.json")
    }
    return context, evidence, steps, expected


def snapshot_run(snapshot, source, kind, raw):
    source = source.resolve(strict=True)
    for path in sorted(source.iterdir()):
        if path.is_file() and not path.name.endswith(".tmp"):
            name = f"raw/{kind}/{safe_relative(path.name)}"
            snapshot.copy(local_file(source, path.name), name)
            raw[path.name] = {"source": name, **snapshot.files[name]}
    return snapshot.root / "raw" / kind


def verify_record(actual, expected, label):
    require(isinstance(expected, dict) and type(expected.get("bytes")) is int
            and actual["bytes"] == expected["bytes"], f"{label}: byte count mismatch")
    require(actual["sha256"] == sha256_field(expected.get("sha256"), label),
            f"{label}: SHA-256 mismatch")


def outcome(directory, raw, name, statuses):
    result = load(directory / name, dict)
    require(result.get("status") in statuses, f"{name}: unsupported or unfinished run status")
    artifacts = result.get("artifacts")
    require(isinstance(artifacts, dict), f"{name}: missing artifact fingerprints")
    for filename, record in artifacts.items():
        require("/" not in safe_relative(filename) and filename in raw and filename != name,
                f"{name}: invalid or missing artifact {filename}")
        verify_record(raw[filename], record, filename)
    return result


def exact_rows(rows, original, name):
    indexed = keyed_inputs(rows, name)
    require(indexed.keys() == original.keys() and all(
        row["reaction_smiles"] == original[key]["reaction_smiles"] for key, row in indexed.items()),
        f"{name}: identities or exact reaction strings differ from the run input")
    return indexed


def number(value, label):
    require(type(value) in (int, float) and math.isfinite(value), f"{label}: expected a finite number")
    return value


def estimate(step, run_id, quantity, locator, rationale, *, value=None, unit=None):
    result = {"step_id": step, "run_id": run_id, "quantity": quantity, "value": value,
              "evidence_kind": "prediction", "applicability": "unknown",
              "source_locator": locator, "rationale": rationale}
    if unit is not None:
        result["unit"] = unit
    return result


def checked_counts(record, code_key, positives, total):
    code = record.get(code_key)
    require(type(code) is int and (code == 0 and positives == total if record["status"] == "completed"
                                  else code != 0 and 0 < positives < total),
            "Run status, return code and result row counts disagree")


def askcos_rows(directory, record, raw, original, methods):
    require(set(OUTPUT_ARTIFACTS) <= record["artifacts"].keys(), "ASKCOS completion artifacts are incomplete")
    protocol = load(directory / "protocol.json", dict)
    manifest = load(directory / "manifest.json", dict)
    assets = load(directory / "asset-manifest.json", dict)
    worker = load(directory / "worker-result.json", dict)
    require(all(item.get("checkpoint") == MODEL_ID for item in (protocol, manifest, assets))
            and all(item.get("temperature_unit") == "K" and item.get("amount_unit") == "unverified"
                    for item in (protocol, manifest)),
            "ASKCOS checkpoint or unit declarations differ from the current runner")
    verify_record(raw["input.json"], {"bytes": protocol.get("input_bytes"),
                                      "sha256": protocol.get("input_sha256")}, "protocol input")
    exact_rows(load(directory / "input-audit.json", list), original, "input-audit.json")
    rows = load(directory / "results.json", list)
    exact_rows(rows, original, "results.json")
    successes = sum(row.get("status") == "success" for row in rows)
    checked_counts(record, "returncode", successes, len(rows))
    counts = {"input_count": len(original), "processed_count": len(rows), "successful_count": successes,
              "status": record["status"]}
    require(all(record.get(key) == worker.get(key) == value for key, value in counts.items()),
            "ASKCOS worker and completion counts disagree")
    updates, estimates, failures = {}, [], []
    for i, row in enumerate(rows):
        status = row.get("status")
        candidates = row.get("candidates", [])
        require(status in ("success", "failed", "no_candidates") and isinstance(candidates, list)
                and bool(candidates) == (status == "success"), f"results.json: inconsistent status at row {i}")
        step = row["step_id"]
        rendered = []
        for j, candidate in enumerate(candidates):
            require(isinstance(candidate, dict), "ASKCOS candidate must be an object")
            kelvin = number(candidate.get("temperature"), "ASKCOS temperature")
            require(kelvin >= 0, "ASKCOS temperature is below absolute zero")
            score = number(candidate.get("reagents_score"), "ASKCOS reagent ranking score")
            for field in ("reactants", "reagents"):
                amounts = candidate.get(field)
                require(isinstance(amounts, dict), f"ASKCOS {field}: expected raw amount mapping")
                for amount in amounts.values():
                    number(amount, f"ASKCOS {field} amount")
            locator = f"#/{i}/candidates/{j}"
            rendered.append({"rank": j + 1, "temperature_k": kelvin, "temperature_c": kelvin - 273.15,
                             "amount_unit": "unknown", "reagents_score": score, "source_locator": locator,
                             "reactants": candidate["reactants"], "reagents": candidate["reagents"]})
            if record["status"] == "completed":
                estimates.append(estimate(step, "askcos", "temperature", f"{locator}/temperature",
                                          "ASKCOS predicted temperature for this candidate set.",
                                          value=kelvin, unit="K"))
        updates[step] = {"askcos_candidates": rendered, "askcos_status": status,
                         "askcos_input_match": methods[(row["target"], step)]}
        if status != "success":
            failures.append({"run_id": "askcos", "step_id": step, "message": f"ASKCOS row status: {status}."})
    run = model_run("askcos", "ASKCOS v2 FP-small", MODEL_ID,
                    "success" if record["status"] == "completed" else "failed", raw["results.json"])
    return updates, run, estimates, failures


def yield_rows(directory, record, raw, original, methods):
    required = {"input.json", "protocol.json", "raw-predictions.json"}
    require(required <= record["artifacts"].keys(), "Yield completion artifacts are incomplete")
    protocol = load(directory / "protocol.json", dict)
    require(protocol.get("model") == MODEL and protocol.get("revision") == REVISION
            and protocol.get("scenario") == SCENARIO and protocol.get("normalization") == SCALING,
            "Yield preregistered model, scenario or normalization differs from the current runner")
    pins = protocol.get("checkpoint_files")
    require(isinstance(pins, dict) and pins.keys() == PINS.keys()
            and all(isinstance(pins[name], dict) and pins[name].get("sha256") == digest
                    for name, digest in PINS.items()), "Yield protocol checkpoint pins disagree")
    verify_record(raw["input.json"], protocol.get("input"), "protocol input")
    exact_rows(protocol.get("inputs", []), original, "protocol inputs")
    rows = load(directory / "raw-predictions.json", list)
    exact_rows(rows, original, "raw-predictions.json")
    exploratory = sum(row.get("status") == "exploratory" for row in rows)
    checked_counts(record, "worker_return_code", exploratory, len(rows))
    require(record.get("input_rows") == len(rows) and record.get("exploratory_rows") == exploratory,
            "Yield manifest row counts disagree")
    updates, estimates, failures = {}, [], []
    for i, row in enumerate(rows):
        status = row.get("status")
        require(status in ("exploratory", "failed") and row.get("scenario_id") == SCENARIO["id"]
                and row.get("applicability") == "unknown"
                and "validated_yield_percent" in row and row["validated_yield_percent"] is None,
                f"raw-predictions.json: incompatible yield row {i}")
        if status == "exploratory":
            diagnostic = row.get("diagnostic")
            require(isinstance(diagnostic, dict), "Missing raw exploratory yield diagnostic")
            z = number(diagnostic.get("normalized_prediction"), "Yield normalized diagnostic")
            value = number(diagnostic.get("unclipped_model_percent"), "Yield percent diagnostic")
            computed = 100 * (z * SCALING["label_sample_std_fraction"] + SCALING["label_mean_fraction"])
            require(math.isclose(value, computed, rel_tol=1e-12, abs_tol=1e-12)
                    and diagnostic.get("outside_0_to_100") is (not 0 <= value <= 100),
                    "Yield diagnostic differs from preregistered normalization")
        else:
            require(isinstance(row.get("error"), dict) and "diagnostic" not in row,
                    "Failed yield row must carry a structured error")
        step, locator = row["step_id"], f"#/{i}"
        updates[step] = {"yield_diagnostic": {**row, "source_locator": locator,
                                             "input_match": methods[(row["target"], step)]}}
        estimates.append(estimate(step, "yield", "yield", locator,
                                  "Exact-input exploratory diagnostics do not establish applicability."))
        if status == "failed":
            failures.append({"run_id": "yield", "step_id": step, "message": "Yield diagnostic failed. See raw row."})
    return updates, model_run("yield", "Yield-BERT", REVISION, "unsupported",
                              raw["raw-predictions.json"]), estimates, failures


def apply_run(evidence, steps, changes):
    updates, run, estimates, failures = changes
    run_id = run["run_id"]
    existing = [entry for entry in evidence["runs"] if entry["run_id"] == run_id]
    require(not existing or (run_id == "yield" and existing[0]["status"] == "not_run"
            and all(item.get("value") is None for item in evidence["estimates"] if item["run_id"] == run_id)),
            f"Refusing to replace existing {run_id} evidence")
    evidence["runs"] = [entry for entry in evidence["runs"] if entry["run_id"] != run_id] + [run]
    evidence["estimates"] = [item for item in evidence["estimates"] if item["run_id"] != run_id] + estimates
    evidence["failures"].extend(failures)
    for step in steps:
        step.update(updates.get(step["step_id"], {}))


def merge_run(snapshot, source, kind, context, evidence, steps, expected):
    require(kind not in context["raw_artifacts"], f"Refusing to replace existing {kind} raw artifacts")
    raw = context["raw_artifacts"][kind] = {}
    directory = snapshot_run(snapshot, source, kind, raw)
    name = "process.json" if kind == "askcos" else "manifest.json"
    statuses = {"completed", "partial", "failed", "timeout"}
    if kind == "askcos":
        statuses.add("invalid_input")
    record = outcome(directory, raw, name, statuses)
    if kind == "yield":
        require(type(record.get("schema_version")) is int and record["schema_version"] == 1,
                "Unsupported yield completion schema")
    summary = {"status": record["status"], "source": raw[name]["source"]}
    # A failed attempt belongs to this route only if its submitted inputs do too.
    require("input.json" in record["artifacts"], "Run input is missing from completion fingerprints")
    original = keyed_inputs(load(directory / "input.json", list), "input.json")
    require(original and expected, "Auxiliary results require a selected route and nonempty run input")
    methods = match_condition_inputs(expected, original)
    if record["status"] in ("completed", "partial"):
        read_rows = askcos_rows if kind == "askcos" else yield_rows
        apply_run(evidence, steps, read_rows(directory, record, raw, original, methods))
    else:
        summary["diagnostic_only"] = True
        summary["error"] = record.get("error")
    return summary


def merge(path, askcos, yields, out):
    snapshot = Snapshot(out)
    context, evidence, steps, expected = base_context(snapshot, path)
    context["auxiliary_runs"] = {}
    for kind, source in (("askcos", askcos), ("yield", yields)):
        if source is None:
            continue
        try:
            summary = merge_run(snapshot, source, kind, context, evidence, steps, expected)
        except (OSError, ValueError, KeyError, TypeError, OverflowError) as error:
            summary = {"status": "rejected", "error": str(error)}
            context["errors"].append({"source": kind, "message": str(error)})
        context["auxiliary_runs"][kind] = summary
        if kind == "yield":
            context["yield_run"] = {**summary, "value": None, "validated_yield_percent": None,
                                    "applicability": "unknown"}
    staged = out / "evidence.json.tmp"
    try:
        write(staged, evidence)
        validate_bundle(staged)
        staged.replace(out / "evidence.json")
    finally:
        staged.unlink(missing_ok=True)
    write(out / "solar-context.json", context)
    return bool(context["errors"])


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--context", required=True, type=Path)
    parser.add_argument("--askcos-run", type=Path)
    parser.add_argument("--yield-run", type=Path)
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args(argv)
    try:
        args.out.mkdir(parents=True, exist_ok=False)
    except OSError as error:
        parser.error(str(error))
    try:
        rejected = merge(args.context, args.askcos_run, args.yield_run, args.out)
    except (OSError, ValueError, KeyError, TypeError, OverflowError) as error:
        write(args.out / "merge-error.json", {"status": "rejected", "error": str(error)})
        print(f"Auxiliary merge rejected: {error}", file=sys.stderr)
        return 1
    print(args.out / "solar-context.json")
    return int(rejected)


if __name__ == "__main__":
    sys.exit(main())
