# Report context builder

Run from the project root with standard-library Python.

```powershell
python -B scripts/build_report_context.py --route-run path/to/route-run --out path/to/new-context
python -B scripts/build_report_context.py --route-run path/to/route-run --route-index 0 --condition-run path/to/parrot-run --out path/to/new-enriched-context
```

`--route-index` selects an exported route by its zero-based position and defaults to 0. The builder uses the generic `predict_route.py` version 1 artifact schema. Use a new output directory for each invocation. To prepare a Parrot run, supply the first invocation's `condition-input.json` to `predict_conditions.py` and retain the same route index when building the enriched context. The builder reads local files and uses Python's standard library.

## Output files

| File | Contents |
| --- | --- |
| `solar-context.json` | Versioned report data with target, route and condition run status, selected steps, source provenance, and unavailable values |
| `condition-input.json` | Parrot input records in forward dependency order with `target`, `step_id`, and `reaction_smiles` |
| `route-steps.csv` | One row per reaction with forward order, depth, direct producer IDs, and the assembled forward reaction string |
| `condition-candidates.csv` | One row per mapped Parrot candidate with step ID, rank, slots, beam score and raw CSV line |
| `evidence.json` | Validator-checked evidence-schema v1 subset for a validated target and accepted artifacts |
| `raw/route/`, `raw/condition/` | Byte-for-byte snapshots of supplied top-level run files excluding temporary files, with recorded sizes and SHA-256 digests in the context |

`solar-context.json` retains the `solar-report-context` version 1 format and
adds an `evidence_bundle` status with the relative bundle path or unavailability reason.

## Route selection and status

Each reaction occurrence gets an ID derived from the export index and tree path. The same export and index produce the same IDs regardless of the optional condition run. Each reaction follows its precursor-producing reactions in the output. Sibling order comes from the source tree. Direct producer IDs, precursor occurrences, and leaf stock flags preserve branches and repeated molecules. Forward reaction strings join precursor molecule strings with dots and place the product after `>>`. The exported retro reaction string and metadata are retained separately.

`reaction_count` counts all reaction occurrences. `max_depth` counts the reactions along the longest leaf-to-target branch. `stock_solved` records membership of every route leaf in the configured stock snapshot. `experimental_feasibility` remains `unverified`. A completed run with an exported unsolved candidate can expose that candidate as `stock_unsolved`, even if the number of stock-solved exports is zero. An empty export is `no_routes`. A selected tree containing only a molecule is `no_reactions`.

Failed, timed-out, and still-running route jobs preserve their recorded status, stage, and available diagnostics. When there are no selected steps, the condition input is an empty array and the tables have headers only. A recorded model failure or empty route export is a successful context build and exits 0. An invalid artifact, integrity error, invalid route selection, or condition mismatch writes diagnostics to the context and exits 1. CLI argument and output directory errors exit 2.

The builder checks every declared route artifact against the copied bytes before extracting route evidence. Available run records supply the runner hash, package versions, model and stock asset hashes, requested and applied limits, policy IDs, and provider and stock-exclusion settings. The context preserves missing runtime facts as absent or null. A copied file and its measured digest are available for inspection even when the declared digest fails verification.

## Condition evidence

Supply a condition run with a **v2** `process.json` completion record. The builder verifies the recorded SHA-256 and byte count of every declared artifact. A successful run requires a worker return code of zero and declared fingerprints for `input.json`, `protocol.json`, `input-audit.json`, `manifest.json` and `conditions.csv`. Missing, mismatched, or legacy completion records reject the merge. Run Parrot again to supply v2 artifacts. Failed v2 runs retain their status and available diagnostic files without producing candidates.

The protocol input hash must match the original input bytes. The audit must cover exactly the target and step identities in `condition-input.json` and match the original runner input strings. The builder compares each audited raw reaction to the corresponding selected step. The permitted fallback sorts dot-delimited component strings independently on each side of `>>`, preserving multiplicity. This is a string comparison.

The builder matches each CSV group header to a unique canonical reaction and its audited `inference_index`. Repeated occurrences can share that exact pair and each receives the same candidates with their original CSV line numbers. Missing, extra, repeated CSV groups and ambiguous audit relations reject the merge. Scores remain CSV text and represent beam ranking.

Temperature, time, and yield remain null. Yield status is `not_run` and applicability is `unknown`. The context is data for report preparation. Solar execution and authorship require a separate run record.

## Evidence bundle bridge

The builder runs the existing [evidence validator](evidence-schema.md) before publishing `evidence.json`. The bundle links verified model runs and route steps to the copied raw artifacts and records unattempted yield with null values. Reported reaction class labels come from route metadata when present. Categorical slots and beam scores stay in the context and CSV. The run entry for successful Parrot output links directly to the verified raw CSV.

Rejected artifacts, a running route, and unavailable required target or model identity remain in diagnostic context. These states have an unavailable evidence status. A completed search with zero routes, or a recorded failed route with a validated target, can still produce failure evidence. A failed condition run is included only when its recorded input matches the selected route. Unlinkable attempts retain their diagnostics in the context.

## Checks

```powershell
python -B -m unittest discover -s tests -p test_report_context.py
```
