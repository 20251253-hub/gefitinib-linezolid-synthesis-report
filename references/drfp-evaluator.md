# Replay the DRFP and random forest holdout

This evaluator reuses the project's [frozen AZ ELN protocol](../examples/enriched/research/controls/drfp-protocol.json). It is a portable adaptation of the project pilot evaluator whose SHA-256 was `c6b29bd8ca0a2829684f242375f485a29a16670366aa38211189c8541d0b4e08`. The public port takes an explicit output directory and adds split-only verification. The pilot's saved metrics remain historical. The control evaluates a product-group holdout from AZ ELN and does not establish yield accuracy on the drug routes. [Saved control](../examples/enriched/research/controls/drfp-control.md)

## Environment and input

Use a Python 3.12 CPU environment. The pilot used Python 3.12.10 and the following package versions. These are observed versions, with platform-specific dependency resolution left to the environment.

~~~powershell
py -3.12 -m venv .venv-drfp
$DrfpPython = Resolve-Path '.venv-drfp/Scripts/python.exe'
& $DrfpPython -m pip install drfp==0.3.7 scikit-learn==1.7.2 rdkit==2026.9.1 numpy==2.5.4 pandas==2.3.3 scipy==1.18.1 joblib==1.6.0 threadpoolctl==3.7.0
& $DrfpPython -m pip check
~~~

Download the original `az_no_rdkit.csv` from the pinned upstream DRFP commit. Download into a fresh local directory and keep the file's raw bytes. The evaluator verifies SHA-256 `885a4b9e880ca5f88880d2ba43d4b81d468af8040ff2f20136dbc4539414b551` before launching the worker. The upstream CSV, upstream pickle files, and trained forest are excluded from the project package. The dataset's redistribution terms were not independently established. [DRFP repository](https://github.com/reymond-group/drfp) · [Pinned raw CSV](https://raw.githubusercontent.com/reymond-group/drfp/f3b713446a3c869d56d1f40ae4884e5ade796c83/data/az/az_no_rdkit.csv) · [Asset fingerprints](verified-assets.json)

## Execute from the project root

~~~powershell
& $DrfpPython -B scripts/evaluate_drfp.py --data runs/az_no_rdkit.csv --out runs/drfp-split --split-only
& $DrfpPython -B scripts/evaluate_drfp.py --data runs/az_no_rdkit.csv --out runs/drfp-evaluation
~~~

Both commands use a fresh output directory with pinned CSV and protocol snapshots, version and source fingerprints, exclusion and split files, and a final artifact manifest. The evaluator fetches and installs nothing. Split-only mode stops before encoding, fitting, or prediction. On the existing pilot environment, the public CLI reproduced the saved split assignments, exclusions, split summary, and protocol byte for byte. The split contains 750 raw rows, six exclusions, 524 training rows, and 220 holdout rows with zero product-group overlap. Keep run outputs local. Worker logs and error traces can contain machine paths.

The full command uses the original component order for DRFP encoding, fits one 300-tree forest on training rows, and scores the holdout once against the training-mean baseline. It also writes the local trained forest, per-row predictions, and MAE, RMSE, and R². MAE and RMSE use percentage points. The CLI records predictions outside 0–100 without clipping them.

## Verified replay scope

The full public CLI completed in 108.063 seconds on the existing Windows CPU environment. All 11 declared artifacts matched their manifest fingerprints. The input, protocol, split assignments, exclusions, and split summary matched the pilot bytes. All 220 holdout rows aligned in order. Measured yields and baseline predictions matched exactly. Forest predictions differed on 29 rows by at most 1.6 × 10⁻¹⁴ percentage points. Forest MAE, RMSE, and R² reproduced to 24.7259 percentage points, 29.9815 percentage points, and 0.019102. The largest metric difference was 3 × 10⁻¹⁵ percentage points in forest MAE. This verifies replay in the existing environment. Fresh installation and other hosts remain unverified.
