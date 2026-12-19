# Resolve a target structure

Use `scripts/resolve_target.py` before passing SMILES to `predict_route.py`. Each invocation takes exactly one identifier or an explicit structure. Run from the project root using the [report Python with RDKit and Pillow](model-setup.md#보고서용-python-준비), assigned to `$ProjectPython`. Use a new output directory each time.

```powershell
& $ProjectPython -B scripts/resolve_target.py --name "Gefitinib" --out runs/gefitinib-identity
& $ProjectPython -B scripts/resolve_target.py --cid 441401 --out runs/linezolid-identity
& $ProjectPython -B scripts/resolve_target.py --name "165800-03-3" --submitted-kind cas --out runs/linezolid-by-cas
& $ProjectPython -B scripts/resolve_target.py --smiles "CCO" --out runs/explicit-identity
```

Names and CAS-formatted strings use PubChem PUG REST exact-name lookup (`name_type=complete`) to find CIDs. `--submitted-kind cas` labels the submitted string. CAS-shaped name queries are also labelled automatically. This is a PubChem synonym lookup. It does not confirm the registry number in the CAS registry or establish the user's intended chemical identity, form, salt, or stereoisomer. A CID query starts at PubChem's property endpoint. Direct SMILES performs all checks locally and makes no HTTP requests. [Official PubChem PUG REST reference](https://pubchem.ncbi.nlm.nih.gov/pcfe/docs/markdown/pug-rest.md)

## Selection and failure evidence

The property request uses `SMILES`, which PubChem defines as including stereochemistry and isotopes, together with InChI, InChIKey, molecular formula, component count and stereo counts. Connectivity-only fields are never substituted. If RDKit is available, the script parses the structure, checks component count and potential unassigned stereo, and compares its computed InChI, InChIKey and formula with the PubChem record. If RDKit is unavailable, it preserves the candidate with `unverified` status when no other issue was found.

`resolution.json` records the original submitted query, returned CIDs, candidate properties, local checks, and `handoff_ready`. Read `selected.isomeric_smiles` only when `handoff_ready` is `true`. Multiple CID matches, multiple components, missing stereo-capable SMILES, unassigned stereochemistry, and conflicting property evidence leave `selected` null and require structure confirmation. The resolver does not pick a CID from a list, remove salts, infer a protonation state, or assign stereo. For more than 25 returned CIDs it retains the list and skips the secondary property request.

The `failure` object includes `source`, `code`, and `message` for use by a failure-aware reporting workflow. Preserve the resolution folder with its linked raw evidence. The normal route command receives the selected SMILES and display label; it does not automatically bundle the successful resolver capture into the report job. Ambiguity, unverified validation, HTTP faults, and invalid input exit 1. A handoff-ready result exits 0. CLI usage errors and an existing output directory exit 2.

## Prepare a diagnostic-only job

For a completed resolver result with `handoff_ready: false`, use the recorded resolver directory directly. In the commands below, replace `runs/target-identity` with the actual resolver output path. This covers failed lookups, invalid input, ambiguous matches, and unverified structures. Use the report Python with RDKit and Pillow for rendering, including the empty figure manifest, and use fresh output directories.

```powershell
& $ProjectPython -B scripts/prepare_resolution_context.py --resolution-run runs/target-identity --out runs/target-resolution-context
& $ProjectPython -B scripts/render_context.py --context runs/target-resolution-context/solar-context.json --out runs/target-resolution-figures
& $ProjectPython -B scripts/prepare_solar_job.py --context runs/target-resolution-context/solar-context.json --figures runs/target-resolution-figures --skill skills/synthesis-report/SKILL.md --out runs/target-resolution-job
& $ProjectPython -B scripts/verify_solar_inputs.py --job runs/target-resolution-job
```

The adapter keeps the original query, status, failure, returned CIDs, and candidate records in `target_resolution`. It snapshots `resolution.json` and only its declared HTTP bodies under `raw/resolution/` in the context, with a byte count and SHA-256 for each file. It rejects missing, altered, or out-of-scope captures. A lookup attempt that received no body remains in the resolution record. The resulting job has `job_mode: diagnostic_only`, an empty figure inventory, and no `evidence.json`. Skip route, condition and yield prediction and auxiliary merge on this path.

## Write and export the diagnostic report

After input verification, set `$OpenCode` to the installed native OpenCode 2.0.18 executable. Live writing uses your authorized Solar Pro 4 connection. The PDF check and export use desktop Word under the current Windows user. For offline preparation, use `& $ProjectPython -B scripts/run_solar_writer.py --job runs/target-resolution-job --out runs/target-diagnostic-prepare --prepare-only`. [Writer prerequisites](solar-writer.md#opencode-writer)

```powershell
& $ProjectPython -B scripts/run_solar_writer.py --job runs/target-resolution-job --out runs/target-diagnostic-run --opencode $OpenCode --variant high --check-pdf
& $ProjectPython -B scripts/export_report.py --markdown runs/target-diagnostic-run/job/report.md --generation-manifest runs/target-diagnostic-run/generation.json --output runs/target-diagnostic-run/report.docx --pdf runs/target-diagnostic-run/report.pdf
```

Export only after the writer produces a verified `generation.json`. Keep failed attempts and use a new output directory for each retry. Review the failure scope and recovery instructions: HTTP 404 means that query returned no CID, not that the substance does not exist. Direct SMILES skips HTTP lookup but still requires local structure validation. See [writer requirements](solar-writer.md) and [export verification](report-export.md).

## Validated target without a usable route

When the structure is already validated but the route runner fails or exports no usable reactions, retain that actual route run. Build its context and target figure instead of using the unresolved-structure adapter:

```powershell
& $ProjectPython -B scripts/build_report_context.py --route-run runs/target-route --out runs/target-failure-context
& $ProjectPython -B scripts/render_context.py --context runs/target-failure-context/solar-context.json --out runs/target-failure-figures
& $ProjectPython -B scripts/prepare_solar_job.py --context runs/target-failure-context/solar-context.json --figures runs/target-failure-figures --skill skills/synthesis-report/SKILL.md --out runs/target-failure-job
& $ProjectPython -B scripts/verify_solar_inputs.py --job runs/target-failure-job
```

Use the verified failure job in the writer/export sequence above with fresh run paths. This is a target-only `report` job, not the zero-image `diagnostic_only` mode. The figure depicts the validated input; it is not a predicted route. Skip condition and yield inference when no reaction steps are available. Requested search settings are distinct from applied settings. For a worker timeout, give the recorded deadline and keep applied settings and search progress unverified when the effective configuration and search statistics are absent. A failure before search is not an unsuccessful chemical search, and supplying missing assets does not guarantee that environment checks, model loading or search will succeed. See [context status handling](context-builder.md).

## Raw HTTP evidence

Each completed HTTP response is saved verbatim as `http-NN.body`. `resolution.json` records request and response URLs, UTC timestamps, HTTP status, selected headers, body length and SHA-256. Responses above 1 MiB retain only the bounded prefix and are flagged incomplete without being parsed. A request has a 30-second wall-clock deadline, including response reads. A timeout records the attempted URL and the error. The CLI performs no retries or secondary database lookups.

From the project root, run `python -B -m unittest discover -s tests -p test_resolve_target.py` for local and mocked checks. Set `RESOLVE_TARGET_LIVE=1` to also verify the public gefitinib name and linezolid CID/CAS responses. The live test requires RDKit and uses temporary output directories.
