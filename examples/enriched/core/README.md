# Saved core evidence for gefitinib and linezolid

This fixture replays the core model evidence from the saved combined-v21 case. It includes selected routes and search summaries, Parrot conditions, ASKCOS candidates, exploratory Yield-BERT records, exact submitted model inputs, and seven route and target PNGs plus the two target SDFs. The validated experimental yield fields remain null. The fixture covers core evidence preparation. The curated case research is assembled separately.

## Prepare a portable combined job

Run from the project root with standard-library Python. Set `$core` to the new location if you have moved the fixture. Use a fresh output directory.

```powershell
$core = 'examples/enriched/core'
$out = 'runs/saved-core-replay'
foreach ($target in @('gefitinib', 'linezolid')) {
    python -B scripts/validate_evidence.py "$core/$target/context/evidence.json"
    if ($LASTEXITCODE) { throw "Evidence validation failed for $target" }
    python -B scripts/prepare_solar_job.py --context "$core/$target/context/solar-context.json" --figures "$core/$target/figures" --skill skills/synthesis-report/SKILL.md --out "$out/$target"
    if ($LASTEXITCODE) { throw "Job preparation failed for $target" }
    python -B scripts/verify_solar_inputs.py --job "$out/$target"
    if ($LASTEXITCODE) { throw "Input verification failed for $target" }
    python -B scripts/build_report_facts.py --job "$out/$target" --out "$out/$target-facts.json"
    if ($LASTEXITCODE) { throw "Facts build failed for $target" }
}
python -B scripts/prepare_combined_solar_job.py --job "gefitinib=$out/gefitinib" --job "linezolid=$out/linezolid" --out "$out/combined"
if ($LASTEXITCODE) { throw "Combined preparation failed" }
python -B scripts/verify_solar_inputs.py --job "$out/combined"
if ($LASTEXITCODE) { throw "Combined input verification failed" }
```

The facts JSON files are companion indexes outside the prepared jobs. The [combined job guide](../../../references/combined-solar-job.md) covers the separate writer stage. For a fresh inference run, use the [model acquisition guide](../../../references/model-setup.md) and [pipeline](../../../references/pipeline.md). The saved records in this fixture are inputs to the replay and capture the original runs.

## Artifact provenance

The [artifact manifest](manifest.json) lists fixture-relative paths, source locators inside combined-v21, tool versions or model revisions, and original and published SHA-256 digests and byte counts. Entries with a `derivation` record describe the portable changes. The evidence bundles, saved model result tables, and figure outputs retain their original bytes. The portable contexts and compact completion records omit private paths and link only to included files. Their inventories use the published bytes. The figure manifests bind to the portable context digests and retain the original figure output digests.

Raw logs, full search trees, earlier snapshots, model weights, and report drafts are excluded. The projected completion records preserve the original statuses and counts. Replay creates a new job inventory from the local fixture and canonical skill.
