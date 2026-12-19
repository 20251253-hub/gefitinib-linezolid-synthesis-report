# Current-result index for the writing model

From the repository root, prepare a compact JSON index after preparing a single-target job:

```powershell
python -B scripts/build_report_facts.py --job runs/target-solar-job --out runs/target-facts.json
```

The output path must be new. The builder verifies the declared source fingerprints before extracting current target identity, full target-prefixed step IDs, exact reaction strings, figure mappings, current run statuses, failures, the first three condition candidates with their own scores, and exploratory yield diagnostics. It does not write report prose or infer chemical names. When no target label is supplied, it uses the validated canonical SMILES label already used by the evidence bundle. Each source has a byte size and SHA-256. Paths in the index resolve from the single-target job directory, including when that directory is nested inside a combined job.

Read the current index first, then consult its cited raw files as needed. Ancestor files under raw/merge-input describe an earlier processing stage and must not replace the current evidence. The index preserves completed inference separately from unsupported validated use and keeps null validated yield values null.

Use `askcos.top_three[].report_display` first when writing ASKCOS tables or prose. The view gives the original rank and reagent ranking score, temperature in K and °C rounded to two decimal places, and the source locator. The component SMILES come from the candidate's `reagents` keys and have unassigned roles. Raw amounts have unknown units, so omit amounts and equivalents from the report. The original candidate fields and their amount mappings remain available for provenance.

For a selected route, `route_summary` separately gives the reaction count and longest dependency-path depth. Both are computed from the current step graph and checked against recorded route metadata when present. A three-reaction convergent route can have depth two. The summary rejects unknown dependencies and cycles; it does not establish experimental feasibility.

Supported modes currently cover completed/partial current yield runs with mapped raw rows, and diagnostic_only jobs without a validated structure. A missing mapping or unsupported input layout fails explicitly. Do not invent an index for such a case: retain the diagnostic and use the current context/evidence directly for a limitation report.

For combined writing jobs, generate one index per nested target. Bind the generated files into the new combined job's input inventory before starting Solar, and record their hashes. Keep old prepared jobs unchanged. Figure paths require the corresponding target directory prefix in the combined report.

Before completing a generated report, run the read-only format checker:

```powershell
python -B scripts/check_report.py --markdown runs/target-solar-job/report.md --minimum-images 1
```

Use repeated `--required-image` arguments for every target and stage image in the figure manifests, relative to the report directory. A placement count alone is insufficient because repeated copies can conceal missing stages. For example, add `--required-image figures/target.png --required-image figures/step-01.png` for a one-step job. Set the image minimum to the actual validated inventory if useful; use zero and no required images for diagnostic-only jobs. A successful check verifies supported syntax and readable required images, not caption accuracy, scientific accuracy or final PDF pagination. The checker reports detected unsupported syntax and orphan table rows together so the writing model can fix them in one pass. Solar makes its own report corrections. Maintainers change the skill for subsequent independent generations.
