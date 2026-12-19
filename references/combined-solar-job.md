# Prepare one combined Solar Pro 4 report job

From the project root, use Python 3.12 to pass two or more prepared single-target job directories. Each must be a version 1 report job with validated evidence, produced by the single-target preparer. Build all child jobs with the same bytes at the canonical skill path. For a worked replay using saved gefitinib and linezolid evidence, use the enriched example preparer. [Single-target job preparation](solar-job.md) · [Enriched example preparation](enriched-examples.md)

```powershell
py -3.12 -B scripts/prepare_combined_solar_job.py --job gefitinib=runs/gefitinib-solar-job --job linezolid=runs/linezolid-solar-job --out runs/combined-solar-job
```

Use distinct source directories and unique target slugs of up to 64 characters. Slugs use lowercase ASCII letters and digits with single hyphens between groups. The output must be a new directory outside every source job. Input and output paths and declared inputs must be free of symlinks and junctions.

The command stages and checks all declared files for the exact byte count and SHA-256 before publishing the bundle. It compares the canonical skills byte-for-byte. Each `targets/<slug>/` subtree preserves the child job manifest and all its declared files, including the child task, as original bytes at their original relative paths. The combined `job-manifest.json` records target entry points and hashes and byte counts for all bundled files except itself. A successful command prints the combined manifest path.

## Run the report separately

To write with actual Solar Pro 4, pass the combined bundle to the OpenCode writer or prepare a Pi comparison with the root `task.md` and Pi tool mapping. The task directs Solar to verify the inputs, read the shared skill and each target's context and evidence, and write one fresh Korean `report.md` at the root. The PDF page limit is 20 pages for the entire report, including references. Use target-prefixed display IDs such as `gefitinib:step-01` and image links such as `targets/gefitinib/figures/step-01.png`. This keeps repeated step IDs and figure names scoped to their target while preserving each route's underlying data. [OpenCode writer](solar-writer.md) · [Pi harness](pi-harness.md)

Report validated yield values as unavailable. Raw exploratory values and sensitivity analyses can appear separately with their scenario, provenance, and applicability limits. Record the actual model identifier, transcript, and report hash in the separate execution workflow. Verify the page count and inspect figure and table layout after export. [Report export](report-export.md)

Route images must belong to the target's figure manifest. Additional-analysis images, such as a direct DS render, may instead belong to its verified `research/` inventory when supplied notes establish their source and interpretation limits. Use their full target-prefixed paths and distinguish them from route diagrams or transition-state calculations.

In the enriched example, the two DS exports show the same RDKit/MMFF electrophile conformer as CPK and Stick. The distance probe is a separate RDKit analysis, and the MOPAC phenol case uses separate coordinates. [Geometry records](../examples/enriched/research/geometry/approach.md)

The historical 017 comparison used 293 common declared inputs and Solar Pro 4 High. Both drafts required scientific corrections. See the saved JSON for the page and image counts and the limits of the comparison. [017 comparison](../examples/enriched/research/controls/harness-comparison.json)

Preparation runs locally with standard-library Python 3.12 and leaves report generation to the separately authorized Solar session.

## Tests

```powershell
py -3.12 -B -m unittest discover -s tests -p test_prepare_combined_solar_job.py
```
