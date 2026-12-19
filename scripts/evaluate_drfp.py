"""Replay the pinned AZ ELN product-group holdout using a local CSV."""

import argparse
import hashlib
import inspect
from io import BytesIO
import json
import os
import random
import signal
import subprocess
import sys
import time
import traceback
from datetime import datetime, timezone
from importlib.metadata import version
from pathlib import Path


SCRIPT = Path(__file__).resolve()
PROTOCOL = SCRIPT.parents[1] / "examples/enriched/research/controls/drfp-protocol.json"
PROTOCOL_SHA256 = "b77fae01454fb8f0877797927df18d38955341137ea7f61ae09de1381042aa1a"
DATA_FILE = "raw-az_no_rdkit.csv"
SPLIT_COLUMNS = ["raw_row_index", "id", "canonical_product_group"]
SPLIT_ARTIFACTS = {
    DATA_FILE, "protocol.json", "environment.json", "excluded-rows.csv",
    "split-ids.csv", "split-summary.json", "stdout.log", "stderr.log",
}
FIT_ARTIFACTS = {"model.joblib", "holdout-predictions.csv", "metrics.json"}


def utc_now():
    return datetime.now(timezone.utc).isoformat()


def save(path, value):
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(value, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    temporary.replace(path)


def pinned_bytes(path, expected_sha256, label):
    data = path.read_bytes()
    if hashlib.sha256(data).hexdigest() != expected_sha256:
        raise ValueError(f"{label} does not match the frozen SHA-256")
    return data


def fingerprint(path):
    with path.open("rb") as source:
        return {"bytes": path.stat().st_size, "sha256": hashlib.file_digest(source, "sha256").hexdigest()}


def prepare_data(frame, chem, np, pd):
    fields = ("reactant_smiles", "solvent_smiles", "base_smiles", "product_smiles")
    if (not {"id", "yield", *fields}.issubset(frame.columns) or not frame["id"].is_unique
            or frame["id"].isna().any() or frame["id"].str.strip().eq("").any()):
        raise ValueError("Dataset is missing expected columns or unique nonempty IDs")
    yields = pd.to_numeric(frame["yield"], errors="coerce")
    included, excluded = [], []
    for position, values in enumerate(frame.to_dict(orient="records")):
        row = {"raw_row_index": position, "id": values["id"], "raw_yield": values["yield"]}
        measured = yields.iloc[position]
        if not np.isfinite(measured):
            excluded.append({**row, "reason": "missing_or_nonfinite_yield"})
            continue
        if not 0 <= measured <= 100:
            excluded.append({**row, "reason": "yield_outside_0_to_100"})
            continue
        smiles = [values[field].strip() for field in fields]
        molecules = [chem.MolFromSmiles(smi) if smi else None for smi in smiles]
        invalid = [field for field, mol in zip(fields, molecules, strict=True) if mol is None]
        if invalid:
            excluded.append({**row, "reason": "missing_or_unparseable_smiles", "fields": ",".join(invalid)})
            continue
        product = molecules[-1]
        for atom in product.GetAtoms():
            atom.SetAtomMapNum(0)
        row.update(
            measured_yield_percent=float(measured),
            canonical_product_group=chem.MolToSmiles(product, canonical=True, isomericSmiles=False),
            reaction_smiles=".".join(smiles[:3]) + ">>" + smiles[3],
        )
        included.append(row)
    return pd.DataFrame(included), pd.DataFrame(excluded, columns=["raw_row_index", "id", "raw_yield", "reason", "fields"])


def prepare_split(data, output, protocol):
    import numpy as np
    import pandas as pd
    from rdkit import Chem
    from sklearn.model_selection import GroupShuffleSplit

    original = pd.read_csv(BytesIO(data), dtype=str, keep_default_na=False)
    valid, excluded = prepare_data(original, Chem, np, pd)
    excluded.to_csv(output / "excluded-rows.csv", index=False)
    if valid.empty or valid["canonical_product_group"].nunique() < 2:
        raise ValueError("Group holdout requires at least two eligible product groups")
    splitter_args = {key: val for key, val in protocol["split"].items() if key != "method"}
    splits = GroupShuffleSplit(**splitter_args).split(valid, groups=valid["canonical_product_group"])
    train_ids, test_ids = next(splits)
    train, test = valid.iloc[train_ids], valid.iloc[test_ids]
    train_groups, test_groups = set(train["canonical_product_group"]), set(test["canonical_product_group"])
    if train_groups & test_groups or set(train["id"]) & set(test["id"]):
        raise RuntimeError("Product groups or row IDs overlap")
    if len(train) + len(test) + len(excluded) != len(original):
        raise RuntimeError("Split and exclusion counts do not account for the raw rows")
    pd.concat([train[SPLIT_COLUMNS].assign(partition="train"), test[SPLIT_COLUMNS].assign(partition="test")]).sort_values(
        "raw_row_index"
    ).to_csv(output / "split-ids.csv", index=False)
    save(output / "split-summary.json", {
        "raw_rows": len(original), "excluded_rows": len(excluded), "train_rows": len(train), "test_rows": len(test),
        "train_product_groups": len(train_groups), "test_product_groups": len(test_groups),
        "product_group_overlap": 0, "exact_reaction_overlap": len(set(train["reaction_smiles"]) & set(test["reaction_smiles"])),
    })
    return train, test


def metrics(measured, predicted):
    from sklearn.metrics import mean_absolute_error, r2_score, root_mean_squared_error

    return {"mae_percentage_points": float(mean_absolute_error(measured, predicted)),
            "rmse_percentage_points": float(root_mean_squared_error(measured, predicted)),
            "r2": float(r2_score(measured, predicted))}


def worker(output, split_only):
    stage = "dependency import"
    try:
        import numpy as np
        from sklearn.model_selection import GroupShuffleSplit

        packages = ("rdkit", "scikit-learn", "numpy", "pandas", "scipy", "joblib", "threadpoolctl")
        implementation = {"group_split": GroupShuffleSplit}
        if not split_only:
            import joblib
            from drfp import DrfpEncoder
            from sklearn.ensemble import RandomForestRegressor
            from threadpoolctl import threadpool_limits

            packages += ("drfp",)
            implementation.update(drfp_encoder=DrfpEncoder, random_forest=RandomForestRegressor)

        stage = "pinned protocol and input verification"
        protocol = json.loads(pinned_bytes(output / "protocol.json", PROTOCOL_SHA256, "Protocol"))
        data = pinned_bytes(output / DATA_FILE, protocol["expected_input_sha256"], "Raw input")
        random.seed(protocol["seed"])
        np.random.seed(protocol["seed"])
        source_files = {name: Path(inspect.getsourcefile(symbol)) for name, symbol in implementation.items()}
        save(output / "environment.json", {
            "versions": {name: version(name) for name in packages},
            "installed_sources": {name: {"filename": path.name, **fingerprint(path)} for name, path in source_files.items()},
        })

        stage = "dataset validation and split"
        train, test = prepare_split(data, output, protocol)
        if split_only:
            return

        def fingerprints(reactions):
            features = np.asarray(DrfpEncoder.encode(reactions.tolist(), **protocol["encoding"]), dtype=np.uint8)
            if features.shape != (len(reactions), protocol["encoding"]["n_folded_length"]) or np.any(features > 1):
                raise RuntimeError("Unexpected DRFP fingerprint dimensions or values")
            return features

        stage = "encode and fit training data"
        print(f"Encoding {len(train)} training rows and fitting one random forest", flush=True)
        model = RandomForestRegressor(**protocol["random_forest"])
        train_y = train["measured_yield_percent"].to_numpy()
        train_x = fingerprints(train["reaction_smiles"])
        with threadpool_limits(limits=2):
            model.fit(train_x, train_y)
        model_path = output / "model.joblib"
        joblib.dump(model, model_path, compress=3)

        stage = "one held-out evaluation"
        print(f"Encoding and predicting {len(test)} product-group holdout rows", flush=True)
        test_x = fingerprints(test["reaction_smiles"])
        with threadpool_limits(limits=2):
            predicted = model.predict(test_x)
        measured = test["measured_yield_percent"].to_numpy()
        training_mean = float(train_y.mean())
        baseline = np.full(len(test), training_mean)
        if not np.isfinite(predicted).all():
            raise RuntimeError("Nonfinite random forest predictions")
        predictions = test[SPLIT_COLUMNS + ["measured_yield_percent"]].assign(
            predicted_yield_percent=predicted, training_mean_baseline_percent=baseline,
        )
        predictions.to_csv(output / "holdout-predictions.csv", index=False)
        save(output / "metrics.json", {
            "random_forest": metrics(measured, predicted), "training_mean_baseline": metrics(measured, baseline),
            "training_mean_percent": training_mean, "model": fingerprint(model_path),
            "evaluation_rows": len(measured), "parameters": model.get_params(),
            "predictions_outside_0_to_100": int(((predicted < 0) | (predicted > 100)).sum()),
        })
    except Exception:
        save(output / "error.json", {"stage": stage, "traceback": traceback.format_exc()})
        raise


def stop_worker(process, log):
    if os.name == "nt":
        if process.poll() is None:
            try:
                subprocess.run(["taskkill.exe", "/PID", str(process.pid), "/T", "/F"],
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
    return process.wait(timeout=10)


def capture_artifacts(output, manifest_path):
    artifacts, errors = {}, {}
    try:
        paths = sorted(output.iterdir())
    except OSError as error:
        return artifacts, {".": str(error)}
    for path in paths:
        if path == manifest_path or path.name.endswith(".tmp"):
            continue
        try:
            if path.is_file():
                artifacts[path.name] = fingerprint(path)
        except OSError as error:
            errors[path.name] = str(error)
    return artifacts, errors


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, required=True, help="Pinned raw AZ ELN CSV")
    parser.add_argument("--out", type=Path, required=True, help="Fresh output directory")
    parser.add_argument("--split-only", action="store_true", help="Verify and split data without encoding or training")
    args = parser.parse_args()
    output = args.out.resolve()
    try:
        output.mkdir(parents=True, exist_ok=False)
    except OSError as error:
        parser.error(str(error))
    print(f"Run directory: {output}", flush=True)
    manifest_path = output / "manifest.json"
    mode = "split-only" if args.split_only else "fit-and-evaluate"
    manifest = {"started_at_utc": utc_now(), "status": "preparing", "python_version": sys.version,
                "mode": mode}
    save(manifest_path, manifest)
    start = time.monotonic()
    try:
        manifest["runner"] = fingerprint(SCRIPT)
        protocol_bytes = pinned_bytes(PROTOCOL, PROTOCOL_SHA256, "Protocol")
        protocol = json.loads(protocol_bytes)
        (output / "protocol.json").write_bytes(protocol_bytes)
        declared = protocol["external_timeout_seconds"]
        input_copy = output / DATA_FILE
        input_copy.write_bytes(pinned_bytes(args.data, protocol["expected_input_sha256"], "Raw input"))
        manifest["protocol"] = fingerprint(output / "protocol.json")
        manifest["data"] = fingerprint(input_copy)
        temporary = output / "temporary"
        temporary.mkdir()
        environment = {**os.environ, "PYTHONHASHSEED": str(protocol["seed"]), "PYTHONDONTWRITEBYTECODE": "1",
                       "CUDA_VISIBLE_DEVICES": "-1", "OMP_NUM_THREADS": "2", "OPENBLAS_NUM_THREADS": "2",
                       "MKL_NUM_THREADS": "2", "TEMP": str(temporary), "TMP": str(temporary), "TMPDIR": str(temporary),
                       "JOBLIB_TEMP_FOLDER": str(temporary), "XDG_CACHE_HOME": str(temporary), "MPLCONFIGDIR": str(temporary)}
        manifest.update(status="running", external_timeout_seconds=declared)
        save(manifest_path, manifest)
        command = [sys.executable, "-B", "-u", str(SCRIPT), "--worker", str(output), mode]
        with (output / "stdout.log").open("wb") as stdout, (output / "stderr.log").open("wb") as stderr:
            child = subprocess.Popen(command, cwd=output, env=environment, stdout=stdout, stderr=stderr,
                                     start_new_session=os.name != "nt")
            try:
                manifest["return_code"] = child.wait(timeout=declared)
            except subprocess.TimeoutExpired:
                manifest.update(status="timeout", return_code=stop_worker(child, stderr))
            except KeyboardInterrupt:
                manifest.update(status="interrupted", return_code=stop_worker(child, stderr))
    except Exception:
        manifest.update(status="supervisor_error", traceback=traceback.format_exc())

    artifacts, errors = capture_artifacts(output, manifest_path)
    manifest["artifacts"] = artifacts
    if errors:
        manifest["artifact_errors"] = errors
    if manifest["status"] == "running":
        if manifest["return_code"] != 0:
            manifest["status"] = "worker_error"
        else:
            required = SPLIT_ARTIFACTS if args.split_only else SPLIT_ARTIFACTS | FIT_ARTIFACTS
            missing = sorted(required - artifacts.keys() - errors.keys())
            if missing:
                manifest["missing_artifacts"] = missing
            manifest["status"] = "artifact_error" if missing or errors else "completed"
    manifest.update(finished_at_utc=utc_now(), elapsed_seconds=round(time.monotonic() - start, 3))
    save(manifest_path, manifest)
    return 0 if manifest["status"] == "completed" else 1


if __name__ == "__main__":
    if len(sys.argv) == 4 and sys.argv[1] == "--worker" and sys.argv[3] in ("split-only", "fit-and-evaluate"):
        worker(Path(sys.argv[2]), split_only=sys.argv[3] == "split-only")
    else:
        sys.exit(main())
