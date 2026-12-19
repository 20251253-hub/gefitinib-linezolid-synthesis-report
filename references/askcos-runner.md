# Local ASKCOS condition runner

Run from the project root. Pass the Python executable from the existing TensorFlow and RDKit environment, the root of the local ASKCOS context recommender checkout, and the extracted `v2` model directory. The local pilot used `.venv-condition`, `vendor/askcos-context`, and `../work/models/askcos/v2`. The model directory contains `stage0` through `stage3`.

```powershell
python -B scripts/predict_askcos.py --python path/to/python.exe --source path/to/askcos-context --models ../work/models/askcos/v2 --input path/to/condition-input.json --out path/to/new-askcos-run
```

The CLI uses the supplied local checkout and model files. It calls `ReactionContextRecommenderFP.recommend` directly, with `fp-small-20191118`, up to three candidates and no reagent constraint. The worker uses CPU with two threads. The 240-second worker deadline covers startup, molecular validation, asset fingerprinting, model loading and inference. Process termination can take additional time.

## Input and output

Supply a UTF-8 JSON array of records. Each record needs nonblank `target`, `step_id`, and `reaction_smiles` strings. The target and step ID pair must be unique within the file. The same step ID can appear under a different target.

```json
[{"target":"example","step_id":"route-0.root.r0","reaction_smiles":"C.O>>CO"}]
```

Use `reactants>>products` with no supplied agent field. The model accepts up to five reactant components and 50 total reactant atoms as counted by RDKit. The worker validates molecular SMILES and these bounds before loading the models. Validation covers input structure and model bounds. Reaction feasibility remains unverified.

| File | Contents |
| --- | --- |
| `input.json`, `protocol.json` | Byte-for-byte submitted input, SHA-256, runner fingerprint and runtime limits |
| `input-audit.json` | Validated row identities, unchanged reaction strings and reactant counts |
| `manifest.json`, `asset-manifest.json` | Checkpoint ID, runtime versions, fingerprint settings, source file hashes and the selected model file hashes |
| `results.json` | Original row identities and candidate sets or a per-reaction diagnostic. Completed rows are written after each prediction. |
| `process.json`, `worker-result.json` | Final supervisor outcome with its artifact inventory, and worker details when available |
| `stdout.log`, `stderr.log` | Worker process output when launch is attempted |

Use a new output directory. Exit 0 means each reaction returned candidates. Exit 1 records an input, asset, execution, timeout or prediction failure, including batches with partial results. Exit 2 covers CLI syntax and output directory errors. A timeout can leave a subset of result rows. Check `process.json` before treating a batch as complete.

At finalization, `process.json` records an `artifacts` map of output filenames to `sha256` and `bytes` for the exact files in the table, excluding `process.json` itself. Verify these fingerprints before consuming the files. Failed and timed-out jobs can have fewer entries. If worker termination could not be confirmed, the inventory is empty. Older run records without `artifacts` lack this output integrity check. The source and model fingerprints remain in their respective manifests.

## Interpreting candidates

Temperatures are predictions in Kelvin (K). The units for ASKCOS reactant and reagent amounts are unverified. Preserve the raw values without labeling them as equivalents, mass, volume, or concentration. Reagent scores rank the model's candidate sets. Yield and reaction time are unavailable.

Keep each candidate's temperature, reactants and reagents together. Present ASKCOS and Parrot candidates as separate sets. A Parrot solvent or reagent suggestion cannot be combined with an ASKCOS temperature or amount and presented as a model prediction.

## Tests

```powershell
python -B -m unittest discover -s tests -p test_predict_askcos.py
```
