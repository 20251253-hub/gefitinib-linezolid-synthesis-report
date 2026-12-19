# Prepare a Solar report job

Run from the project root with standard-library Python. Use the generic version 1 `solar-context.json` and the output directory from `render_context.py` for that exact context file. Use the canonical `skills/synthesis-report/SKILL.md` from its project layout.

```powershell
python -B scripts/prepare_solar_job.py --context runs/target-enriched/solar-context.json --figures runs/target-figures --skill skills/synthesis-report/SKILL.md --out runs/target-solar-job --reference path/to/verified-literature-notes.md
```

Omit `--reference` when no notes are available. Repeat it for each supplied local file. Review optional reference contents and their citations before handing them to a writing model. Reference hashes establish which bytes were supplied.

## Bundle contents

| Path | Purpose |
| --- | --- |
| `task.md` | Instructions for a separate, explicitly selected Solar Pro 4 run |
| `job-manifest.json` | Preparation status, requested model and output, entry points, and the byte size and SHA-256 of every other bundled file |
| `context/solar-context.json` and `context/raw/` | Exact context bytes and the raw files declared in its inventory |
| `context/evidence.json` | Exact evidence bytes when the context declares validated evidence, with its linked raw files under `context/raw/` |
| `figures/manifest.json` and its declared outputs | Exact figure manifest and its hash-verified images and structures |
| `skills/synthesis-report/SKILL.md` and `references/` | Canonical skill and top-level project Markdown, JSON and TXT references, including observed dependency pins, with relative links preserved |
| `research/` | Explicit research files and opt-in linked evidence, with numbered directories to preserve distinct sources sharing a filename |

The job requires a new output directory. Files are staged and validated before publication. The preparer checks raw artifact SHA-256 and sizes, figure output SHA-256, the binding to the exact context bytes, and matching forward step IDs and dependencies. It also runs the project evidence validator on the staged `evidence.json` and checks that its target and reaction steps match the context. Declared paths must resolve within their input roots. Contexts with integrity errors, missing evidence declarations, or unbound figure manifests are rejected.

The manifest preserves the context's `evidence_status`. A validated target requires validated evidence, including when a search fails after target validation. If the context declares evidence unavailable because no target structure was validated, the preparer can publish a `diagnostic_only` job with `evidence: null`. Its task describes the failure without requesting a route, condition or yield prediction. Use the corresponding generic figure manifest, which can have an empty `outputs` inventory.

For a selected route, `task.md` includes a compact display of up to three available candidates per condition model and the recorded yield diagnostics. Candidate values are checked against staged raw records; Parrot groups are also bound to the current target, step, and submitted reaction through the staged input audit. ASKCOS amounts with unknown units are omitted. Execution status, raw-row classification, evidence support, applicability, validated yield, normalized output, and transformed percentage remain separate. Missing runs do not acquire an execution claim. This display supplies evidence; an enriched or combined job's required table contract still determines the report layout and candidate ranks.

The Yield-BERT display includes `submitted_input` when the completion record binds the staged input, protocol, and raw predictions by fingerprint, and the submitted target, step, and exact reaction agree across those records. Its locators point to the reaction in both `input.json` and the protocol. If the bound protocol or input is absent, the display omits `submitted_input` and leaves the submitted order unconfirmed. The recorded `unclipped_model_percent_outside_0_to_100` flag applies only to the transformed percentage. The normalized prediction is a dimensionless z value. Parrot's submitted and canonicalized strings document condition-input mapping. A paired Yield-BERT order test requires separate declared yield results.

For a standalone selected route prepared without research references, `task.md` also supplies copy-ready Markdown for target identification and the route. It uses the bound target fields, exact reaction SMILES, step IDs and dependencies, and image paths with context and figure-manifest locators. The writer places the methods and any supported selection rationale after the target figure. The route blocks are complete as supplied. In a combined job, follow the root task and its required tables. The copied child task records the standalone presentation.

Keep the bundled bytes intact. Without `--reference-root`, the preparer copies explicit research files byte-for-byte and marks recognized local Markdown links unresolved.

## Bundle linked research evidence

Add `--reference-root ../work` to opt in for notes under that directory. Use a fresh output path such as `runs/target-solar-job-v2` to preserve an earlier job. Eligible links resolve relative to the original note, within the reference root. Markdown inline links, images, and reference definitions can be rewritten to bundle-relative paths with the original fragment. External URLs and same-document anchors stay intact. The preparer skips code spans and fenced blocks and leaves detected HTML links unresolved.

Automatic copying is limited to one level of linked text, data, structure and image files, with a 2 MiB per-file limit and 20 MiB total across distinct linked files. PDFs, model paths, executables and archives are excluded. The preparer does not follow symlinks or junctions. A Markdown target is mapped only if supplied separately as a `--reference`. Explicit files are separate inputs, and their local links can still be unresolved.

`reference_records` lists each explicit file's original and bundled fingerprints, whether it was rewritten, and its recognized local links. Resolved links record their bundled paths and rewritten URLs. Unresolved links retain their original spelling and include a reason. Review unresolved entries before relying on those citations. Linked evidence and the raw model artifacts are copied byte-for-byte.

## Use the prepared job

Open the job directory as the working directory of the separately authorized Solar Pro 4 session and supply `task.md` as the writing prompt. The task directs the session to read the skill first, verify the bundled evidence, and write UTF-8 `report.md` at the job root. Keeping `report.md` beside the `figures/` directory lets the export tool resolve local figure links.

The prompt preserves unavailable yield values and keeps exploratory yield diagnostics separate from supported predictions. It also preserves independent condition sets, evidence status, and branch order. The later export must verify the 20-page limit and inspect figure and table layout. The report must follow the supported Markdown subset. [Report export](report-export.md)

Preparing a job requires no Solar or API calls. To create the fresh runtime, run the checker wrappers, and save the actual model record, transcript, and export manifest, follow the [public Solar writer workflow](solar-writer.md).

Build a [current-result writer index](report-facts.md) to keep step/figure/candidate mappings and current status distinct from ancestor audit snapshots. This is a derived data index, not report prose.

For one report covering multiple targets, keep the prepared jobs separate and use the [combined job preparer](combined-solar-job.md). It retains target-specific step IDs and figure paths and requests one report with a 20-page total limit.

## Tests

```powershell
python -B -m unittest discover -s tests -p test_prepare_solar_job.py
```
