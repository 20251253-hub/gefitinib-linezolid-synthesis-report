# Offline USPTO yield diagnostics

`scripts/predict_yield.py` scores explicit reaction SMILES with the verified USPTO milligram random-split Yield-BERT checkpoint. It keeps every numeric model output in raw exploratory diagnostics. Applicability is `unknown` and `validated_yield_percent` is `null` on every row. Use `null` for the validated estimate in the evidence bundle and retain a reference to the raw artifact. [Evidence schema](evidence-schema.md)

```text
python -B scripts/predict_yield.py --python path/to/rxn-yields/python --checkpoint path/to/checkpoint-30204-epoch-2 --input reactions.json --out path/to/new-run
```

Use the existing Yield-BERT interpreter for `--python`. It was verified with Python 3.8.20, PyTorch 1.5.1+cpu, `rxn_yields` 0.0.1, `rxnfp` 0.0.7, SimpleTransformers 0.34.4, and Transformers 2.11.0. The supervisor uses Python's standard library. Both interpreters should support Python 3.8 or newer.

```json
[
  {"target": "example", "step_id": "root.r0", "reaction_smiles": "CO.C>>COC"}
]
```

The input is a nonempty JSON array with unique `target`/`step_id` pairs. Supply the route reactants and hypothesized products in `reactants>>products` form, with an empty middle field. Each reaction is scored exactly as listed in `reaction_smiles`, preserving component order and stereochemistry. Extra metadata such as `canonical_input` is ignored. The caller must ensure that the left side contains only the intended route reactants. The CLI adds no solvent, catalyst, Parrot or ASKCOS output. This scenario leaves experimental scale and conditions unknown.

## Checkpoint binding and worker behavior

- Supply the official `uspto_milligram_random_test_epochs_2_pretrained/checkpoint-30204-epoch-2` at revision `d9e6b87ce1b881978490d68bfc00021e3b48127a`. `pytorch_model.bin`, `config.json`, `model_args.json`, and `vocab.txt` must all match the pinned SHA-256 values. The worker loads a verified temporary copy of those four files. Training state and other companion files are unnecessary. The CLI fetches and installs nothing. [Official checkpoint](https://github.com/rxn4chemistry/rxn_yields/tree/d9e6b87ce1b881978490d68bfc00021e3b48127a/trained_models/uspto/uspto_milligram_random_test_epochs_2_pretrained/checkpoint-30204-epoch-2)
- The transformation is `100 × (z × 0.2665823839605277 + 0.5682449635048635)`. These values are the sample standard deviation and mean of the 241,632 training labels on the 0–1 scale from `milligram_train_random_split.tsv`. The protocol records the training file hash. Unclipped outputs outside 0–100 are flagged. [Official training code](https://github.com/rxn4chemistry/rxn_yields/blob/d9e6b87ce1b881978490d68bfc00021e3b48127a/training_scripts/launch_uspto_training.py#L90-L96), [author training data](https://ibm.ent.box.com/v/uspto-yields-data/file/683197754004)
- The 240-second deadline covers the isolated, two-thread CPU worker. `-B`, offline environment variables, a Python socket guard, and run-local cache paths keep inference local. Each row is checked for exact tokenizer coverage, unknown vocabulary IDs, and the 300-token limit including the two special tokens. These are encoding checks. A tokenizer pass provides no chemical plausibility or applicability evidence.

## Outputs

| Artifact | Contents |
| --- | --- |
| `manifest.json` | Process status, wall time, return code if available, failure details, and artifact and runner SHA-256 hashes |
| `input.json`, `protocol.json` | Untouched input bytes and the exact selected inputs, scenario, normalization and verified checkpoint hashes recorded before launch |
| `raw-predictions.json` | Per-step status `exploratory` or `failed`, unknown applicability, a null validated yield and raw diagnostics or structured error |
| `environment.json`, `stdout.log`, `stderr.log`, `worker-error.json` | Installed versions, logs, and a structured worker error when applicable |

Exit 0 indicates that all requested exploratory rows completed. Exit 1 covers invalid input, missing or mismatched assets, worker errors, partial results and timeout. Successful rows completed before a worker error or deadline stay in the raw output. Exit 2 indicates CLI usage errors, including an existing output directory. The runner writes no validated yield table.
