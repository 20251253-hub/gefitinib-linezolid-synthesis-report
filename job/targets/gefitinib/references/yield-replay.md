# Yield-BERT USPTO replay on Windows

On 2026-12-01 KST, the generic offline runner replayed one saved gefitinib step in a fresh Windows x64 CPU virtual environment on the same PC. The replay reused CPython 3.8.20, the pinned upstream Yield-BERT source, and the four verified USPTO checkpoint files. The observed scope was one reaction on one PC.

| Item | Observed result |
| --- | --- |
| Step | `route-0.root.r0.m1.r0`, row index 0 of the saved route input |
| Input | Exact reaction SMILES and component order preserved |
| Original and replayed raw model output | `60.08791760072162%` in both runs, unclipped |
| Normalized model output | `0.12241698801517487` in both runs |
| Status and applicability | `exploratory`, `unknown` |
| Validated yield | `null` |
| Environment verification | 81 pinned packages plus pip, 13,272 installed file hashes checked, zero shared file paths |
| Checks and timing | `pip check`, offline import smoke, and seven runner tests passed. Installation and verification took 943.691 seconds under a 1,800-second limit. |

The agreement records numerical repeatability for this input. Experimental accuracy and clean-machine behavior remain unmeasured. The JSON includes the exact input fixture, checkpoint hashes, comparison, and artifact provenance. The pins file records the observed Windows dependency versions. [Replay evidence](yield-replay.json) · [Observed pins](yield-replay-pins.txt) · [Runner behavior](yield-runner.md)

## Install from the recorded artifacts

Use 64-bit CPython 3.8.20 on Windows and run the commands from the project directory. Put `yield-replay-work` on a volume with room for the wheel cache, temporary files, and virtual environment. The recipe fetches the exact published files from PyPI and PyTorch, and the packaging source files from the pinned upstream GitHub revision. It uses the same pip 23.0.1 wheel bytes as the original bootstrap and verifies each download before use. [pip release files](https://pypi.org/project/pip/23.0.1/#files) · [PyTorch CPU wheel index](https://download.pytorch.org/whl/cpu/torch/)

Python.org published 3.8.20 as a source-only release. The original replay reused a uv-managed Windows build. In the commands below, use the path to your 64-bit 3.8.20 interpreter if `python` points elsewhere. [CPython 3.8.20 release](https://www.python.org/downloads/release/python-3820/) · [uv Python installation guide](https://docs.astral.sh/uv/guides/install-python/)

Save this helper as `replay_install.py` in a scratch location. The first phase only fetches files. Review the six source archives and the eleven pinned upstream files before running the install phase. Check archive paths and member types, packaging metadata and build hooks, and any imports or subprocess calls reached at build time. The install phase accepts the recorded SHA-256 values and builds offline.

```python
import hashlib
import json
import os
from pathlib import Path
import shutil
import struct
import subprocess
import sys
from urllib.request import urlopen
from zipfile import ZipFile


def sha256(path):
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def asset(url, path, expected, download):
    if download and not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        with urlopen(url, timeout=60) as response, path.open("xb") as output:
            shutil.copyfileobj(response, output)
    if sha256(path) != expected:
        raise ValueError(f"SHA-256 mismatch: {path.name}")
    return path


def main():
    phase, folder = sys.argv[1:]
    if phase not in {"fetch", "install"}:
        raise ValueError("Use fetch or install")
    if not (sys.platform == "win32" and struct.calcsize("P") == 8
            and sys.version_info[:3] == (3, 8, 20) and sys.implementation.name == "cpython"):
        raise ValueError("This wheel set requires Windows x64 CPython 3.8.20")
    work = Path(folder).resolve()
    evidence = json.loads(Path("references/yield-replay.json").read_bytes())
    spec = evidence["install"]
    pins = dict(line.split("==") for line in Path("references/yield-replay-pins.txt")
                .read_text(encoding="utf-8").splitlines() if line and not line.startswith("#"))
    cache, sources = work / "wheelhouse", work / "sources"
    download = phase == "fetch"

    def get(row, directory):
        return asset(row["url"], directory / row["filename"], row["sha256"], download)

    wheels = {name: get(row, cache) for name, row in spec["published_wheels"].items()}
    bootstrap = get(spec["bootstrap_wheel"], cache)
    build_tools = [get(row, cache) for row in spec["build_only_wheels"].values()]
    build_spec = spec["pure_python_builds"]
    sdists = [get(row["source_archive"], sources) for row in build_spec.values()
              if "source_archive" in row]
    upstream = spec["rxn_yields_source"]
    package = sources / "rxn_yields"
    for name, info in upstream["files"].items():
        asset(upstream["raw_file_base_url"] + name, package / name, info["sha256"], download)
    if download:
        return

    temp, venv, built = work / "temp", work / "venv", work / "built-wheels"
    if venv.exists():
        raise FileExistsError(venv)
    for directory in (temp, built):
        directory.mkdir(parents=True, exist_ok=True)
    env = {key: value for key, value in os.environ.items()
           if not key.upper().startswith(("PIP_", "PYTHON", "WANDB_"))}
    env.update(TEMP=str(temp), TMP=str(temp), TMPDIR=str(temp),
               PIP_CONFIG_FILE=os.devnull, PIP_NO_INDEX="1", PIP_NO_INPUT="1",
               PIP_DISABLE_PIP_VERSION_CHECK="1", PIP_CACHE_DIR=str(work / "pip-cache"),
               PYTHONUTF8="1", PYTHONDONTWRITEBYTECODE="1", PYTHONNOUSERSITE="1",
               WANDB_MODE="disabled", WANDB_DISABLED="true", HF_HOME=str(work / "cache"),
               TRANSFORMERS_OFFLINE="1", HF_HUB_OFFLINE="1", CUDA_VISIBLE_DEVICES="-1")

    def call(*args, **overrides):
        subprocess.run(list(map(str, args)), env={**env, **overrides}, check=True)

    call(sys.executable, "-IB", "-m", "venv", "--without-pip", venv)
    python = venv / "Scripts/python.exe"
    offline = ("--no-index", "--no-deps", "--no-compile", "--only-binary=:all:")
    seed = ("setuptools", "wheel", "packaging", "typing-extensions")
    boot = ("import runpy,sys; sys.path.insert(0,sys.argv.pop(1)); "
            "runpy.run_module('pip',run_name='__main__')")
    call(python, "-IB", "-c", boot, bootstrap, "install", *offline, bootstrap,
         *(wheels[name] for name in seed))
    pip = (python, "-B", "-m", "pip")
    tools = work / "build-tools"
    call(*pip, "install", *offline, "--target", tools, *build_tools)
    call(*pip, "wheel", "--no-index", "--no-deps", "--no-build-isolation", "--use-pep517",
         "--wheel-dir", built, *sdists, package, PYTHONPATH=str(tools))

    for name, row in build_spec.items():
        wheel = built / row["observed_wheel_filename"]
        with ZipFile(wheel) as archive:
            metadata, = (m for m in archive.namelist() if m.endswith(".dist-info/WHEEL"))
            if (not wheel.name.endswith("-none-any.whl")
                    or b"Root-Is-Purelib: true" not in archive.read(metadata).splitlines()
                    or any(Path(m).suffix.lower() in {".dll", ".pyd", ".so", ".dylib", ".exe"}
                           for m in archive.namelist())):
                raise ValueError(f"Expected a pure-Python wheel: {wheel.name}")
        wheels[name] = wheel
    if set(wheels) != set(pins) or len(pins) != 81:
        raise ValueError("Wheel and pin sets differ")
    lock = work / "install-hashes.txt"
    lock.write_text("".join(f"{name}=={version} --hash=sha256:{sha256(wheels[name])}\n"
                            for name, version in sorted(pins.items())), encoding="utf-8")
    call(*pip, "install", *offline, "--find-links", cache, "--find-links", built,
         "--require-hashes", "-r", lock)
    call(*pip, "check")
    probe = ("import torch,transformers,simpletransformers,rxnfp,numpy,rdkit,wandb; "
             "from rxn_yields.core import SmilesClassificationModel; "
             "assert torch.__version__ == '1.5.1+cpu' and torch.version.cuda is None")
    call(python, "-B", "-c", probe)
    fixture = json.dumps(evidence["input"]["fixture"], indent=2, sort_keys=True) + "\n"
    fixture_bytes = fixture.replace("\n", "\r\n").encode("utf-8")
    if hashlib.sha256(fixture_bytes).hexdigest() != evidence["input"]["replay_input_sha256"]:
        raise ValueError("Replay fixture SHA-256 mismatch")
    (work / "input.json").write_bytes(fixture_bytes)


if __name__ == "__main__":
    main()
```

```powershell
# Run each phase separately and proceed after it exits successfully.
python -IB path/to/replay_install.py fetch yield-replay-work
# Review the verified sources before proceeding.
python -IB path/to/replay_install.py install yield-replay-work
```

The seven source builds use local build tools. `seqeval` needs the recorded `setuptools-scm` and `tomli` wheels. `subprocess32` builds a standard-library redirect on Python 3. Its native configure and extension branch applies to Python 2 on POSIX. The recipe uses UTF-8 mode because the upstream Yield-BERT setup reads a UTF-8 README through the default encoding. If an artifact is missing, a digest differs, a source requires a compiler, or a wheel targets a different ABI, stop at that step. Local wheel bytes can vary with build metadata, so the install lock uses hashes computed from the newly built wheels. The JSON preserves the observed build hashes for comparison.

## Replay the saved input

Prepare the four checkpoint files described in the runner reference. Point the command at that checkpoint directory and use an unused output directory. The runner checks the checkpoint hashes and scores the fixture offline. Compare the single row in `run/raw-predictions.json` with `comparison.replay` in the evidence JSON, including the reaction string, diagnostics, and null validated yield. [Checkpoint and output contract](yield-runner.md)

```powershell
$python = "yield-replay-work/venv/Scripts/python.exe"
$checkpoint = "path/to/checkpoint-30204-epoch-2"
& $python -B scripts/predict_yield.py --python $python --checkpoint $checkpoint `
  --input yield-replay-work/input.json --out yield-replay-work/run
```
