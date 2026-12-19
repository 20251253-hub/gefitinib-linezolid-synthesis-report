"""Bounded CPU Parrot inference using explicit local code/checkpoints and input JSON."""
import argparse
import datetime
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import time


PARROT_RUN_SCHEMA = 2
INPUT_REJECTED = 3
SUCCESS_ARTIFACTS = ("input.json", "protocol.json", "input-audit.json", "manifest.json", "conditions.csv")


def fingerprint(path):
    digest = hashlib.sha256()
    size = 0
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
            size += len(block)
    return {"bytes": size, "sha256": digest.hexdigest()}


def sha(path):
    return fingerprint(Path(path))["sha256"]


def write_json(path, value):
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(value, indent=2) + "\n", encoding="utf-8")
    temporary.replace(path)


def audit_inputs(inputs, canonicalize, tokenizer, limit):
    audit = []
    inference = {}
    for row in inputs:
        canonical = canonicalize(row["reaction_smiles"])
        tokens = tokenizer.tokenize(canonical) if canonical else []
        ids = tokenizer.convert_tokens_to_ids(tokens)
        length = len(tokens) + tokenizer.num_special_tokens_to_add(pair=False) if canonical else None
        unknown = sorted({token for token, token_id in zip(tokens, ids)
                          if token_id == tokenizer.unk_token_id})
        reason = None
        if not canonical:
            reason = "invalid_reaction"
        elif "".join(tokens) != canonical or len(ids) != len(tokens):
            reason = "incomplete_tokenization"
        elif unknown:
            reason = "unknown_token"
        elif length > limit:
            reason = "token_limit"
        index = inference.setdefault(canonical, len(inference) + 1) if reason is None else None
        audit.append(dict(row, canonical_input=canonical or None, token_length=length,
                          max_seq_length=limit, inference_index=index, unknown_tokens=unknown,
                          status="ready" if reason is None else "rejected", reason=reason))
    return audit, list(inference)


def worker(args):
    vendor = args.vendor.resolve()
    out = args.out.resolve()
    os.chdir(out)
    sys.path.insert(0, str(vendor))
    import pandas as pd
    import torch
    import yaml
    from models.parrot_model import ParrotConditionPredictionModel
    from models.utils import caonicalize_rxn_smiles, get_output_results, inference_load
    from importlib.metadata import version
    torch.set_num_threads(2)
    config_file = vendor / 'configs/config_inference_use_uspto.yaml'
    config = yaml.safe_load(config_file.read_text())
    opts = config['model_args']
    checkpoint = vendor / opts['best_model_dir']
    opts.update(use_temperature=False, use_multiprocessing=False,
                use_multiprocessing_for_evaluation=False, dataloader_num_workers=0,
                process_count=1, thread_count=2, n_gpu=0, fp16=False,
                wandb_project=None, reprocess_input_data=True,
                cache_dir=str(out / 'cache'), output_dir=str(out / 'output'),
                best_model_dir=str(checkpoint), pretrained_path=str(checkpoint))
    dataset = config['dataset_args']
    dataset['dataset_root'] = str(vendor / dataset['dataset_root'])
    mapping = inference_load(**dataset)
    opts['decoder_args'].update(tgt_vocab_size=len(mapping[0]), condition_label_mapping=mapping)
    model = ParrotConditionPredictionModel('bert', str(checkpoint), args=opts, use_cuda=False)
    inputs = json.loads((out / 'input.json').read_bytes())
    audit, canonical = audit_inputs(inputs, caonicalize_rxn_smiles, model.tokenizer, model.args.max_seq_length)
    write_json(out / 'input-audit.json', audit)
    manifest = {'checkpoint_sha256': sha(checkpoint / 'pytorch_model.bin'),
                'config_sha256': sha(config_file), 'runner_sha256': sha(__file__),
                'versions': {p: version(p) for p in ['torch', 'transformers', 'simpletransformers']},
                'temperature_supported': False, 'beam': config['inference_args']['beam'],
                'model_source': 'https://github.com/wangxr0526/Parrot', 'cpu_threads': 2,
                'checkpoint_files': {p.name: sha(p) for p in checkpoint.iterdir() if p.is_file()},
                'label_mapping_sha256': sha(Path(dataset['dataset_root']) /
                    (dataset['database_fname'].split('.')[0] + '_alldata_idx.pkl'))}
    write_json(out / 'manifest.json', manifest)
    rejected = [row for row in audit if row["status"] == "rejected"]
    if rejected:
        for row in rejected:
            print(f"Rejected {row['target']!r}/{row['step_id']!r}: {row['reason']}; "
                  f"unknown tokens={row['unknown_tokens']!r}", file=sys.stderr)
        return INPUT_REJECTED
    frame = pd.DataFrame({'text': canonical, 'labels': [[0] * 7 for _ in canonical]})
    conditions, temperatures = model.condition_beam_search(
        frame, output_dir=str(out / 'inference'), beam=config['inference_args']['beam'],
        test_batch_size=1, calculate_topk_accuracy=False)
    result = get_output_results(canonical, conditions, temperatures)
    result.to_csv(out / 'conditions.csv', index=False)
    print(f'Predicted {len(canonical)} unique inputs for {len(inputs)} occurrences, {len(result)} output rows')
    return 0


def finish(out, status, code, start, error=None):
    artifacts = {path.name: fingerprint(path) for path in sorted(out.iterdir())
                 if path.is_file() and path.name != "process.json" and not path.name.endswith(".tmp")}
    if status == "success" and not set(SUCCESS_ARTIFACTS) <= artifacts.keys():
        status, error = "failed", "Worker exited zero without all required output files"
    result = {"schema_version": PARROT_RUN_SCHEMA, "status": status, "returncode": code,
              "elapsed_seconds": time.monotonic() - start, "artifacts": artifacts}
    if error is not None:
        result["error"] = error
    write_json(out / "process.json", result)
    print(json.dumps(result))
    return 0 if status == "success" else (code or 1)


def parent(args):
    out = args.out.resolve()
    out.mkdir(parents=True)
    start = time.monotonic()
    try:
        raw = args.input.read_bytes()
        (out / 'input.json').write_bytes(raw)
        inputs = json.loads(raw)
        validate_inputs(inputs)
    except (ValueError, OSError, TypeError) as error:
        return finish(out, 'invalid_input', None, start, str(error))
    write_json(out / 'protocol.json', {'max_wall_seconds': 240, 'batch_size': 1,
        'additional_cost': 0, 'network': 'HF offline mode',
        'created_at_utc': datetime.datetime.now(datetime.timezone.utc).isoformat(),
        'input_sha256': sha(out / 'input.json')})
    env = os.environ.copy()
    env.update(WANDB_MODE='disabled', TOKENIZERS_PARALLELISM='false', TRANSFORMERS_OFFLINE='1',
               HF_HUB_OFFLINE='1', HF_HOME=str(out / 'hf-cache'), PYTHONDONTWRITEBYTECODE='1',
               PYTHONIOENCODING='utf-8')
    cmd = [str(args.python.resolve()), '-B', str(Path(__file__).resolve()), '--worker', '--vendor', str(args.vendor.resolve()), '--out', str(out)]
    code, detail = None, None
    with (out / 'stdout.log').open('w') as stdout, (out / 'stderr.log').open('w') as stderr:
        try:
            proc = subprocess.Popen(cmd, cwd=str(out), env=env, stdout=stdout, stderr=stderr)
        except OSError as error:
            status, detail = 'environment_failed', str(error)
        else:
            try:
                code = proc.wait(timeout=240)
                status = {0: 'success', INPUT_REJECTED: 'input_rejected'}.get(code, 'failed')
            except (subprocess.TimeoutExpired, KeyboardInterrupt) as error:
                status = 'interrupted' if isinstance(error, KeyboardInterrupt) else 'timeout'
                try:
                    if os.name == 'nt':
                        subprocess.run(['taskkill', '/PID', str(proc.pid), '/T', '/F'],
                                       capture_output=True, timeout=15)
                    else:
                        proc.kill()
                    code = proc.wait(timeout=15)
                except (OSError, subprocess.TimeoutExpired) as error:
                    detail = f"Worker cleanup failed: {error}"
    return finish(out, status, code, start, detail)


def validate_inputs(inputs):
    if not isinstance(inputs, list) or not 1 <= len(inputs) <= 100:
        raise ValueError('Input must contain 1..100 reaction records')
    seen = set()
    for row in inputs:
        if not isinstance(row, dict) or any(not isinstance(row.get(k), str) or not row[k].strip()
                for k in ['target', 'step_id', 'reaction_smiles']):
            raise ValueError('Each input needs target, step_id, reaction_smiles strings')
        key = (row['target'], row['step_id'])
        if key in seen:
            raise ValueError('Duplicate target/step ID')
        seen.add(key)
        parts = row['reaction_smiles'].split('>')
        if len(parts) != 3 or not parts[0] or not parts[2] or parts[1]:
            raise ValueError('Expected forward reactants>>product without supplied agent slots')


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--worker', action='store_true')
    parser.add_argument('--vendor', type=Path, required=True)
    parser.add_argument('--python', type=Path)
    parser.add_argument('--out', type=Path, required=True)
    parser.add_argument('--input', type=Path)
    args = parser.parse_args()
    if not args.worker and (args.python is None or args.input is None):
        parser.error('--python and --input required')
    if args.worker:
        sys.exit(worker(args))
    else:
        sys.exit(parent(args))
