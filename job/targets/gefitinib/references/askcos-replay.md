# ASKCOS v2 FP-small replay on Windows

A fresh Windows x86-64 virtual environment reproduced the three ranked candidates for gefitinib step `route-0.root.r0.m1.r0` exactly. The install and the inference ran on the same computer as the baseline and reused its Python 3.11.18 base installation, pinned ASKCOS source checkout, and extracted model assets. This validates one reaction in a fresh environment on that computer. Clean-machine portability remains untested. [Replay record and exact candidate comparison](askcos-replay.json)

The 45 runtime pins describe the dependency versions observed in the working Windows x86-64 environment. The recorded replay installed 44 wheels from public PyPI and used the base Python's bundled pip 24.0 and setuptools 79.0.1. The pins contain version constraints without wheel hashes and apply to the recorded platform and Python version. [Observed pins](askcos-replay-pins.txt) · [TensorFlow Intel 2.15.1 release files](https://pypi.org/project/tensorflow-intel/2.15.1/#files)

## Prepare the source and checkpoint

Use the ASKCOS context recommender checkout at `6c5155f5e09e94b2da0d9f29ba2cd0bb91fb72f4`. If you need the assets, follow the `v2` block of the download script at that revision and extract `v2.tar.gz`. Point the runner to the extracted `v2` directory containing `stage0` through `stage3`. The asset inventory lists the published download instructions, archive provenance, and selected file fingerprints. [Official ASKCOS repository](https://gitlab.com/mlpds_mit/askcosv2/context_recommender) · [Pinned model download script](https://gitlab.com/mlpds_mit/askcosv2/context_recommender/-/blob/6c5155f5e09e94b2da0d9f29ba2cd0bb91fb72f4/scripts/download_trained_models.sh#L12-19) · [Verified asset inventory](verified-assets.json)

## Create the environment and check the imports

Run in a fresh PowerShell session from the project root. Replace the three `path/to/...` placeholders with local paths and choose a new scratch directory with enough room for the wheels and environment. The recorded install included venv setup and finished in 782.047 seconds within a 1,800-second wall-clock limit. The pip `--timeout 20` option controls network timeouts. [Python venv documentation](https://docs.python.org/3.11/library/venv.html) · [pip install documentation](https://pip.pypa.io/en/stable/cli/pip_install/)

```powershell
$BasePython = (Resolve-Path 'path/to/base/python.exe').Path
$Source = (Resolve-Path 'path/to/context_recommender').Path
$Models = (Resolve-Path 'path/to/extracted/v2').Path
$Work = [System.IO.Path]::GetFullPath((Join-Path (Get-Location).Path '../askcos-replay-local'))
$Pins = (Resolve-Path 'references/askcos-replay-pins.txt').Path
$Evidence = (Resolve-Path 'references/askcos-replay.json').Path

$Revision = git -C $Source rev-parse HEAD
if ($LASTEXITCODE -ne 0 -or $Revision -ne '6c5155f5e09e94b2da0d9f29ba2cd0bb91fb72f4') {
    throw 'The ASKCOS checkout must be at the recorded revision'
}
if (Test-Path -LiteralPath $Work) { throw 'Choose a new scratch directory' }
New-Item -ItemType Directory -Path $Work -ErrorAction Stop | Out-Null
Get-ChildItem Env:PIP_* | ForEach-Object { Remove-Item -LiteralPath ('Env:' + $_.Name) }
$EnvFolders = @{
    TEMP = 'temp'; TMP = 'temp'; TMPDIR = 'temp'; PIP_CACHE_DIR = 'pip-cache'
    XDG_CACHE_HOME = 'cache'; APPDATA = 'appdata'; LOCALAPPDATA = 'localappdata'
    KERAS_HOME = 'keras'; MPLCONFIGDIR = 'matplotlib'
}
foreach ($Entry in $EnvFolders.GetEnumerator()) {
    $Folder = Join-Path $Work $Entry.Value
    New-Item -ItemType Directory -Path $Folder -Force | Out-Null
    Set-Item -LiteralPath ('Env:' + $Entry.Key) -Value $Folder
}
$env:PIP_CONFIG_FILE = 'NUL'
$env:CUDA_VISIBLE_DEVICES = '-1'
$env:app_V2_DIR = $Models

$Venv = Join-Path $Work 'venv'
& $BasePython -IB -m venv $Venv
if ($LASTEXITCODE -ne 0) { throw 'venv creation failed' }
$Python = Join-Path $Venv 'Scripts/python.exe'
& $Python -B -m pip install --no-input --disable-pip-version-check --no-compile `
    '--only-binary=:all:' --timeout 20 --retries 2 --index-url 'https://pypi.org/simple' `
    --requirement $Pins --report (Join-Path $Work 'pip-install-report.json')
if ($LASTEXITCODE -ne 0) { throw 'Wheel installation failed' }
& $Python -IB -m pip check
if ($LASTEXITCODE -ne 0) { throw 'pip check failed' }

@'
import sys
from importlib.metadata import version

import keras
import numpy
import tensorflow as tf
from rdkit import Chem

sys.path.insert(0, sys.argv[1])
from app.v2.services.recommender import ReactionContextRecommenderFP

assert Chem.MolFromSmiles('CC').GetNumAtoms() == 2
assert not tf.config.list_physical_devices('GPU')
model = ReactionContextRecommenderFP(model_name='fp-small-20191118')
model.check_model_paths()
print(sys.version)
for package in ('tensorflow', 'tensorflow-intel', 'keras', 'numpy', 'rdkit'):
    print(package, version(package))
'@ | & $Python -IB - $Source
if ($LASTEXITCODE -ne 0) { throw 'Model import or checkpoint path check failed' }
```

## Replay the exact input and compare

The reference JSON includes the exact reaction row from the saved gefitinib context. The following commands recreate the one-row input as UTF-8 with Windows line endings and invoke the project runner in a new output directory. The runner loads the four SavedModels, uses two CPU threads and a 240-second worker limit, and requests three candidates without a reagent constraint. [Runner interface and output files](askcos-runner.md)

```powershell
$InputJson = Join-Path $Work 'condition-input.json'
$Run = Join-Path $Work 'run'

@'
import hashlib
import json
import sys
from pathlib import Path

reference = json.loads(Path(sys.argv[1]).read_bytes())
text = json.dumps([reference['input']], indent=2, allow_nan=False) + '\n'
payload = text.replace('\n', '\r\n').encode('utf-8')
assert hashlib.sha256(payload).hexdigest() == reference['input_file']['sha256']
Path(sys.argv[2]).write_bytes(payload)
'@ | & $Python -IB - $Evidence $InputJson
if ($LASTEXITCODE -ne 0) { throw 'Exact input preparation failed' }

& $Python -IB scripts/predict_askcos.py --python $Python --source $Source --models $Models `
    --input $InputJson --out $Run
if ($LASTEXITCODE -ne 0) { throw 'ASKCOS inference failed. See the run logs.' }

@'
import hashlib
import json
import sys
from decimal import Decimal
from pathlib import Path

reference = json.loads(Path(sys.argv[1]).read_bytes(), parse_float=Decimal)
run = Path(sys.argv[2])
process = json.loads((run / 'process.json').read_bytes())
assert process['status'] == 'completed' and process['successful_count'] == 1
for name, expected in process['artifacts'].items():
    data = (run / name).read_bytes()
    assert len(data) == expected['bytes']
    assert hashlib.sha256(data).hexdigest() == expected['sha256']
(results,) = json.loads((run / 'results.json').read_bytes(), parse_float=Decimal)
assert results['status'] == 'success'
assert all(results[key] == value for key, value in reference['input'].items())
assert results['candidates'] == [row['prior'] for row in reference['comparison']['candidates']]
print('All three complete candidates match the baseline in rank order.')
'@ | & $Python -IB - $Evidence $Run
if ($LASTEXITCODE -ne 0) { throw 'Replay verification failed' }
```

The recorded replay returned `323.7584736227989 K`, `320.0688714265823 K`, and `321.77440477609633 K` in rank order. The scores and raw reagent and reactant amounts also matched. The amount units remain unverified. [Exact before-and-after values](askcos-replay.json)
