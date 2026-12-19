# Examples

## Enriched saved-evidence example

Use Python 3.12 to prepare a fresh combined job from the saved gefitinib and linezolid evidence. The bundle includes seven core figures and two Discovery Studio exports showing the same RDKit/MMFF electrophile conformer in CPK and Stick. The RDKit distance probe is a separate analysis. The MOPAC phenol calculation has its own input and coordinates. [Prepare the enriched example](../references/enriched-examples.md) · [Geometry records](enriched/research/geometry/approach.md)

The historical 017 OpenCode and Pi runs used Solar Pro 4 High with 293 matching declared inputs. Each included nine images. The PDFs were 14 pages for OpenCode and 15 for Pi. Both drafts required scientific corrections. These observations apply to that pair of runs. [017 comparison](enriched/research/controls/harness-comparison.json) · [OpenCode writer](../references/solar-writer.md) · [Pi harness](../references/pi-harness.md)

## Raw prediction examples

These examples come from the saved `gefitinib-merged` and `linezolid-merged` runs. Both AiZynthFinder searches completed 100 iterations on November 30, 2026 UTC. The raw route exports contain all routes from each run. The three downstream models were run on the steps of route index 0 for each target. [File hashes, run timestamps, and step counts](manifest.json)

| Target | Exported routes | Selected steps | Parrot candidates per step | ASKCOS candidates per step | Exploratory yield rows |
| --- | ---: | ---: | ---: | ---: | ---: |
| Gefitinib | 7 | 2 | 15 | 3 | 2 |
| Linezolid | 14 | 3 | 15 | 3 | 3 |

## Read the examples

- `raw/route/routes.json` holds the AiZynthFinder export. `raw/route/target.json` identifies the validated molecular input. The selected route has maximum depth 2 for both targets. Stock membership refers to the search stock used in the run. [Route runner](../references/route-runner.md)
- `raw/condition/conditions.csv` holds ranked Parrot candidates. The reaction SMILES appears on the first row of each group. Use `raw/condition/input-audit.json` to map a step's `canonical_input` and `inference_index` to its CSV group. [Parrot runner](../references/condition-runner.md)
- `raw/askcos/results.json` holds ranked ASKCOS v2 FP-small candidates, including scores, predicted temperatures in Kelvin, and raw amounts with unverified units. Join to the submitted input by `target` and `step_id`. [ASKCOS runner](../references/askcos-runner.md)
- `raw/yield/raw-predictions.json` holds exploratory USPTO Yield-BERT diagnostics for the exact submitted reactant and product strings. Every row has unknown applicability and `validated_yield_percent` set to `null`. Use the submitted `raw/yield/input.json` for the original component order. [Yield runner](../references/yield-runner.md)

Each target includes the submitted `input.json` for Parrot, ASKCOS, and Yield-BERT. The raw files are byte-for-byte copies from the merged runs. The derived manifest records their byte lengths and SHA-256 hashes, checked against the merged runs’ artifact inventories. The Git attributes preserve the original line endings.

The examples are a curated subset. The original route request contains a machine-specific asset path. The full run configuration, search tree, logs, environment records, model assets, and evidence bundles remain outside the examples. The files illustrate model output without establishing experimental feasibility or validated yields.
