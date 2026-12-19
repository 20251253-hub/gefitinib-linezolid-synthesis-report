"""Run a bounded local AiZynthFinder search for one explicit SMILES."""

import argparse
import hashlib
import json
import os
import random
import signal
import subprocess
import sys
import time
import traceback
from dataclasses import asdict
from datetime import datetime, timezone
from importlib.metadata import version
from pathlib import Path


SEED = 42
MAX_ITERATIONS = 100
SEARCH_SECONDS = 60
MAX_TRANSFORMS = 6
HARD_TIMEOUT = 180
SUPPORTED_VERSION = "4.4.1"
ASSET_FILES = {
    "expansion": "uspto_model.onnx",
    "filter": "uspto_filter_model.onnx",
    "templates": "uspto_unique_templates.csv.gz",
    "stock": "zinc_stock.hdf5",
}


class RunFailure(Exception):
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code


def utc_now():
    return datetime.now(timezone.utc).isoformat()


def write_json(path, document):
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(document, indent=2) + "\n", encoding="utf-8")
    temporary.replace(path)


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def fingerprint(path):
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return {"bytes": path.stat().st_size, "sha256": digest.hexdigest()}


def validate_target(raw_smiles):
    from rdkit import Chem
    from rdkit.Chem import rdMolDescriptors

    smiles = raw_smiles.strip()
    options = Chem.SmilesParserParams()
    options.parseName = False
    options.allowCXSMILES = False
    molecule = Chem.MolFromSmiles(smiles, options) if smiles and not any(c.isspace() for c in smiles) else None
    if molecule is None or molecule.GetNumAtoms() == 0:
        raise RunFailure("invalid_smiles", "Supply a nonempty SMILES for one molecule.")
    if len(Chem.GetMolFrags(molecule)) != 1:
        raise RunFailure("disconnected_target", "The SMILES describes multiple fragments. Supply the intended single target explicitly.")
    if any(atom.GetAtomicNum() == 0 for atom in molecule.GetAtoms()):
        raise RunFailure("placeholder_atom", "The target contains a wildcard or placeholder atom.")

    stereo = [{"type": str(site.type), "centered_on": int(site.centeredOn)}
              for site in Chem.FindPotentialStereo(molecule)
              if site.specified != Chem.StereoSpecified.Specified]
    warnings = []
    if stereo:
        warnings.append({"code": "unspecified_stereo", "sites": stereo,
                         "message": "Potential stereochemistry is unspecified. The search uses the submitted representation."})
    formal_charge = Chem.GetFormalCharge(molecule)
    if formal_charge:
        warnings.append({"code": "charged_target", "formal_charge": formal_charge,
                         "message": "The search uses the formal charge supplied in the SMILES."})
    return {
        "input_smiles": smiles,
        "canonical_isomeric_smiles": Chem.MolToSmiles(molecule, isomericSmiles=True),
        "inchi_key": Chem.MolToInchiKey(molecule),
        "formula": rdMolDescriptors.CalcMolFormula(molecule),
        "formal_charge": formal_charge,
        "warnings": warnings,
    }


def run_search(out, request, target, paths, runtime):
    # Eagerly load ONNX Runtime DLLs before importing AiZynthFinder on Windows.
    import onnxruntime
    import numpy as np
    from aizynthfinder.aizynthfinder import AiZynthFinder

    random.seed(SEED)
    np.random.seed(SEED)
    onnxruntime.set_seed(SEED)
    config = {
        "search": request["search"],
        "post_processing": {"min_routes": 5, "max_routes": 25, "all_routes": False},
        "expansion": {"uspto": {"type": "template-based", "model": str(paths["expansion"]),
                               "template": str(paths["templates"]), "use_remote_models": False}},
        "filter": {"uspto": {"type": "quick-filter", "model": str(paths["filter"]), "use_remote_models": False}},
        "stock": {"zinc": {"type": "inchiset", "path": str(paths["stock"])}},
    }
    write_json(out / "config.json", config)
    runtime["stage"] = "model_load"
    finder = AiZynthFinder(configdict=config)
    finder.expansion_policy.select("uspto")
    finder.filter_policy.select("uspto")
    finder.stock.select("zinc")
    effective_search = asdict(finder.config.search)
    if any(effective_search.get(key) != val for key, val in request["search"].items()):
        raise RunFailure("unsupported_limits", "The installed search settings differ from the requested bounds.")
    expansion = finder.expansion_policy["uspto"]
    filter_policy = finder.filter_policy["uspto"]
    providers = {
        "expansion": expansion.model.model.get_providers(),
        "filter": filter_policy.model.model.get_providers(),
    }
    if any(available != ["CPUExecutionProvider"] for available in providers.values()):
        raise RunFailure("non_cpu_model", f"Expected CPU-only model execution, got {providers}.")

    runtime["stage"] = "tree_preparation"
    finder.target_smiles = target["input_smiles"]
    initially_in_stock = finder.target_mol in finder.stock
    finder.prepare_tree()
    if finder.target_mol.inchi_key != target["inchi_key"]:
        raise RunFailure("target_identity_changed", "AiZynthFinder target differs from the validated input.")
    stock_after = finder.target_mol in finder.stock
    root_flags = finder.tree.root.state.in_stock_list
    write_json(out / "effective.json", {
        "search": effective_search, "post_processing": asdict(finder.config.post_processing),
        "selection": {"expansion": "uspto", "filter": "uspto", "stock": "zinc"},
        "onnx_providers": providers, "stock_size": len(finder.stock),
        "target_initially_in_stock": initially_in_stock, "target_in_stock_after_prepare": stock_after,
        "root_in_stock_list": root_flags,
    })
    if stock_after or any(root_flags):
        raise RunFailure("target_in_stock", "Tree preparation failed to exclude the target from stock.")

    runtime["stage"] = "search"
    try:
        finder.tree_search(show_progress=False)
    finally:
        write_json(out / "search-stats.json", finder.search_stats)
        write_json(out / "tree-profiling.json", finder.tree.profiling)
        temporary_tree = out / "tree.json.tmp"
        finder.tree.serialize(str(temporary_tree))
        temporary_tree.replace(out / "tree.json")

    runtime["stage"] = "route_export"
    finder.build_routes()
    statistics = finder.extract_statistics()
    write_json(out / "statistics.json", statistics)
    routes = [{"route": route.to_dict(include_metadata=True), "is_solved": bool(route.is_solved)}
              for route in finder.routes.reaction_trees]
    write_json(out / "routes.json", routes)
    return {
        "iterations": finder.search_stats["iterations"],
        "search_seconds": finder.search_stats["time"],
        "max_observed_transforms": statistics["max_transforms"],
        "exported_routes": len(routes),
        "exported_stock_solved_routes": sum(entry["is_solved"] for entry in routes),
        "tree_stock_solved_terminal_nodes": statistics["number_of_solved_routes"],
    }


def worker_main(out):
    runtime = {"status": "failed", "stage": "input_validation"}
    try:
        request = read_json(out / "input.json")
        target = validate_target(request["smiles"])
        write_json(out / "target.json", target)
        runtime["stage"] = "asset_validation"
        paths = {key: Path(request["assets"]) / filename for key, filename in ASSET_FILES.items()}
        missing = [str(path) for path in paths.values() if not path.is_file()]
        if missing:
            raise RunFailure("missing_assets", "Missing required asset files: " + ", ".join(missing))

        runtime["stage"] = "environment_validation"
        packages = ("rdkit", "aizynthfinder", "onnxruntime", "numpy", "pandas", "rdchiral", "tables", "psutil", "networkx")
        packages = {package: version(package) for package in packages}
        write_json(out / "environment.json", {"python": sys.version, "interpreter": sys.executable, "packages": packages})
        if packages["aizynthfinder"] != SUPPORTED_VERSION:
            raise RunFailure("unsupported_model_api", f"Expected AiZynthFinder {SUPPORTED_VERSION}, got {packages['aizynthfinder']}.")

        runtime["stage"] = "asset_fingerprinting"
        write_json(out / "assets.json", {key: {"path": str(path), **fingerprint(path)} for key, path in paths.items()})
        runtime["stage"] = "model_import"
        summary = run_search(out, request, target, paths, runtime)
        runtime.update(status="completed", stage="finished", summary=summary)
    except RunFailure as error:
        runtime["error"] = {"code": error.code, "message": str(error)}
    except Exception as error:
        if runtime["stage"] == "input_validation" and isinstance(error, ImportError):
            code = "missing_validation_runtime"
        elif runtime["stage"] in {"environment_validation", "model_import"}:
            code = "model_environment_error"
        else:
            code = runtime["stage"] + "_error"
        runtime["error"] = {"code": code, "message": str(error), "traceback": traceback.format_exc()}
    write_json(out / "worker-result.json", runtime)
    return 0 if runtime["status"] == "completed" else 1


def stop_worker(process, log):
    if os.name == "nt":
        # The Windows virtualenv launcher can have a separate Python child.
        try:
            subprocess.run(["taskkill", "/PID", str(process.pid), "/T", "/F"],
                           stdout=log, stderr=log, timeout=10, check=False)
        except (OSError, subprocess.TimeoutExpired) as error:
            print(f"Process-tree termination: {error}", file=sys.stderr)
        if process.poll() is None:
            process.kill()
    else:
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
    process.wait()


def supervise(out):
    temporary = out / "temp"
    temporary.mkdir()
    env = {**os.environ, "PYTHONHASHSEED": str(SEED), "CUDA_VISIBLE_DEVICES": "-1",
           "TMP": str(temporary), "TEMP": str(temporary), "TMPDIR": str(temporary),
           "XDG_CACHE_HOME": str(temporary), "MPLCONFIGDIR": str(temporary)}
    command = [sys.executable, "-B", "-u", str(Path(__file__).resolve()), "--worker", str(out)]
    with (out / "stdout.log").open("wb") as stdout, (out / "stderr.log").open("wb") as stderr:
        with subprocess.Popen(command, cwd=out, env=env, stdout=stdout, stderr=stderr,
                              start_new_session=os.name != "nt") as process:
            try:
                process.wait(timeout=HARD_TIMEOUT)
            except subprocess.TimeoutExpired:
                stop_worker(process, stderr)
                return {"status": "timeout", "stage": "worker", "return_code": process.returncode,
                        "error": {"code": "hard_timeout", "message": f"Worker exceeded {HARD_TIMEOUT} seconds."}}
            except KeyboardInterrupt:
                stop_worker(process, stderr)
                raise
    outcome_path = out / "worker-result.json"
    if not outcome_path.is_file():
        return {"status": "failed", "stage": "worker", "return_code": process.returncode,
                "error": {"code": "worker_exit", "message": "Worker exited without a result. See stderr.log."}}
    outcome = read_json(outcome_path)
    outcome["return_code"] = process.returncode
    if outcome["status"] == "completed" and process.returncode != 0:
        outcome.update(status="failed", error={"code": "worker_exit", "message": "Worker returned a nonzero exit code."})
    return outcome


def bounded_positive(value, maximum):
    number = int(value)
    if not 1 <= number <= maximum:
        raise argparse.ArgumentTypeError(f"must be an integer from 1 to {maximum}")
    return number


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--smiles", required=True, help="Explicit target SMILES")
    parser.add_argument("--name", help="Optional display label")
    parser.add_argument("--assets", required=True, type=Path, help="Directory with the four local model and stock files")
    parser.add_argument("--out", required=True, type=Path, help="New run directory")
    parser.add_argument("--max-iterations", default=MAX_ITERATIONS, type=lambda value: bounded_positive(value, MAX_ITERATIONS))
    parser.add_argument("--search-seconds", default=SEARCH_SECONDS, type=lambda value: bounded_positive(value, SEARCH_SECONDS))
    args = parser.parse_args(argv)
    out = args.out.resolve()
    try:
        out.mkdir(parents=True, exist_ok=False)
    except OSError as error:
        parser.error(f"cannot create new output directory: {error}")
    request = {
        "smiles": args.smiles, "name": args.name, "assets": str(args.assets.resolve()),
        "seed": SEED, "external_timeout_seconds": HARD_TIMEOUT,
        "search": {"algorithm": "mcts", "iteration_limit": args.max_iterations, "time_limit": args.search_seconds,
                   "max_transforms": MAX_TRANSFORMS, "return_first": False, "exclude_target_from_stock": True},
    }
    write_json(out / "input.json", request)
    result_path = out / "result.json"
    result = {"schema_version": 1, "status": "running", "started_at_utc": utc_now(),
              "runner": fingerprint(Path(__file__)), "input": fingerprint(out / "input.json")}
    write_json(result_path, result)
    started = time.monotonic()
    try:
        result.update(supervise(out))
    except KeyboardInterrupt:
        result.update(status="failed", stage="supervisor", error={"code": "interrupted", "message": "Run interrupted."})
    except Exception as error:
        result.update(status="failed", stage="supervisor",
                      error={"code": "supervisor_error", "message": str(error), "traceback": traceback.format_exc()})
    result["finished_at_utc"] = utc_now()
    result["elapsed_seconds"] = round(time.monotonic() - started, 3)
    result["warnings"] = read_json(out / "target.json")["warnings"] if (out / "target.json").is_file() else []
    result["artifacts"] = {path.name: fingerprint(path) for path in sorted(out.iterdir())
                           if path.is_file() and path != result_path and not path.name.endswith(".tmp")}
    write_json(result_path, result)
    print(f"{result['status']}: {result_path}")
    return 0 if result["status"] == "completed" else 1


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "--worker":
        sys.exit(worker_main(Path(sys.argv[2])))
    sys.exit(main())
