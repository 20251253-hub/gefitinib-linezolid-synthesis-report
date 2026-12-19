# Shared enriched-case research evidence

This directory contains one shared research set for the saved gefitinib and linezolid cases. The author notes link to primary literature and distinguish exact precedents, analogies, measurements, and predictions. The saved auxiliary records cover the G2 PM6 pKa and separate partial charges, EPI Suite estimates, the two Discovery Studio views of one conformer, a separate RDKit geometry probe, and the model controls.

- [Literature and condition notes](literature/target-literature-review.md) · [Conditions](literature/condition-property-review.md) · [G2 selectivity](literature/gefitinib-selectivity-case.md) · [L3 patent example](literature/linezolid-patent-precedent.md)
- [MOPAC scope and site](mopac/review.md) · [Saved result excerpt](mopac/phenol-pka-results.json) · [Input deck](mopac/phenol-pka.mop)
- [EPI Suite methods and measured comparisons](literature/property-comparison.md) · [Saved target and intermediate rows](epi/raw-output.json). Gefitinib and linezolid estimates are at JSON Pointers `/results/4` and `/results/11`. The acetic anhydride calibration is another row in that response. The separate `control-*.json` files are an ethanol CLI smoke check.
- [Geometry methods and limitations](geometry/approach.md) · [CPK view](geometry/electrophile-cpk-export.png) · [Stick view](geometry/electrophile-stick-export.png)
- [Grouped DRFP control](controls/drfp-control.md) · [Single USPTO holdout control](controls/uspto-control.md) · [Yield input-order pairs](controls/yield-order-input.json) · [Paired results](controls/yield-order-summary.json)
- [Gefitinib G1 and G2 bond changes](chemistry/gefitinib-bond-changes.json) record the saved route connectivity, zero-based atom indexes, and RDKit reconstruction checks.
- [Historical harness comparison](controls/harness-comparison.json) records one matched-input OpenCode and Pi run using numeric counters and method limits. Both drafts required corrections. The comparison does not establish a causal harness effect.

## Use with the saved evidence

[facts-template.json](facts-template.json) preserves the curated index in its original job-relative namespace. Use [manifest.json](manifest.json) to map its research and image paths into the new job and to bind its core inputs to the [portable core fixture](../core/README.md). The lookup keys in `source_map` and `core_bindings` are source identifiers. Their `path` values are relative to this directory. The assembler must replace the original references and fingerprints with those of the actual copied files before declaring the resulting writer index. Preserve a single shared copy of the research and both additional-analysis images.

The template also includes `structure_class_facts`, an author-derived addition to the saved index. RDKit confirmed the G2 electrophile class, the linezolid side-chain amide, and the L2 aryl substitution positions against the core SMILES. The added facts keep PM6 net charges separate from the pKa routine and distinguish the Discovery Studio conformer from the MOPAC-optimized molecule. The Sousa comparison identifies the varying conditions in entries 1 and 5 and cites the primary PDF and the author summary. The omitted page image remains historical fingerprint evidence. The manifest records the original authored addendum and the new template fingerprint.

The mapping labels byte-identical artifacts, notes whose line numbers still point to the same text, and compact replacements where an old locator identifies only the original. For the MOPAC excerpt, `locator_map` maps original line locators to JSON Pointers. [Source locators](source-locators.json) retains author-note link labels, locations, and original fingerprints when the underlying file was available. Links to an omitted local file lead to this provenance index. Thesis figure and table links point to the publisher’s PDF pages.

Use the [combined preparation guide](../../../references/combined-solar-job.md) and [input verifier](../../../references/solar-input-verification.md) for the new job. The saved-evidence path can prepare writer inputs without inference. A full replay uses the [public workflow](../../../references/pipeline.md), obtains the model and auxiliary software separately, and reruns the analyses. No new inference, cross-machine replay, or Solar writing was performed for this package.

The PNGs are original molecular exports and the SDFs are generated project coordinates. Source documents, their scanned pages, software distributions, model weights, raw logs, and training corpora are excluded.
