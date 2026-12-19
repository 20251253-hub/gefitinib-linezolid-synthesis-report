"""Build local report data from a generic route run and optional Parrot run."""

import argparse
import csv
import hashlib
import json
from pathlib import Path
import re
import sys

if __package__:
    from .context_evidence import publish_evidence
    from .predict_conditions import PARROT_RUN_SCHEMA, SUCCESS_ARTIFACTS
else:
    from context_evidence import publish_evidence
    from predict_conditions import PARROT_RUN_SCHEMA, SUCCESS_ARTIFACTS


class ContextError(ValueError):
    """An input artifact cannot be used as evidence."""


def require(condition, message):
    if not condition:
        raise ContextError(message)


def snapshot(source, destination):
    digest = hashlib.sha256()
    size = 0
    with source.open("rb") as original, destination.open("xb") as copy:
        for block in iter(lambda: original.read(1024 * 1024), b""):
            copy.write(block)
            digest.update(block)
            size += len(block)
    return {"bytes": size, "sha256": digest.hexdigest()}


def copy_run(source, out, kind, inventory):
    destination = out / "raw" / kind
    destination.mkdir(parents=True)
    for path in sorted(source.iterdir()):
        if path.is_file() and not path.name.endswith(".tmp"):
            copy = destination / path.name
            inventory[path.name] = {"source": copy.relative_to(out).as_posix(), **snapshot(path, copy)}
    return destination


def read_json(directory, name, expected_type):
    path = directory / name
    value = json.loads(path.read_bytes())
    require(isinstance(value, expected_type), f"{name}: expected {expected_type.__name__}")
    return value


def verify_fingerprint(inventory, name, expected):
    require(name in inventory, f"{name}: declared artifact is missing")
    require(isinstance(expected, dict), f"{name}: invalid declared fingerprint")
    measured = inventory[name]
    require(expected.get("sha256") == measured["sha256"], f"{name}: SHA-256 mismatch")
    if "bytes" in expected:
        require(expected["bytes"] == measured["bytes"], f"{name}: byte count mismatch")


def present_text(value):
    return isinstance(value, str) and bool(value.strip())


def route_steps(root, index):
    steps, leaves = [], []

    def visit(molecule, path):
        require(isinstance(molecule, dict) and molecule.get("type") == "mol"
                and present_text(molecule.get("smiles")), f"{path}: invalid molecule node")
        require(type(molecule.get("in_stock")) is bool, f"{path}: missing molecule stock flag")
        reactions = molecule.get("children", [])
        require(isinstance(reactions, list) and len(reactions) <= 1,
                f"{path}: expected at most one producing reaction in a selected tree")
        if not reactions:
            leaves.append({"molecule_id": path, "smiles": molecule["smiles"], "in_stock": molecule["in_stock"]})
            return None, 0

        step_id = path + ".r0"
        reaction = reactions[0]
        require(isinstance(reaction, dict) and reaction.get("type") == "reaction",
                f"{step_id}: invalid reaction node")
        precursors = reaction.get("children")
        require(isinstance(precursors, list) and precursors, f"{step_id}: missing precursor nodes")
        dependencies = [visit(precursor, f"{step_id}.m{i}") for i, precursor in enumerate(precursors)]
        depth = 1 + max(branch_depth for _, branch_depth in dependencies)
        reactants = [precursor["smiles"] for precursor in precursors]
        steps.append({
            "step_id": step_id,
            "forward_order": len(steps) + 1,
            "depth": depth,
            "depends_on": [producer for producer, _ in dependencies if producer is not None],
            "precursors": [
                {"molecule_id": f"{step_id}.m{i}", "smiles": precursor["smiles"],
                 "in_stock": precursor["in_stock"], "producer_step_id": dependencies[i][0]}
                for i, precursor in enumerate(precursors)
            ],
            "reactants": reactants,
            "product": molecule["smiles"],
            "reaction_smiles": ".".join(reactants) + ">>" + molecule["smiles"],
            "source_reaction_smiles": reaction.get("smiles"),
            "source_metadata": reaction.get("metadata"),
            "condition_candidates": [],
            "temperature": None,
            "time": None,
            "yield": None,
        })
        return step_id, depth

    _, max_depth = visit(root, f"route-{index}.root")
    return steps, leaves, max_depth


def verify_final_product(product, target, index):
    from rdkit import Chem

    options = Chem.SmilesParserParams()
    options.parseName = False
    options.allowCXSMILES = False
    target_molecule = Chem.MolFromSmiles(target, options)
    require(target_molecule is not None, "target.json: invalid verified target SMILES")
    product_molecule = Chem.MolFromSmiles(product, options)
    require(product_molecule is not None, f"routes.json: route {index} has an invalid final product SMILES")
    require(
        Chem.MolToSmiles(product_molecule, isomericSmiles=True)
        == Chem.MolToSmiles(target_molecule, isomericSmiles=True),
        f"routes.json: route {index} final product does not match the validated target structure",
    )


def get_route(directory, inventory, index, context):
    result = read_json(directory, "result.json", dict)
    require(result.get("schema_version") == 1, "result.json: unsupported generic route schema")
    status = result.get("status")
    require(status in ("completed", "failed", "timeout", "running"), "result.json: invalid status")
    context["route_run"] = {
        key: result[key] for key in ("status", "stage", "error", "return_code", "runner",
                                     "started_at_utc", "finished_at_utc", "elapsed_seconds", "warnings", "summary")
        if key in result
    }
    declared = result.get("artifacts", {})
    require(isinstance(declared, dict), "result.json: artifacts must be an object")
    for name, fingerprint in declared.items():
        verify_fingerprint(inventory, name, fingerprint)
    verify_fingerprint(inventory, "input.json", result.get("input"))

    def artifact(name, expected_type=dict):
        if name in declared:
            return read_json(directory, name, expected_type)
        return None

    request = read_json(directory, "input.json", dict)
    target = artifact("target.json")
    context["target"] = {"name": request.get("name"), "submitted_smiles": request.get("smiles"),
                         "validated": target}
    context["route_run"].update(
        seed=request.get("seed"), external_timeout_seconds=request.get("external_timeout_seconds"),
        requested_search=request.get("search"), configuration=artifact("config.json"),
        effective=artifact("effective.json"),
        environment=artifact("environment.json"), assets=artifact("assets.json"),
    )
    context["route_status"] = "run_" + status
    if status != "completed":
        return []

    require(target is not None and present_text(target.get("canonical_isomeric_smiles")),
            "target.json: missing verified target structure")
    routes = artifact("routes.json", list)
    require(routes is not None, "result.json: completed run missing declared routes.json")
    require(all(isinstance(entry, dict) and type(entry.get("is_solved")) is bool for entry in routes),
            "routes.json: invalid route records")
    stock_solved_count = sum(entry["is_solved"] for entry in routes)
    context["exported_route_count"] = len(routes)
    context["exported_stock_solved_route_count"] = stock_solved_count
    if not routes:
        context["route_status"] = "no_routes"
        return []

    require(0 <= index < len(routes), f"route index {index} is out of range for {len(routes)} exported routes")
    entry = routes[index]
    steps, leaves, depth = route_steps(entry.get("route"), index)
    require(entry["is_solved"] == all(leaf["in_stock"] for leaf in leaves),
            f"routes.json: route {index} stock-solved flag disagrees with leaf stock flags")
    if not steps:
        context["route_status"] = "no_reactions"
        return []
    verify_final_product(steps[-1]["product"], target["canonical_isomeric_smiles"], index)
    label = request.get("name")
    if not present_text(label):
        label = target["canonical_isomeric_smiles"]
    context["route_status"] = "stock_solved" if entry["is_solved"] else "stock_unsolved"
    context["selected_route"] = {
        "route_index": index, "reaction_count": len(steps), "max_depth": depth,
        "stock_solved": entry["is_solved"], "experimental_feasibility": "unverified",
        "source_metadata": entry["route"].get("route_metadata"), "leaves": leaves, "steps": steps,
    }
    return [{"target": label, "step_id": step["step_id"], "reaction_smiles": step["reaction_smiles"]}
            for step in steps]


def reaction_components(smiles):
    sides = smiles.split(">>")
    require(len(sides) == 2 and all(">" not in side for side in sides),
            f"invalid forward reaction string: {smiles!r}")
    components = [side.split(".") for side in sides]
    require(all(part and not any(char.isspace() for char in part)
                for side in components for part in side), f"invalid reaction components: {smiles!r}")
    return tuple(tuple(sorted(side)) for side in components)


def keyed_inputs(rows, filename):
    records = {}
    for row in rows:
        require(isinstance(row, dict) and all(present_text(row.get(key))
                for key in ("target", "step_id", "reaction_smiles")), f"{filename}: invalid input record")
        identity = row["target"], row["step_id"]
        require(identity not in records, f"{filename}: duplicate step identity {identity!r}")
        records[identity] = row
    return records


def match_condition_inputs(expected, original):
    require(original.keys() == expected.keys(), "input.json: target/step identities differ from condition-input.json")
    methods = {}
    for identity, row in original.items():
        raw = row["reaction_smiles"]
        expected_raw = expected[identity]["reaction_smiles"]
        method = "exact"
        if raw != expected_raw:
            require(reaction_components(raw) == reaction_components(expected_raw),
                    f"input.json: raw reaction mismatch for {identity!r}")
            method = "component_string_sorted"
        methods[identity] = method
    return methods


CONDITION_SLOTS = ("catalyst1", "solvent1", "solvent2", "reagent1", "reagent2")
CONDITION_COLUMNS = ("rxn_smiles", "top-k", *CONDITION_SLOTS, "scores")


def condition_groups(path, audited_strings):
    groups = {}
    with path.open(encoding="utf-8", newline="") as stream:
        reader = csv.DictReader(stream, strict=True)
        require(reader.fieldnames is not None and len(reader.fieldnames) == len(set(reader.fieldnames))
                and set(CONDITION_COLUMNS) <= set(reader.fieldnames), "conditions.csv: invalid header")
        current = None
        ranks = set()
        for row in reader:
            line = reader.line_num
            require(None not in row and None not in row.values(), f"conditions.csv:{line}: invalid row")
            if row["rxn_smiles"]:
                current = row["rxn_smiles"]
                require(current in audited_strings and current not in groups,
                        f"conditions.csv:{line}: unmatched or repeated reaction group")
                groups[current] = []
                ranks = set()
            require(current is not None, f"conditions.csv:{line}: missing reaction group header")
            match = re.fullmatch(r"top-([1-9][0-9]*)", row["top-k"])
            require(match is not None, f"conditions.csv:{line}: invalid candidate rank")
            rank = int(match[1])
            require(rank not in ranks, f"conditions.csv:{line}: duplicate candidate rank")
            ranks.add(rank)
            groups[current].append({
                "rank": rank, "beam_score": row["scores"],
                **{slot: row[slot] or None for slot in CONDITION_SLOTS},
                "source_csv_line": line,
            })
    require(groups.keys() == audited_strings, "conditions.csv: missing audited reaction groups")
    return groups


def get_conditions(directory, inventory, expected_inputs, context):
    run = context["condition_run"]
    process = read_json(directory, "process.json", dict)
    run["process"] = process
    version = process.get("schema_version")
    require(type(version) is int and version == PARROT_RUN_SCHEMA,
            f"process.json: expected Parrot completion schema v{PARROT_RUN_SCHEMA}; rerun prediction")
    status = process.get("status")
    require(status in ("success", "failed", "timeout", "interrupted", "invalid_input", "environment_failed",
                       "input_rejected"),
            "process.json: invalid status")
    declared = process.get("artifacts")
    require(isinstance(declared, dict), "process.json: missing completion artifact fingerprints")
    for name, entry in declared.items():
        require(isinstance(entry, dict) and type(entry.get("bytes")) is int,
                f"{name}: missing completion byte count")
        verify_fingerprint(inventory, name, entry)
    if status != "success":
        if status == "input_rejected":
            require("input-audit.json" in declared, "input_rejected run has no bound audit")
        if status != "invalid_input" and "input.json" in declared and expected_inputs:
            expected = keyed_inputs(expected_inputs, "condition-input.json")
            original = keyed_inputs(read_json(directory, "input.json", list), "input.json")
            match_condition_inputs(expected, original)
            run["linked_to_route"] = True
        run["status"] = status
        return

    require(type(process.get("returncode")) is int and process["returncode"] == 0,
            "process.json: successful run requires worker returncode 0")
    for name in SUCCESS_ARTIFACTS:
        require(name in declared, f"{name}: missing from completion artifact fingerprints")
    protocol = read_json(directory, "protocol.json", dict)
    verify_fingerprint(inventory, "input.json", {"sha256": protocol.get("input_sha256")})
    manifest = read_json(directory, "manifest.json", dict)
    checkpoint = manifest.get("checkpoint_sha256")
    require(isinstance(checkpoint, str) and re.fullmatch(r"[0-9a-f]{64}", checkpoint),
            "manifest.json: invalid checkpoint SHA-256")
    run.update(protocol=protocol, manifest=manifest)

    require(expected_inputs, "condition run cannot be matched without selected route steps")
    expected = keyed_inputs(expected_inputs, "condition-input.json")
    original = keyed_inputs(read_json(directory, "input.json", list), "input.json")
    methods = match_condition_inputs(expected, original)
    audited = keyed_inputs(read_json(directory, "input-audit.json", list), "input-audit.json")
    require(original.keys() == audited.keys() and all(
            original[key]["reaction_smiles"] == row["reaction_smiles"] for key, row in audited.items()),
            "input-audit.json: raw inputs disagree with the condition runner input.json")

    mapping = {}
    canonical_indices = {}
    indexed_reactions = {}
    for identity, row in audited.items():
        canonical = row.get("canonical_input")
        index = row.get("inference_index")
        length, maximum = row.get("token_length"), row.get("max_seq_length")
        require(row.get("status") == "ready" and row.get("reason") is None
                and row.get("unknown_tokens") == [] and present_text(canonical)
                and type(length) is int and type(maximum) is int and 0 < length <= maximum
                and type(index) is int and index > 0,
                f"input-audit.json: invalid or rejected input for {identity!r}")
        require(canonical_indices.setdefault(canonical, index) == index
                and indexed_reactions.setdefault(index, (canonical, length, maximum)) == (canonical, length, maximum),
                f"input-audit.json: ambiguous canonical inference group for {identity!r}")
        mapping[identity[1]] = {
            "match": methods[identity], "raw_reaction_smiles": row["reaction_smiles"],
            "runner_canonical_input": canonical,
            "token_length": length, "max_seq_length": maximum, "inference_index": index,
        }
    require(set(indexed_reactions) == set(range(1, len(indexed_reactions) + 1)),
            "input-audit.json: inference indices must be consecutive from 1")
    groups = condition_groups(directory / "conditions.csv", set(canonical_indices))
    for step in context["selected_route"]["steps"]:
        evidence = mapping[step["step_id"]]
        step["condition_input_audit"] = evidence
        step["condition_candidates"] = groups[evidence["runner_canonical_input"]]
    run.update(status="mapped", linked_to_route=True)


def write_json(path, value):
    path.write_text(json.dumps(value, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def write_tables(out, selected):
    steps = selected["steps"] if selected is not None else []
    step_columns = ("step_id", "forward_order", "depth", "depends_on", "reaction_smiles", "temperature", "time", "yield")
    with (out / "route-steps.csv").open("w", encoding="utf-8", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(step_columns)
        for step in steps:
            writer.writerow([json.dumps(step[key]) if key == "depends_on" else step[key] for key in step_columns])
    columns = ("step_id", "rank", *CONDITION_SLOTS, "beam_score", "source_csv_line")
    with (out / "condition-candidates.csv").open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=columns)
        writer.writeheader()
        for step in steps:
            for candidate in step["condition_candidates"]:
                writer.writerow({"step_id": step["step_id"], **candidate})


def build_context(route_run, out, route_index=0, condition_run=None):
    context = {
        "format": "solar-report-context", "schema_version": 1,
        "requested_route_index": route_index, "target": None, "route_run": None,
        "route_status": "invalid_route_artifacts", "selected_route": None,
        "exported_route_count": None, "exported_stock_solved_route_count": None,
        "condition_run": {"status": "not_run"},
        "yield_run": {"status": "not_run", "applicability": "unknown", "value": None},
        "raw_artifacts": {"route": {}, "condition": {}}, "errors": [],
    }
    inputs = []
    errors = (OSError, ValueError, csv.Error, RecursionError)
    try:
        inventory = context["raw_artifacts"]["route"]
        directory = copy_run(route_run, out, "route", inventory)
        inputs = get_route(directory, inventory, route_index, context)
    except errors as error:
        context["route_status"] = "invalid_route_artifacts"
        context["errors"].append({"source": "route", "message": str(error)})
    if condition_run is not None:
        try:
            inventory = context["raw_artifacts"]["condition"]
            directory = copy_run(condition_run, out, "condition", inventory)
            get_conditions(directory, inventory, inputs, context)
        except errors as error:
            context["condition_run"]["status"] = "rejected"
            context["errors"].append({"source": "condition", "message": str(error)})
    try:
        context["evidence_bundle"] = publish_evidence(context, out)
    except (OSError, ValueError) as error:
        context["evidence_bundle"] = {"status": "rejected", "reason": str(error)}
        context["errors"].append({"source": "evidence", "message": str(error)})
    write_json(out / "solar-context.json", context)
    write_json(out / "condition-input.json", inputs)
    write_tables(out, context["selected_route"])
    return context


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--route-run", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True, help="New output directory")
    parser.add_argument("--condition-run", type=Path)
    parser.add_argument("--route-index", type=int, default=0, help="Zero-based route index (default: 0)")
    args = parser.parse_args(argv)
    if args.route_index < 0:
        parser.error("--route-index must be nonnegative")
    try:
        args.out.mkdir(parents=True, exist_ok=False)
    except OSError as error:
        parser.error(f"cannot create output directory: {error}")
    context = build_context(args.route_run, args.out, args.route_index, args.condition_run)
    for error in context["errors"]:
        print(f"{error['source']}: {error['message']}", file=sys.stderr)
    print(args.out / "solar-context.json")
    return int(bool(context["errors"]))


if __name__ == "__main__":
    sys.exit(main())
