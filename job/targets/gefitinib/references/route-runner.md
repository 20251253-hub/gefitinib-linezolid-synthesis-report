# Local retrosynthesis runner

Run `scripts/predict_route.py` with Python from the existing AiZynthFinder 4.4.1 environment. Supply an explicit SMILES and a directory containing these four local course assets.

- `uspto_model.onnx` and `uspto_unique_templates.csv.gz` provide USPTO template expansion.
- `uspto_filter_model.onnx` provides the quick filter.
- `zinc_stock.hdf5` provides InChIKey stock membership.

```text
python -B scripts/predict_route.py --smiles "CC(=O)Oc1ccccc1C(=O)O" --name "aspirin" --assets "path/to/data" --out "path/to/new-run"
```

`--name` is an optional display label. `--out` must be a new directory. This command accepts SMILES directly. It performs no identifier lookup, network inference, or dependency installation.

## Search and validation

The stdlib supervisor creates `input.json` and an initial `result.json` before starting a separate worker. RDKit first validates the SMILES. Invalid strings, disconnected structures including salts, and placeholder atoms fail with explicit codes. Potential unspecified stereocenters or double-bond geometry generate warnings, and the worker searches the structure as submitted. Explicit formal charge is preserved and reported. Choosing a stereoisomer, salt fragment, or protonation state is the caller's responsibility.

The worker imports ONNX Runtime before AiZynthFinder, uses CPU providers, and seeds Python, NumPy and ONNX Runtime with 42. The supervisor starts it with `PYTHONHASHSEED=42`. It configures MCTS for at most 100 iterations, a 60-second search limit checked between iterations, and a maximum branch depth of six transforms. `--max-iterations` and `--search-seconds` can only lower the default limits. The 180-second external deadline covers worker startup, validation, model and stock loading, search, and export. Timeout handling terminates the worker process tree. A hard timeout may leave only the files already written. Timing cutoffs and native tree identifiers can vary across runs.

The worker enables `exclude_target_from_stock`, verifies exclusion after `prepare_tree`, and searches with `return_first=false`. `AiZynthFinder(configdict=...)`, `prepare_tree`, `tree_search`, `MctsSearchTree.serialize`, `build_routes` and `extract_statistics` are the APIs exercised with 4.4.1. Runs verify the effective search settings and model providers before search.

## Run artifacts

| File | Contents |
| --- | --- |
| `result.json` | Durable status, exit details, warnings, run summary if available, and artifact SHA-256 hashes |
| `input.json`, `target.json` | Original argument, optional label, bounds, and validated isomeric structure and identifiers when available |
| `environment.json`, `assets.json` | Exact runtime versions and input asset paths, sizes, and SHA-256 hashes |
| `config.json`, `effective.json` | Passed configuration, applied search settings, policy selection, ONNX providers, and stock exclusion evidence |
| `tree.json`, `search-stats.json`, `tree-profiling.json`, `statistics.json` | Native tree and library statistics. `number_of_steps` in MCTS statistics is the longest branch depth of the top result. |
| `routes.json` | Selected route trees with reaction metadata and a stock-solved flag for each route |
| `worker-result.json`, `stdout.log`, `stderr.log` | Worker outcome and logs |

Exit 0 means the search and export completed, including completed searches with zero stock-solved routes. Exit 1 covers input, environment, asset, model, and runtime failures, including a timeout. Incorrect CLI syntax or an existing output directory returns exit 2. A stock-solved route has all leaves in the configured stock snapshot. Chemical feasibility, current supplier availability, and experimental synthesis success remain unverified.

From the project root, run `python -B -m unittest discover -s tests -p test_predict_route.py`. Set `ROUTE_TEST_ASSETS` to the local assets directory to also run one fresh linezolid CLI smoke test at 20 iterations and 15 seconds. The tests create their outputs in temporary directories.
