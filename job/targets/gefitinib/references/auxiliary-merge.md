# Merge auxiliary evidence

Run from the project root using an existing generic v1 context, its validated
evidence bundle, and optional local auxiliary runs. Use a new output
directory. Omit both model flags to make a verified snapshot without
attaching auxiliary results. The merger performs no inference or network calls.

```powershell
python -B scripts/merge_auxiliary.py --context runs/target-enriched/solar-context.json --askcos-run runs/target-askcos --yield-run runs/target-yield --out runs/target-merged
```

Use the original generic context when supplying both runs. The merger
preserves the selected route, forward step IDs, and Parrot candidate sets.
It checks the context's recorded raw hashes and sizes, revalidates the base
bundle against the copied raw files, and checks its target and reaction
steps. Exact copies of the input context and evidence are in
`raw/merge-input/`. Run snapshots are under `raw/askcos/` and `raw/yield/`.
The source directories remain available for any run-local intermediate files.

## Run binding and interpretation

- ASKCOS requires the current `process.json` artifact fingerprints.
  Completed and partial runs additionally require the bound worker outcome,
  input audit, model records, and result rows. Candidate sets retain their
  original order, raw reactant and reagent amounts with unknown units,
  ranking scores, and both Kelvin and converted Celsius. Each candidate
  points to its original JSON record. Only completed runs contribute numeric
  Kelvin estimates to `evidence.json`, with applicability marked unknown.
  A partial run retains its verified successful rows in context and its
  failed row diagnostics. The evidence bundle records the partial run as
  failed and contains zero numeric temperatures from that run.
- Yield requires the current v1 manifest, artifact fingerprints, and
  preregistered reactants-and-products-only scenario with the pinned
  checkpoint and transformation. Per-step `yield_diagnostic` retains the
  exact input reaction, unclipped model output or failure, and its raw
  locator. Numeric diagnostic fields belong only in the raw diagnostic
  record. Validated yield is null, applicability is unknown, and the
  evidence run is marked unsupported for validated yield use even when the
  diagnostic execution completed.
- For each run, match exact target and step IDs to the entire selected route.
  If route and run reaction strings differ, compare sorted literal
  dot-delimited components independently on both sides, keeping duplicates
  and stereochemical spelling. This fallback establishes a route occurrence
  link. Each producer audit, protocol input row and result row must match its
  own submitted reaction **exactly**, including component order. The link
  provides no evidence that an alternate order gives the same model output.

## Outputs and failures

The output root contains `solar-context.json` and revalidated `evidence.json`.
Render figures from the **merged** context so the figure manifest binds its
exact bytes. Then give the same context and figure directory to
`prepare_solar_job.py`.

A verified runner failure or timeout is attached as a diagnostic outcome
without merging its result rows. Failed, timed-out and invalid-input attempts
still require fingerprinted submitted inputs matching the selected route.
An unbound or wrong-target attempt is preserved as raw evidence but rejected
instead of being attributed to the current steps. The CLI can exit 0 for a verified partial
or failed runner status. Read `auxiliary_runs` for the actual statuses.
A hash, schema, scenario or identity mismatch exits 1, keeps copied raw
diagnostics, and records the rejected run in the context's `errors`, which
blocks figure and Solar job preparation. A rejected base or final evidence
validation failure instead writes `merge-error.json`. Missing model evidence
does not establish synthesis feasibility or Solar authorship.

```powershell
python -B -m unittest discover -s tests -p test_merge_auxiliary.py -v
```
