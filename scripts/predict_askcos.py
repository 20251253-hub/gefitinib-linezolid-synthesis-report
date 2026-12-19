"""Run local ASKCOS v2 FP-small condition inference on CPU."""
import argparse
from datetime import datetime, timezone
import hashlib
from importlib.metadata import version
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import time
import traceback


MODEL_ID = "fp-small-20191118"
TIMEOUT_SECONDS = 240
THREADS = 2
TOP_N = 3
MAX_REACTANTS = 5
MAX_REACTANT_ATOMS = 50
IDENTITY_FIELDS = ("target", "step_id", "reaction_smiles")
SOURCE_ENTRY = Path("app/v2/services/recommender.py")
OUTPUT_ARTIFACTS = (
    "input.json", "input-audit.json", "results.json", "protocol.json", "manifest.json",
    "asset-manifest.json", "worker-result.json", "stdout.log", "stderr.log",
)


def write_json(path, value):
    temporary = path.with_suffix(".json.tmp")
    temporary.write_text(json.dumps(value, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    temporary.replace(path)


def fingerprint(path):
    digest = hashlib.sha256()
    size = 0
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
            size += len(block)
    return {"bytes": size, "sha256": digest.hexdigest()}


def validate_inputs(inputs):
    if not isinstance(inputs, list) or not inputs:
        raise ValueError("Expected a nonempty JSON array of reaction records")
    seen = set()
    records = []
    for index, row in enumerate(inputs):
        if not isinstance(row, dict) or any(
            not isinstance(row.get(key), str) or not row[key].strip() for key in IDENTITY_FIELDS
        ):
            raise ValueError(f"Input row {index}: expected target, step_id and reaction_smiles strings")
        identity = row["target"].strip(), row["step_id"].strip()
        if identity in seen:
            raise ValueError(f"Input row {index}: duplicate target/step ID {identity!r}")
        seen.add(identity)
        parts = row["reaction_smiles"].split(">")
        if (len(parts) != 3 or parts[1] or not parts[0] or not parts[2]
                or any(character.isspace() for character in row["reaction_smiles"])
                or any(not component for side in (parts[0], parts[2]) for component in side.split("."))):
            raise ValueError(f"Input row {index}: expected forward reactants>>products with nonempty components")
        if len(parts[0].split(".")) > MAX_REACTANTS:
            raise ValueError(f"Input row {index}: maximum {MAX_REACTANTS} reactant components")
        records.append({key: row[key] for key in IDENTITY_FIELDS})
    return records


def audit_reactions(inputs, chem):
    audit = []
    for row in inputs:
        left, right = row["reaction_smiles"].split(">>")
        reactants = [chem.MolFromSmiles(smiles) for smiles in left.split(".")]
        products = [chem.MolFromSmiles(smiles) for smiles in right.split(".")]
        if any(mol is None or not mol.GetNumAtoms() or any(atom.GetAtomicNum() == 0 for atom in mol.GetAtoms())
               for mol in reactants + products):
            raise ValueError(f"Invalid molecular SMILES for {(row['target'], row['step_id'])!r}")
        atoms = sum(molecule.GetNumAtoms() for molecule in reactants)
        if atoms > MAX_REACTANT_ATOMS:
            raise ValueError(f"{(row['target'], row['step_id'])!r}: maximum {MAX_REACTANT_ATOMS} reactant atoms")
        audit.append(dict(row, reactant_atoms=atoms, reactant_count=len(reactants)))
    return audit


def model_assets(root, config):
    files = {Path(config.reagents_path)}
    for directory in (config.reagents_model_path, config.temperature_model_path,
                      config.reagent_quantity_model_path, config.reactant_quantity_model_path):
        directory = Path(directory)
        variables = directory / "variables"
        shards = sorted(variables.glob("variables.data-*-of-*"))
        for path in (directory / "saved_model.pb", variables / "variables.index"):
            if not path.is_file():
                raise FileNotFoundError(f"Missing SavedModel file: {path}")
        if not shards:
            raise FileNotFoundError(f"Missing SavedModel variable data in {variables}")
        files.update(path for path in directory.rglob("*") if path.is_file())
    return {path.resolve().relative_to(root).as_posix(): fingerprint(path) for path in sorted(files)}


def run_worker(source, models, out):
    sys.path.insert(0, str(source))
    os.environ["app_V2_DIR"] = str(models)
    stage = "runtime_import"
    try:
        from rdkit import Chem

        stage = "reaction_validation"
        inputs = validate_inputs(json.loads((out / "input.json").read_bytes()))
        write_json(out / "input-audit.json", audit_reactions(inputs, Chem))

        stage = "runtime_import"
        import tensorflow as tf
        from app.v2.services import recommender

        if Path(recommender.__file__).resolve() != (source / SOURCE_ENTRY).resolve():
            raise ValueError("The imported recommender did not come from --source")
        tf.config.set_visible_devices([], "GPU")
        tf.config.threading.set_inter_op_parallelism_threads(THREADS)
        tf.config.threading.set_intra_op_parallelism_threads(THREADS)

        stage = "asset_fingerprinting"
        config = recommender.DEFAULT_CONFIG.model_configs[MODEL_ID]
        source_files = {path.relative_to(source).as_posix(): fingerprint(path)
                        for path in sorted((source / "app").rglob("*.py"))}
        write_json(out / "manifest.json", {
            "model": "ASKCOS v2 FP-small", "checkpoint": MODEL_ID,
            "fingerprint_length": config.length, "radius": config.radius,
            "versions": {package: version(package) for package in ("tensorflow", "keras", "numpy", "rdkit")},
            "source_repository": "https://gitlab.com/mlpds_mit/askcosv2/context_recommender",
            "interface": "ReactionContextRecommenderFP.recommend",
            "source_files": source_files, "temperature_unit": "K", "amount_unit": "unverified",
        })
        write_json(out / "asset-manifest.json", {"checkpoint": MODEL_ID, "model_files": model_assets(models, config)})

        stage = "model_load"
        print(f"Loading {MODEL_ID} SavedModels", flush=True)
        model = recommender.ReactionContextRecommenderFP(model_name=MODEL_ID)
        model.load_models()
        stage = "inference"
        results = []
        for row in inputs:
            print("Predicting", row["target"], row["step_id"], flush=True)
            try:
                candidates = model.recommend(row["reaction_smiles"], reagents=None, n_conditions=TOP_N)
                # Normalize NumPy scalars while preserving each candidate as a complete set.
                candidates = json.loads(json.dumps(candidates, default=lambda value: value.tolist(), allow_nan=False))
                result = dict(row, status="success" if candidates else "no_candidates", candidates=candidates)
            except Exception as error:
                result = dict(row, status="failed", error=str(error), traceback=traceback.format_exc())
            results.append(result)
            write_json(out / "results.json", results)
        successes = sum(row["status"] == "success" for row in results)
        status = "completed" if successes == len(inputs) else "partial" if successes else "failed"
        outcome = {"status": status, "stage": stage, "input_count": len(inputs),
                   "processed_count": len(results), "successful_count": successes}
        if status != "completed":
            outcome["error"] = "One or more predictions failed or returned no candidates. See results.json."
    except Exception as error:
        outcome = {"status": "invalid_input" if stage == "reaction_validation" else "failed",
                   "stage": stage, "error": str(error), "traceback": traceback.format_exc()}
    write_json(out / "worker-result.json", outcome)
    return 0 if outcome["status"] == "completed" else 1


def stop_worker(process, stderr):
    termination_error = None
    if os.name == "nt":
        try:
            subprocess.run(["taskkill", "/PID", str(process.pid), "/T", "/F"],
                           stdout=stderr, stderr=stderr, timeout=10, check=True)
        except (OSError, subprocess.SubprocessError) as error:
            termination_error = error
        if process.poll() is None:
            process.kill()
    else:
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
    process.wait(timeout=10)
    if termination_error is not None:
        raise OSError(f"Could not confirm worker tree termination: {termination_error}") from termination_error


def supervise(args, out):
    environment = {**os.environ, "CUDA_VISIBLE_DEVICES": "-1", "TF_CPP_MIN_LOG_LEVEL": "1",
                   "PYTHONDONTWRITEBYTECODE": "1", "OMP_NUM_THREADS": str(THREADS),
                   "TEMP": str(out), "TMP": str(out), "TMPDIR": str(out)}
    command = [str(args.python.resolve()), "-B", "-u", str(Path(__file__).resolve()), "--worker",
               "--source", str(args.source.resolve()), "--models", str(args.models.resolve()), "--out", str(out)]
    with (out / "stdout.log").open("wb") as stdout, (out / "stderr.log").open("wb") as stderr:
        process = subprocess.Popen(command, cwd=out, env=environment, stdout=stdout, stderr=stderr,
                                   start_new_session=os.name != "nt")
        try:
            process.wait(timeout=TIMEOUT_SECONDS)
        except subprocess.TimeoutExpired:
            outcome = {"status": "timeout", "stage": "worker",
                       "error": f"Worker exceeded {TIMEOUT_SECONDS} seconds"}
            try:
                stop_worker(process, stderr)
            except (OSError, subprocess.TimeoutExpired) as error:
                outcome["termination_error"] = str(error)
            return dict(outcome, returncode=process.returncode)
        except KeyboardInterrupt:
            try:
                stop_worker(process, stderr)
            except (OSError, subprocess.TimeoutExpired) as error:
                return {"status": "failed", "stage": "worker", "error": "Run interrupted",
                        "termination_error": str(error), "returncode": process.returncode}
            raise
    worker_result = out / "worker-result.json"
    if not worker_result.is_file():
        return {"status": "failed", "stage": "worker", "returncode": process.returncode,
                "error": "Worker exited without a result. See stderr.log."}
    outcome = json.loads(worker_result.read_bytes())
    if not isinstance(outcome, dict) or outcome.get("status") not in ("completed", "partial", "failed", "invalid_input"):
        raise ValueError("Invalid worker-result.json status")
    outcome["returncode"] = process.returncode
    if outcome["status"] == "completed" and process.returncode != 0:
        outcome.update(status="failed", error="Worker returned a nonzero exit code")
    return outcome


def run(args, out):
    started = time.monotonic()
    protocol = {
        "checkpoint": MODEL_ID, "top_n": TOP_N, "timeout_seconds": TIMEOUT_SECONDS,
        "cpu_threads": THREADS, "temperature_unit": "K", "amount_unit": "unverified",
        "max_reactants": MAX_REACTANTS, "max_reactant_atoms": MAX_REACTANT_ATOMS,
        "condition_reagents_constraint": None, "input_sha256": None,
        "started_at_utc": datetime.now(timezone.utc).isoformat(),
        "runner": fingerprint(Path(__file__)),
    }
    stage = "input_validation"
    try:
        raw_input = args.input.read_bytes()
        (out / "input.json").write_bytes(raw_input)
        protocol["input_sha256"] = hashlib.sha256(raw_input).hexdigest()
        protocol["input_bytes"] = len(raw_input)
        inputs = validate_inputs(json.loads(raw_input))
        protocol["input_count"] = len(inputs)
        stage = "asset_validation"
        if not (args.source / SOURCE_ENTRY).is_file():
            raise FileNotFoundError(f"--source must contain {SOURCE_ENTRY.as_posix()}")
        if not (args.models / "stage0").is_dir():
            raise FileNotFoundError("--models must point to the extracted v2 directory containing stage0")
        stage = "worker_launch"
        write_json(out / "protocol.json", protocol)
        outcome = supervise(args, out)
    except KeyboardInterrupt:
        outcome = {"status": "failed", "stage": stage, "error": "Run interrupted"}
    except (OSError, ValueError, subprocess.TimeoutExpired) as error:
        outcome = {"status": "invalid_input" if stage == "input_validation" else "failed",
                   "stage": stage, "error": str(error)}
    finally:
        if not (out / "protocol.json").is_file():
            write_json(out / "protocol.json", protocol)
    outcome["artifacts"] = {}
    if "termination_error" not in outcome:
        try:
            outcome["artifacts"] = {
                name: fingerprint(out / name) for name in OUTPUT_ARTIFACTS if (out / name).is_file()
            }
        except OSError as error:
            outcome["artifact_error"] = f"Cannot fingerprint output artifacts: {error}"
            if outcome["status"] == "completed":
                outcome["status"] = "failed"
        if outcome["status"] == "completed":
            missing = set(OUTPUT_ARTIFACTS) - outcome["artifacts"].keys()
            if missing:
                outcome["status"] = "failed"
                outcome["artifact_error"] = "Missing output artifacts: " + ", ".join(sorted(missing))
    outcome["elapsed_seconds"] = round(time.monotonic() - started, 3)
    write_json(out / "process.json", outcome)
    print(f"{outcome['status']}: {out / 'process.json'}")
    return 0 if outcome["status"] == "completed" else 1


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    parser = argparse.ArgumentParser(description=__doc__)
    if argv[:1] == ["--worker"]:
        for option in ("source", "models", "out"):
            parser.add_argument("--" + option, type=Path, required=True)
        args = parser.parse_args(argv[1:])
        return run_worker(args.source.resolve(), args.models.resolve(), args.out.resolve())
    for option in ("python", "source", "models", "input", "out"):
        parser.add_argument("--" + option, required=True, type=Path)
    args = parser.parse_args(argv)
    out = args.out.resolve()
    try:
        out.mkdir(parents=True, exist_ok=False)
    except OSError as error:
        parser.error(f"cannot create new output directory: {error}")
    return run(args, out)


if __name__ == "__main__":
    sys.exit(main())
