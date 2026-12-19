"""Produce exploratory Yield-BERT diagnostics using the pinned local USPTO checkpoint."""

import argparse
import hashlib
import json
import math
import os
import signal
import subprocess
import sys
import tempfile
import time
import traceback
from datetime import datetime, timezone
from importlib.metadata import version
from pathlib import Path


TIMEOUT = 240
MAX_TOKENS = 300
MODEL = "uspto_milligram_random_test_epochs_2_pretrained/checkpoint-30204-epoch-2"
REVISION = "d9e6b87ce1b881978490d68bfc00021e3b48127a"
PINS = {
    "pytorch_model.bin": "09b0e7d29dfc6745c4b44dd818f8947dbe2ce83dd82dbf14f1bf65b2bab13f1f",
    "config.json": "0016d8b032186bf307c9df89db3d2a8885137c81f4bdf2843f5cdb836d6aaa02",
    "model_args.json": "0662d4c634dc2cc1335569796fabe23b1d8f08ba705d69c933d192bc17e1b666",
    "vocab.txt": "399868a653e85549ce150af4a1f6cd2776240c6a3d951ced2120565f00f027fd",
}
SCALING = {
    "label_mean_fraction": 0.5682449635048635,
    "label_sample_std_fraction": 0.2665823839605277,
    "ddof": 1,
    "training_rows": 241632,
    "training_tsv_sha256": "b9209e815d69d2bd20bf64974fa4f0b7eb5fca5404bcfae509938a4d76ee434c",
    "formula": "100 * (z * label_sample_std_fraction + label_mean_fraction), without clipping",
}
SCENARIO = {
    "id": "route-reactants-and-products-only",
    "description": "Score the exact supplied reaction_smiles. No canonicalization or added conditions, solvents, catalysts, Parrot or ASKCOS components. Experimental conditions and scale are unknown.",
}


class RunError(ValueError):
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code


def now():
    return datetime.now(timezone.utc).isoformat()


def save(path, value):
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(value, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    temporary.replace(path)


def hashed(data):
    return {"bytes": len(data), "sha256": hashlib.sha256(data).hexdigest()}


def pin_checkpoint(root, snapshot=None):
    files = {}
    for name, expected in PINS.items():
        path = root / name
        if not path.is_file():
            raise RunError("checkpoint_missing", f"Missing pinned checkpoint file: {path}")
        data = path.read_bytes()
        digest = hashed(data)
        if digest["sha256"] != expected:
            raise RunError("checkpoint_hash_mismatch", f"{name} SHA-256 mismatch: {digest['sha256']}")
        if snapshot is not None:
            (snapshot / name).write_bytes(data)
        files[name] = digest
    return files


def validate_inputs(raw):
    if not isinstance(raw, list) or not raw:
        raise RunError("invalid_input", "Input must be a nonempty JSON array of reaction records.")
    chosen, seen = [], set()
    for index, row in enumerate(raw, 1):
        keys = ("target", "step_id", "reaction_smiles")
        if not isinstance(row, dict) or any(not isinstance(row.get(key), str) or not row[key].strip() for key in keys):
            raise RunError("invalid_input", f"Row {index} requires nonempty target, step_id and reaction_smiles strings.")
        reaction = row["reaction_smiles"]
        sides = reaction.split(">")
        if (len(sides) != 3 or sides[1] != "" or any(c.isspace() for c in reaction)
                or any(not component for side in (sides[0], sides[-1]) for component in side.split("."))):
            raise RunError("invalid_reaction_format", f"Row {index} must be reactants>>products with nonempty components and no reagent field.")
        key = (row["target"], row["step_id"])
        if key in seen:
            raise RunError("duplicate_step", f"Row {index} duplicates target/step_id {key!r}.")
        seen.add(key)
        chosen.append({field: row[field] for field in keys})
    return chosen


def token_check(tokenizer, reaction):
    pieces = tokenizer.tokenize(reaction)
    if "".join(pieces) != reaction:
        raise RunError("token_coverage", "The tokenizer skipped characters in the supplied reaction.")
    ids = tokenizer.convert_tokens_to_ids(pieces)
    if tokenizer.unk_token_id in ids:
        raise RunError("out_of_vocabulary", "At least one token is absent from the pinned model vocabulary.")
    length = len(ids) + 2  # CLS and SEP in the verified rxnfp tokenizer.
    if length > MAX_TOKENS:
        raise RunError("sequence_too_long", f"Input requires {length} tokens including special tokens. Maximum is {MAX_TOKENS}.")
    return length


def predict_row(entry, classifier):
    result = {**entry, "scenario_id": SCENARIO["id"], "applicability": "unknown", "validated_yield_percent": None}
    try:
        result["token_count_with_special_tokens"] = token_check(classifier.tokenizer, entry["reaction_smiles"])
        predictions, _ = classifier.predict([entry["reaction_smiles"]])
        # Legacy SimpleTransformers squeezes one regression result to a NumPy scalar/0-D array.
        try:
            z = float(predictions)
        except (TypeError, ValueError) as error:
            raise RunError("unexpected_prediction_count", "Expected one scalar for one reaction.") from error
        if not math.isfinite(z):
            raise RunError("nonfinite_prediction", "The model returned a nonfinite value.")
        value = 100 * (z * SCALING["label_sample_std_fraction"] + SCALING["label_mean_fraction"])
        result.update(status="exploratory", diagnostic={
            "normalized_prediction": z, "unclipped_model_percent": value, "outside_0_to_100": not 0 <= value <= 100,
        })
    except RunError as error:
        result.update(status="failed", error={"code": error.code, "message": str(error)})
    except Exception as error:
        result.update(status="failed", error={"code": "prediction_error", "message": str(error), "traceback": traceback.format_exc()})
    return result


def offline(event, _):
    if event in {"socket.connect", "socket.getaddrinfo", "socket.gethostbyname", "socket.gethostbyaddr", "socket.sendto"}:
        raise RuntimeError(f"Network access disabled during inference: {event}")


def worker(out, checkpoint):
    sys.addaudithook(offline)
    stage = "checkpoint_verification"
    try:
        with tempfile.TemporaryDirectory(dir=str(out / "temp")) as temporary:
            pin_checkpoint(checkpoint, Path(temporary))
            stage = "model_import"
            import torch
            from rxn_yields.core import SmilesClassificationModel

            packages = ("rxn-yields", "rxnfp", "simpletransformers", "transformers", "torch", "numpy", "wandb")
            save(out / "environment.json", {"python": sys.version, "interpreter": sys.executable,
                                             "versions": {name: version(name) for name in packages}})
            stage = "model_load"
            torch.set_num_threads(2)
            classifier = SmilesClassificationModel("bert", temporary, num_labels=1, use_cuda=False, local_files_only=True, args={
                "regression": True, "use_multiprocessing": False, "process_count": 1, "fp16": False, "n_gpu": 0,
                "wandb_project": None, "no_cache": True, "cache_dir": str(out / "features"), "eval_batch_size": 1,
                "output_dir": str(out / "outputs"), "best_model_dir": str(out / "best-model"),
                "tensorboard_dir": str(out / "tensorboard"), "manual_seed": 42,
            })
            if (str(classifier.device) != "cpu" or classifier.args["max_seq_length"] != MAX_TOKENS
                    or classifier.args["do_lower_case"] or not classifier.args["regression"]):
                raise RunError("model_configuration", "Expected case-sensitive CPU regression with a 300-token limit.")
            stage = "prediction"
            records = json.loads((out / "protocol.json").read_bytes())["inputs"]
            predictions = []
            for entry in records:
                predictions.append(predict_row(entry, classifier))
                save(out / "raw-predictions.json", predictions)
            return 0 if all(row["status"] == "exploratory" for row in predictions) else 1
    except Exception as error:
        save(out / "worker-error.json", {"stage": stage, "code": getattr(error, "code", "worker_error"),
                                        "message": str(error), "traceback": traceback.format_exc()})
        return 1


def stop_worker(process, stderr):
    if os.name == "nt":
        try:
            subprocess.run(["taskkill", "/PID", str(process.pid), "/T", "/F"], stdout=stderr, stderr=stderr,
                           timeout=10, check=False)
        except (OSError, subprocess.TimeoutExpired):
            pass
        if process.poll() is None:
            process.kill()
    else:
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
    process.wait()


def supervise(python, checkpoint, out):
    cache = out / "temp"
    cache.mkdir()
    overrides = {name: str(cache) for name in (
        "TEMP", "TMP", "TMPDIR", "HF_HOME", "XDG_CACHE_HOME", "XDG_CONFIG_HOME", "TRANSFORMERS_CACHE",
        "WANDB_DIR", "WANDB_CONFIG_DIR", "WANDB_CACHE_DIR", "PYTORCH_TRANSFORMERS_CACHE", "PYTORCH_PRETRAINED_BERT_CACHE",
        "WANDB_DATA_DIR", "WANDB_ARTIFACT_DIR", "TORCH_HOME", "MPLCONFIGDIR",
    )}
    overrides.update(HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1", HF_DATASETS_OFFLINE="1", CUDA_VISIBLE_DEVICES="-1",
                     WANDB_MODE="disabled", WANDB_DISABLED="true", TOKENIZERS_PARALLELISM="false", PYTHONHASHSEED="42",
                     OMP_NUM_THREADS="2", MKL_NUM_THREADS="2")
    command = [str(python), "-B", "-u", str(Path(__file__).resolve()), "--worker", str(out), str(checkpoint)]
    with (out / "stdout.log").open("wb") as stdout, (out / "stderr.log").open("wb") as stderr:
        with subprocess.Popen(command, cwd=out, env={**os.environ, **overrides}, stdout=stdout, stderr=stderr,
                              start_new_session=os.name != "nt") as process:
            try:
                process.wait(timeout=TIMEOUT)
            except subprocess.TimeoutExpired:
                stop_worker(process, stderr)
                return process.returncode, True
            except KeyboardInterrupt:
                stop_worker(process, stderr)
                raise
    return process.returncode, False


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("python", "checkpoint", "input", "out"):
        parser.add_argument(f"--{name}", type=Path, required=True)
    args = parser.parse_args(argv)
    out = args.out.resolve()
    try:
        out.mkdir(parents=True, exist_ok=False)
    except OSError as error:
        parser.error(f"cannot create new output directory: {error}")
    manifest_path = out / "manifest.json"
    manifest = {"schema_version": 1, "status": "running", "started_at_utc": now(), "timeout_seconds": TIMEOUT,
                "worker_python": str(args.python.resolve()), "input_source": str(args.input.resolve()),
                "checkpoint_path": str(args.checkpoint.resolve()), "runner": hashed(Path(__file__).read_bytes())}
    save(manifest_path, manifest)
    start, stage = time.monotonic(), "input_validation"
    try:
        original = args.input.read_bytes()
        (out / "input.json").write_bytes(original)
        inputs = validate_inputs(json.loads(original))
        manifest["input_rows"] = len(inputs)
        stage = "checkpoint_verification"
        checkpoint = args.checkpoint.resolve()
        files = pin_checkpoint(checkpoint)
        save(out / "protocol.json", {"declared_at_utc": now(), "model": MODEL, "revision": REVISION,
                                     "checkpoint_files": files, "normalization": SCALING, "scenario": SCENARIO,
                                     "inputs": inputs, "timeout_seconds": TIMEOUT, "max_tokens": MAX_TOKENS,
                                     "cpu_threads": 2, "seed": 42, "input": hashed(original)})
        stage = "worker"
        python = args.python.resolve()
        if not python.is_file():
            raise RunError("python_missing", f"Worker interpreter does not exist: {python}")
        code, timed_out = supervise(python, checkpoint, out)
        manifest["worker_return_code"] = code
        errors = out / "worker-error.json"
        predictions = out / "raw-predictions.json"
        rows = json.loads(predictions.read_bytes()) if predictions.is_file() else []
        recorded_failures = [{"target": row["target"], "step_id": row["step_id"], **row["error"]}
                             for row in rows if row["status"] == "failed"]
        exploratory = sum(row["status"] == "exploratory" for row in rows)
        manifest.update(exploratory_rows=exploratory, failure_records=recorded_failures)
        if timed_out:
            manifest.update(status="timeout", error={"code": "hard_timeout", "message": f"Worker exceeded {TIMEOUT} seconds."})
        elif errors.exists():
            manifest.update(status="failed", error=json.loads(errors.read_bytes()))
        elif len(rows) != len(inputs) or (code != 0 and not recorded_failures):
            raise RunError("worker_exit", "Worker exited without a complete outcome. See stderr.log.")
        else:
            manifest["status"] = "completed" if code == 0 and not recorded_failures else "partial" if exploratory else "failed"
    except KeyboardInterrupt:
        manifest.update(status="failed", error={"code": "interrupted", "stage": stage, "message": "Run interrupted."})
    except Exception as error:
        code = "invalid_input" if stage == "input_validation" else "runner_error"
        manifest.update(status="failed", error={"code": getattr(error, "code", code), "stage": stage, "message": str(error)})
    manifest.update(finished_at_utc=now(), elapsed_seconds=round(time.monotonic() - start, 3))
    manifest["artifacts"] = {path.name: hashed(path.read_bytes()) for path in sorted(out.iterdir())
                             if path.is_file() and path != manifest_path and not path.name.endswith(".tmp")}
    save(manifest_path, manifest)
    print(f"{manifest['status']}: {manifest_path}")
    return 0 if manifest["status"] == "completed" else 1


if __name__ == "__main__":
    if len(sys.argv) == 4 and sys.argv[1] == "--worker":
        sys.exit(worker(Path(sys.argv[2]), Path(sys.argv[3])))
    sys.exit(main())
