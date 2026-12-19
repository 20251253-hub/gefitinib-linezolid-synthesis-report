"""Publish the evidence-schema subset of a checked generic report context."""

import json

if __package__:
    from .validate_evidence import validate_bundle
else:
    from validate_evidence import validate_bundle


def text(value):
    return isinstance(value, str) and bool(value.strip())


def model_run(run_id, model, version, status, record=None):
    return {
        "run_id": run_id, "model": model, "model_version": version, "status": status,
        "source": record["source"] if record else None,
        "sha256": record["sha256"] if record else None,
    }


def failure(run_id, message):
    return {"run_id": run_id, "message": message}


def publish_evidence(context, out):
    if context["errors"]:
        return {"status": "unavailable", "reason": "context has rejected artifacts"}
    target = context["target"] or {}
    smiles = (target.get("validated") or {}).get("canonical_isomeric_smiles")
    if not text(smiles):
        return {"status": "unavailable", "reason": "no validated target structure"}

    route = context["route_run"]
    route_state = route["status"]
    if route_state == "running":
        return {"status": "unavailable", "reason": "route run is still running"}
    packages = (route.get("environment") or {}).get("packages")
    version = packages.get("aizynthfinder") if isinstance(packages, dict) else None
    if route_state == "completed" and not text(version):
        return {"status": "unavailable", "reason": "completed route is missing its model version"}

    raw = context["raw_artifacts"]
    route_completed = route_state == "completed"
    runs = [model_run(
        "route", "AiZynthFinder", version if text(version) else None,
        "success" if route_completed else "failed",
        raw["route"]["routes.json" if route_completed else "result.json"],
    )]
    failures = []
    if not route_completed:
        error = route.get("error")
        detail = error.get("message") if isinstance(error, dict) else None
        failures.append(failure("route", detail if text(detail) else f"Route run status: {route_state}."))
    elif context["route_status"] in ("no_routes", "no_reactions"):
        failures.append(failure("route", f"Route selection status: {context['route_status']}."))

    conditions = context["condition_run"]
    condition_state = conditions["status"]
    if condition_state == "mapped":
        checkpoint = conditions["manifest"]["checkpoint_sha256"]
        runs.append(model_run("conditions", "Parrot", f"checkpoint-sha256:{checkpoint}",
                              "success", raw["condition"]["conditions.csv"]))
    elif condition_state == "not_run":
        runs.append(model_run("conditions", "Parrot", None, "not_run"))
    elif conditions.get("linked_to_route"):
        runs.append(model_run("conditions", "Parrot", None, "failed", raw["condition"]["process.json"]))
        failures.append(failure("conditions", f"Parrot run status: {condition_state}. See raw artifacts."))

    runs.append(model_run("yield", "Yield prediction (unselected model)", None, "not_run"))
    steps = []
    estimates = []
    for step in (context["selected_route"] or {}).get("steps", []):
        metadata = step.get("source_metadata")
        label = metadata.get("classification") if isinstance(metadata, dict) else None
        steps.append({
            "step_id": step["step_id"], "reactants": step["reactants"], "product": step["product"],
            "reaction_class": label if text(label) else "unclassified",
        })
        estimates.append({
            "step_id": step["step_id"], "run_id": "yield", "quantity": "yield", "value": None,
            "evidence_kind": "prediction", "applicability": "unknown", "source_locator": None,
            "rationale": "The generic pipeline did not run a yield model for this step.",
        })
    name = target.get("name")
    bundle = {
        "schema_version": 1, "target": {"name": name if text(name) else smiles, "smiles": smiles},
        "runs": runs, "steps": steps, "estimates": estimates, "failures": failures,
    }
    destination = out / "evidence.json"
    staged = out / "evidence.json.tmp"
    try:
        staged.write_text(json.dumps(bundle, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        validate_bundle(staged)
        staged.replace(destination)
    finally:
        staged.unlink(missing_ok=True)
    return {"status": "validated", "path": destination.name}
