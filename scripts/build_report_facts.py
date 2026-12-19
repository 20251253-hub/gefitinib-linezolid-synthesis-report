"""Build a writer index from a prepared single-target job's current evidence."""

import argparse
import hashlib
import json
from pathlib import Path
import sys

if __name__ == "__main__":
    sys.dont_write_bytecode = True

if __package__:
    from .build_report_context import keyed_inputs, match_condition_inputs
    from .condition_display import askcos_report_display
    from .prepare_solar_job import (
        CONTEXT, EVIDENCE, FIGURES, PICTURE_TYPES, local_file, object_fields,
        require, safe_relative, sha256_field, step_layout,
    )
else:
    from build_report_context import keyed_inputs, match_condition_inputs
    from condition_display import askcos_report_display
    from prepare_solar_job import (
        CONTEXT, EVIDENCE, FIGURES, PICTURE_TYPES, local_file, object_fields,
        require, safe_relative, sha256_field, step_layout,
    )


MANIFEST = "job-manifest.json"
RAW_YIELD = "context/raw/yield/raw-predictions.json"
PARROT = "context/raw/condition/conditions.csv"
ASKCOS = "context/raw/askcos/results.json"


def fingerprint(raw):
    return {"bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest()}


def parse(raw, expected_type, label):
    data = json.loads(raw, object_pairs_hook=object_fields)
    require(isinstance(data, expected_type), f"{label}: expected a JSON {expected_type.__name__}")
    return data


def read_declared(job, path, inventory, sources):
    record = inventory.get(path)
    require(isinstance(record, dict), f"Missing declared job file: {path}")
    raw = local_file(job, path).read_bytes()
    measured = fingerprint(raw)
    require(type(record.get("bytes")) is int and measured["bytes"] == record["bytes"],
            f"{path}: byte count mismatch")
    require(measured["sha256"] == sha256_field(record.get("sha256"), path),
            f"{path}: SHA-256 mismatch")
    sources[path] = measured
    return raw


def figure_path(filename, outputs, verify):
    filename = safe_relative(filename)
    require(Path(filename).suffix.lower() in PICTURE_TYPES and filename in outputs,
            f"Missing mapped PNG or JPEG in figure manifest: {filename}")
    path = "figures/" + filename
    require(verify(path)["sha256"] == sha256_field(outputs[filename], filename),
            f"{path}: figure manifest SHA-256 mismatch")
    return path


def current_runs(rows, verify):
    runs = {}
    for row in rows:
        run_id = row["run_id"]
        require(run_id not in runs, f"Duplicate evidence run ID: {run_id}")
        source = row["source"]
        if source is not None:
            source = safe_relative(source)
            require(source.startswith("raw/") and not source.casefold().startswith("raw/merge-input/"),
                    f"{run_id}: expected a current raw evidence source")
            source = "context/" + source
            require(verify(source)["sha256"] == sha256_field(row["sha256"], source),
                    f"{source}: current evidence SHA-256 mismatch")
        runs[run_id] = {**row, "source": source}
    return runs


def candidate_sample(rows, source, run, score_field):
    ranks = [row["rank"] for row in rows]
    require(all(type(rank) is int and rank > 0 for rank in ranks)
            and len(set(ranks)) == len(ranks), f"{source}: invalid or duplicate rank")
    require(not rows or run.get("source") == source, f"Missing current candidate source: {source}")
    selected = sorted(rows, key=lambda row: row["rank"])[:3]
    require(all(score_field in row for row in selected), f"{source}: missing candidate score")
    return {"source": source if run.get("source") == source else None,
            "candidate_count": len(rows), "top_three": selected}


def askcos_sample(rows, run):
    sample = candidate_sample(rows, ASKCOS, run, "reagents_score")
    candidates = [{**row, "report_display": askcos_report_display(row)} for row in sample["top_three"]]
    return {**sample, "top_three": candidates}


def run_statuses(context):
    return {
        "route": (context["route_run"] or {}).get("status"),
        "route_selection": context["route_status"],
        "parrot_mapping": context["condition_run"]["status"],
        "parrot_process": (context["condition_run"].get("process") or {}).get("status"),
        "askcos": context.get("auxiliary_runs", {}).get("askcos", {}).get("status"),
        "yield": context["yield_run"]["status"],
    }


def route_summary(route):
    """Distinguish reaction count from the longest dependency path."""
    graph = {step["step_id"]: step["depends_on"] for step in route["steps"]}
    require(len(graph) == len(route["steps"]), "Duplicate route summary step ID")
    depths, visiting = {}, set()

    def depth(step_id):
        require(step_id in graph, "Unknown route summary dependency")
        require(step_id not in visiting, "Cyclic route summary dependency")
        if step_id not in depths:
            visiting.add(step_id)
            depths[step_id] = 1 + max((depth(child) for child in graph[step_id]), default=0)
            visiting.remove(step_id)
        return depths[step_id]

    count = len(graph)
    maximum = max((depth(step_id) for step_id in graph), default=0)
    for key, expected in (("reaction_count", count), ("max_depth", maximum)):
        require(key not in route or type(route[key]) is int and route[key] == expected,
                f"Current route {key} differs from its dependency graph")
    return {"route_index": route.get("route_index"), "reaction_count": count,
            "max_depth": maximum, "stock_solved": route.get("stock_solved"),
            "experimental_feasibility": route.get("experimental_feasibility"),
            "count_basis": "current selected-route reaction dependency graph"}


def diagnostic_facts(context, figures, verify):
    target = context["target"]
    evidence = context["evidence_bundle"]
    require(evidence["status"] == "unavailable" and evidence.get("path") is None
            and (target is None or target["validated"] is None) and context["selected_route"] is None,
            "Diagnostic-only context must have no validated target, selected route or evidence")
    require(figures["target"] is None and figures["steps"] == [] and figures["outputs"] == {},
            "Diagnostic-only figure manifest must be empty")
    route_sources = {}
    artifacts = context["raw_artifacts"]["route"]
    for filename in ("input.json", "result.json"):
        if filename in artifacts:
            record = artifacts[filename]
            source = f"raw/route/{filename}"
            path = "context/" + source
            require(record["source"] == source and verify(path) == {
                "bytes": record["bytes"], "sha256": sha256_field(record["sha256"], path),
            }, f"{path}: context artifact fingerprint mismatch")
            route_sources[filename] = path
    route = context["route_run"]
    fields = ("stage", "error", "return_code", "requested_search", "seed",
              "external_timeout_seconds", "effective", "environment")
    return {
        "job_mode": "diagnostic_only",
        "evidence": None,
        "evidence_status": evidence["status"],
        "evidence_reason": evidence.get("reason"),
        "target": None if target is None else {
            "name": target["name"], "submitted_smiles": target["submitted_smiles"],
            "validated": None, "figure": None,
        },
        "run_statuses": run_statuses(context),
        "route_run": None if route is None else {field: route[field] for field in fields if field in route},
        "route_sources": route_sources,
        "context_errors": context["errors"],
        "steps": [],
    }


def build_facts(job):
    job = job.resolve(strict=True)
    manifest_bytes = local_file(job, MANIFEST).read_bytes()
    manifest = parse(manifest_bytes, dict, MANIFEST)
    require(manifest.get("format") == "solar-report-job"
            and type(manifest.get("schema_version")) is int and manifest["schema_version"] == 1
            and manifest.get("status") == "prepared", "Expected a prepared single-target job")
    mode = manifest.get("job_mode")
    require(mode in ("report", "diagnostic_only"), "Expected a report or diagnostic_only job")
    diagnostic = mode == "diagnostic_only"
    evidence_path, evidence_status = (None, "unavailable") if diagnostic else (EVIDENCE, "validated")
    require("evidence" in manifest and manifest.get("evidence_status") == evidence_status,
            f"Unexpected evidence status for {mode} job")
    require((manifest.get("context"), manifest.get("evidence"), manifest.get("figure_manifest"))
            == (CONTEXT, evidence_path, FIGURES), "Unexpected current job input paths")
    inventory = manifest["files"]
    require(isinstance(inventory, dict), "Expected a job manifest files inventory")
    sources = {MANIFEST: fingerprint(manifest_bytes)}
    inputs = (CONTEXT, FIGURES) if diagnostic else (CONTEXT, EVIDENCE, FIGURES, RAW_YIELD)
    raw = {path: read_declared(job, path, inventory, sources) for path in inputs}

    def verify(path):
        if path not in sources:
            read_declared(job, path, inventory, sources)
        return sources[path]

    context = parse(raw[CONTEXT], dict, CONTEXT)
    figures = parse(raw[FIGURES], dict, FIGURES)
    require(sha256_field(figures["context_sha256"], FIGURES) == sources[CONTEXT]["sha256"],
            "Figure manifest context SHA-256 mismatch")
    if diagnostic:
        return {"format": "solar-report-facts", "schema_version": 1, "sources": sources,
                **diagnostic_facts(context, figures, verify)}

    evidence = parse(raw[EVIDENCE], dict, EVIDENCE)
    yield_rows = parse(raw[RAW_YIELD], list, RAW_YIELD)
    target = evidence["target"]
    name = target["name"]
    label = context["target"].get("name")
    if not isinstance(label, str) or not label.strip():
        label = context["target"]["validated"]["canonical_isomeric_smiles"]
    require(isinstance(name, str) and bool(name.strip()) and label == name
            and context["target"]["validated"]["canonical_isomeric_smiles"] == target["smiles"],
            "Current evidence target differs from the context")
    require(figures["target"]["inchikey"] == context["target"]["validated"]["inchi_key"],
            "Figure target InChIKey mismatch")
    target_image = figure_path(figures["target"]["image"], figures["outputs"], verify)

    route = context["selected_route"]
    steps = route["steps"]
    require(step_layout("Figure manifest", figures["steps"]) == step_layout("Context", steps),
            "Figure steps do not match current context step IDs and dependencies")
    fields = ("step_id", "reactants", "product")
    require([tuple(row[key] for key in fields) for row in evidence["steps"]]
            == [tuple(row[key] for key in fields) for row in steps],
            "Current evidence steps do not match the context")
    ordered_yield = keyed_inputs(yield_rows, RAW_YIELD)
    expected = keyed_inputs([{"target": name, "step_id": step["step_id"],
                             "reaction_smiles": step["reaction_smiles"]} for step in steps], CONTEXT)
    matches = match_condition_inputs(expected, ordered_yield)
    locators = {key: f"#/{index}" for index, key in enumerate(ordered_yield)}
    runs = current_runs(evidence["runs"], verify)
    require(runs.get("yield", {}).get("source") == RAW_YIELD,
            "Yield evidence must cite the current raw-predictions.json")
    status = context["yield_run"]["status"]
    require(status in {"completed", "partial"}, "Expected a current completed or partial yield run")

    facts = []
    for step, figure, evidence_step in zip(steps, figures["steps"], evidence["steps"]):
        key = name, step["step_id"]
        row = ordered_yield[key]
        locator = locators[key]
        require("validated_yield_percent" in row and row["validated_yield_percent"] is None,
                f"{key}: expected null validated yield")
        require(step["yield_diagnostic"] == {**row, "source_locator": locator, "input_match": matches[key]},
                f"{key}: current yield row does not match the context diagnostic")
        facts.append({
            "step_id": f"{name}:{key[1]}",
            "forward_order": step["forward_order"],
            "depth": step["depth"],
            "depends_on": [f"{name}:{dependency}" for dependency in step["depends_on"]],
            "figure": figure_path(figure["image"], figures["outputs"], verify),
            "reaction_smiles": step["reaction_smiles"],
            "reaction_class": evidence_step["reaction_class"],
            "yield": {**{field: value for field, value in row.items() if field not in {"target", "step_id"}},
                      "source": RAW_YIELD, "source_locator": locator, "input_match": matches[key]},
            "parrot": candidate_sample(step.get("condition_candidates", []), PARROT,
                                       runs.get("conditions", {}), "beam_score"),
            "askcos": askcos_sample(step.get("askcos_candidates", []), runs.get("askcos", {})),
        })
    return {
        "format": "solar-report-facts", "schema_version": 1,
        "target": {**target, "figure": target_image},
        "route_summary": route_summary(route),
        "run_statuses": run_statuses(context),
        "runs": list(runs.values()),
        "failures": evidence["failures"],
        "context_errors": context["errors"],
        "steps": facts,
        "sources": sources,
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--job", type=Path, required=True, help="prepared single-target job directory")
    parser.add_argument("--out", type=Path, required=True, help="new JSON file")
    args = parser.parse_args(argv)
    try:
        facts = build_facts(args.job)
        data = (json.dumps(facts, indent=2, ensure_ascii=False, sort_keys=True, allow_nan=False)
                + "\n").encode("utf-8")
        with args.out.open("xb") as output:
            output.write(data)
    except (OSError, ValueError, TypeError, KeyError) as error:
        parser.exit(1, f"Report facts failed: {error}\n")


if __name__ == "__main__":
    main()
