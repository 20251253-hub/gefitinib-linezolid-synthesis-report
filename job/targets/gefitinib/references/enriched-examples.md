# Prepare the enriched saved-evidence example

The public gefitinib and linezolid packs contain saved model evidence, route figures, and the research used to interpret these cases. Prepare a fresh combined Solar job from the project root.

## Prepare a job

Set `$ProjectPython` to the executable in your project Python 3.12 environment, then use the commands for your harness. [Project Python setup](solar-writer.md)

```powershell
$ProjectPython = Resolve-Path '<path-to-project-python.exe>'
```

### OpenCode

```powershell
& $ProjectPython -B scripts/prepare_enriched_examples.py --section-format pretty --out runs/enriched-opencode
& $ProjectPython -B scripts/verify_solar_inputs.py --job runs/enriched-opencode
```

Pretty format writes indented JSON and keeps each declared research-section line below 2,000 UTF-16 code units for OpenCode's read tool. If the chemical interpretation or yield input section exceeds a limit with indentation, the preparer retries it as unindented multiline JSON at the same path with the same values and limits. [OpenCode writer](solar-writer.md)

### Pi

```powershell
& $ProjectPython -B scripts/prepare_enriched_examples.py --section-format compact --out runs/enriched-pi
& $ProjectPython -B scripts/verify_solar_inputs.py --job runs/enriched-pi
```

Compact format writes single-line JSON sections for Pi's paginated reader. [Complete Pi recipe](pi-harness.md#reproduce-the-enriched-pi-setup)

Use a new output directory. If the example packs have been moved, pass their parent directory with `--examples`. It must contain the `core` and `research` directories and their manifests.

The preparer uses the current checkout's canonical synthesis-report skill, verifies the case evidence, and generates a writer index for each target. The combined job includes a research facts index, saved structure features tied to the newly generated target indexes, and the shared research files. The report task references seven core figures and two Discovery Studio figures.

The root task lists the declared `report-facts/research-sections/` files for the writer to read in full.

Both formats preserve the evidence values and section paths. Display source fingerprints bind the exact bytes in the chosen format. The preparer splits chemical-reference data by group at the existing 15,000-byte formatted size threshold and checks both the 20,000-byte file cap and the escaped Pi page budget. The aggregate index keeps its formatted JSON and remains the source for tooling that discovers the required images.

New jobs use `reading_contract: research-sections-v2`: the task, all research sections and the structure-feature index remain required reads. The verifier still checks every input and the complete manifest. Full target indexes and raw contexts remain available for provenance or additional candidates, but their duplicate contents and the long hash inventory need not all be delivered to the writer. Older jobs retain their original read requirements. Reduced duplication is a workflow change, not evidence of improved scientific accuracy.

The research index uses job-relative paths and hashes of the published artifacts. An `original_source` record identifies the evidence in the saved reference job. A locator retained only in that record applies to the original artifact. Use the published artifact and any published locator when writing about the evidence.

The `supplementary_assessment` section links four assessment criteria to representative evidence, not an exhaustive inventory of literature observations. Its purification examples carry an explicit non-exhaustive marker. Its closing model-applicability example uses Yield-BERT; the other models' outputs remain in the required model and method sections. The writer projection also omits the redundant carbon–carbon double-bond count for the named G2 alkyl chloride; its identity, structure, class and source links remain. The original descriptors and all four model-applicability records stay in the published facts template. Aggregate and split indexes contain the same projected values, and their generated hashes are verified separately from the unchanged source pack.

The prepared job is the end of the saved-evidence replay. For separate report generation, see the [Solar writer guide](solar-writer.md). For rerunning the models with their released assets, see the [model setup](model-setup.md) and [pipeline](pipeline.md).

## Compact condition evidence

The assembler also generates `report-facts/research-sections/required_model_results.json` from the current target writer indexes. It contains the five steps' Parrot and ASKCOS rank-one records, with root-relative source files and their fingerprints. CSV citations retain the one-based physical line including the header; ASKCOS pointers retain each target file's own zero-based array. Read pagination offsets and combined target order must not replace these citations. This is a lossless factual projection, not new model inference or report prose.

New jobs declare `table_contract: rank-one-five-column-v1` and explicit `report_step` labels. The report checker verifies the section's manifest fingerprint and compares required table rows with these records: component tokens, rounded scores, temperatures and source locators. Each table needs its own model heading and the five-column layout in the skill. This bounded transcription check does not validate mechanisms, applicability, literature interpretation or scientific conclusions. Older jobs without this contract retain their original checks.

Fresh enriched jobs also declare `layout_contract: condition-tables-only-v1`.
When a unique condition section contains both verified model tables, keep
only headings, the two rank-one tables, and one capability table after them.
Cite the exact raw artifact paths in Methods and keep row locators in the
candidate tables. The existing document-wide path check still applies.
Jobs with the rank-one table contract alone keep the standalone-list check.

If the declared `chemical_interpretation.candidate_precedent_comparison`
includes a `display_table` with `table_contract: candidate-precedent-five-column-v1`,
the preparer checks its row keys against the approved pairs and its clickable
citations against the rebound literature crosswalk. Use those exact five cells
per row in one comparison matrix in Literature. The report checker compares
the complete declared matrix, including the source destination and locator.
A pinned matrix can also declare
`layout_contract: candidate-precedent-table-only-v1` inside its `display_table`.
Put the matrix in a uniquely titled subsection under a report chapter
(for example, a level-three heading under a level-two Literature heading).
Keep that subsection to its heading and one matrix. Put any separate
analysis under a sibling heading. Jobs with only the exact-cell contract
retain their previous layout behavior. If the same display also declares
`literature_layout_contract: literature-tables-only-v1`, use a single
level-two Literature or 문헌 chapter with headings, one declared literature
crosswalk, and the dedicated comparison matrix, in that order. Use those
tables for the evidence and experiment limits. Place distinct overall
judgment in the assessment chapter.

The prepared `physical_control.comparison_display` supplies two rows for
the four-column property comparison table. Use each row once, with its
declared estimate, approximate literature value, units and clickable source
destination. The checker validates these two rows when the display is
declared. The target melting-point rows keep their current requirements.

## Required methods and sources

The required `required_method_sources.json` section projects four groups of
facts. `methods` records the geometry preparation, MOPAC method and charge
unit, and EPI CLI module and version. When a pinned MOPAC preparation record
is present, a separate preparation entry records the RDKit version, embedded
conformer count, and selected MMFF conformer alongside the PM6 execution
method. When the declared property facts include
an equivalence record, the EPI entry carries its reference implementation,
version, status, and source binding. `models` pairs each declared repository
with its recorded versions or checkpoint identifiers. `condition_artifacts`
lists the two target-local model outputs per target. `measured_melting_points`
supplies both primary patent URLs and their published locators, the measured
range and method, and any recorded solid form, sample description, or separate
DSC peak with its conditions and locator. Optional fields are retained from the
pinned source without inventing missing measurements. A version tied
to a target stays tied to that target; the DRFP version comes from the separate
evaluation record.

The optional `required_method_sources.auxiliary_method_display` uses the
`auxiliary-method-table-v1` schema in
`report-facts/research-sections/required_method_sources.json`. Use its headers
and each row's `table_cells` for a compact role, tool and version, and method
table. The MOPAC calculation and its coordinate preparation have separate
rows. The renderer row preserves the release in the recorded application
label and uses the bound native export record. Each row's `sources` carries
the published job-relative paths, fingerprints, and locators. Rows without
recorded inputs are omitted. The table is writer guidance, and the checker
does not require it.

The optional `measured_property_display` contract derives the measured property
table from `measured_melting_points`. It gives each declared MP range and DSC
peak its own row, preserves the reported temperatures and units, and includes
the form, method, sample description or DSC conditions, and primary link with
its recorded locator. Missing or null form and method use `미기록` (unrecorded).
An explicit `unspecified` uses `미지정` (unspecified).
Use all declared display rows once in the same table. The checker reconstructs
the display from the measurement records and checks the report cells, link
destinations, and locators. Jobs without the contract skip this table check.
The check verifies transcription completeness.

The optional `target_physical_properties.estimates_display` uses
`target-epi-property-rows-v1` in
`report-facts/research-sections/target_physical_properties.json`. Include each
declared target once in the four-column MP, normal BP, and 25 °C vapor-pressure
table. Include the supplied verification statements with that table. They
record the scope of the reviewed measurements and the Windows implementation
comparison. The checker reconstructs the display from the pinned facts,
accepts equivalent numeric notation, and checks each row and statement.
Jobs without the display skip this check. See [Pi correction](pi-harness.md).

When the research pack supplies `interpretation_scope`, the assembler includes
it in the aggregate and the declared research sections. Reread its advisory
three-column table before the closing assessment. The table can help summarize
what the cited evidence establishes and what remains to verify. The closing
assessment still follows its existing layout contract.

Source entries give a job-relative path, SHA-256, and JSON Pointers or physical
line locators. The index is a compact projection of existing evidence. Use the
linked files and the full research records for scientific interpretation.

When the manifest declares this section with a model list, the checker verifies
its fingerprint and requires a clickable HTTP(S) link to each exact repository
URL. Link labels may vary. Missing destinations appear in
`missing_model_repository_links`.

## Transcribed table cells

The prepared `required_model_results` rows retain their original candidate fields
and add five `table_cells` per model. These are deterministic transcriptions of
the saved numbers, slots, SMILES, and locators, with inline-code delimiters around
chemical strings.

The preparer writes `report-facts/literature-table-source.md` from the same
crosswalk records used by the checker. Its five-column table supplies the step,
primary hyperlink followed by its locator, declared conditions, and any
contracted outcome. Copy the step, source and conditions from the table.
Author the blank third cell in Korean using the full JSON `match` field and
preserve its caveats. Both the table and
`report-facts/research-sections/literature_crosswalk.json` are hash-verified
required reads. A `literal-conditions-v1` record includes the declared solvent
when listed separately. The conditions comparison permits whitespace changes.

When a row declares `outcome_cell_contract: literal-outcomes-v1`, copy its
fifth cell verbatim. The checker compares it with the declared `outcome_cell`
for that exact step, locator and URL, using the same whitespace comparison as
for conditions. The cell preserves measurement labels, values, operators,
and what was measured. For rows without this contract, the prepared fifth
cell is blank and the writer authors it from the JSON outcome evidence.

The `literature-whitespace-display-v1` contract preserves the raw `locator`,
`source_cell`, and `conditions_cell`. Exact-match overrides add spacing to
reviewed source strings and leave other values verbatim. The Markdown table
uses `source_cell_display` and `conditions_cell_display`. The checker first
verifies that the display fields preserve all non-whitespace characters and
the exact source link, then checks the report against the declared display
locator and conditions using its existing comparison rules.

For a matched literature row with a declared `ee` or `product_ee`, the checker
also compares explicitly labeled numeric ee claims in the outcome cell with
that source value, preserving inequality semantics. Declared unreported ee
does not permit a numeric claim. Yield and purity percentages are separate.
This bounded check does not establish completeness or validate surrounding
prose; scientific review is still required.

The checker also requires the exact condition-output paths listed in the
declared `required_method_sources.condition_artifacts` index to appear in
the report. This binds the table's target-local row locators to their files;
it does not validate explanatory prose or require unrelated internal paths.

When `harness_comparison` declares `harness-comparison-three-column-v1`, copy
`table_rows` under `항목 | OpenCode | Pi` and `coverage_rows[].table_cells` under
`커버리지 항목 | OpenCode | Pi`. The checker requires each declared row once and
checks both harness counts against the declared denominator. The data cells
support transcription checks. Solar writes the interpretation and limitations.
