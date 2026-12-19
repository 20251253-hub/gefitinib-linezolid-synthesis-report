# Report export

Run these commands from the project root. The exporter uses the installed
python-docx and pypdf packages. PDF export also needs Microsoft Word on Windows.
Use new output filenames in existing directories.

## Export supplied Markdown

```powershell
python scripts/export_report.py --markdown path/to/report.md --output path/to/report.docx --generation-manifest path/to/generation.json --pdf path/to/report.pdf
python scripts/export_report.py --markdown path/to/fixture.md --output path/to/draft.docx --draft
```

Choose exactly one of `--generation-manifest` and `--draft`. Drafts carry a
repeating bilingual draft label on every page. With `--pdf`, the exporter
asks Word to render the DOCX, counts the PDF pages with pypdf, and publishes
the PDF only if it contains 1 to 20 pages. The DOCX remains available for
inspection if the PDF stage fails.

Use UTF-8 Markdown. The exporter preserves the supplied text, links, table
cells, and figure order. It generates layout and page numbering.

- Use ATX headings (`#` through `######`), blank-line-separated paragraphs,
  `**bold**`, and inline HTTP(S) links such as
  `[Reference](https://example.org/)`. Wrapped paragraph lines join with a
  single space. Escape literal Markdown punctuation with a backslash when it
  would otherwise be interpreted as markup.
- Use a single backtick on each side of a nonempty inline literal on one
  source line, such as `[Cu]I`. The exporter uses a monospace run and preserves
  the enclosed text verbatim, including backslashes and brackets. The same
  syntax works next to links and in table cells.
- Use flat, unindented list items with one source line per item. Bullet
  markers can be `-`, `+`, or `*`. Numbered markers can end in `.` or `)`.
  Word displays the authored markers and numbers, including repeats and
  gaps. Separate a list from following prose with a blank line.
- Use pipe tables with a header and a separator row. Each column needs at
  least three hyphens in the separator. Optional colons set alignment, and
  `\|` represents a literal pipe in ordinary cell text. A pipe inside a
  backtick span is literal. Keep table rows contiguous and leave a blank
  line after a table before the next block. Header rows repeat and table rows
  use Word's no-split setting. Keep each row shorter than a page.
- Put each image on its own line, for example `![Structure](figures/route.png)`.
  Use a local PNG or JPEG and resolve relative paths from the Markdown
  directory. Wrap paths containing spaces in angle brackets, as in
  `![Structure](<figures/route 1.png>)`. The image description is stored as alt
  text. Put any visible caption in a separate paragraph. Missing images cause
  export failure.
- Nested lists, wrapped list items, code fences, multiline code spans,
  multiple-backtick delimiters, math markup, raw HTML, reference links,
  Markdown hard line breaks, and malformed tables are outside this subset.
  Export stops on detected unsupported syntax. Supply equations or formulas
  as plain Unicode text or as a local figure.

## Generation manifest

For enriched jobs declaring `literature_crosswalk.json` in `research_sections`,
the checker also verifies its pinned bytes and each literature row's step,
locator, and primary URL. Use the skill's five-column table with
`단계 | 원문·위치 | 기질 관계 | 조건 | 결과·측정 범위` and a source cell
`[원문](URL) locator`. A different nonempty descriptive link label is also
accepted; the binding is the step, URL, and locator outside the link.
Keep bracketed patent locators outside the hyperlink
label. Each declared record must appear once; shared URLs do not merge different
examples. This checks transcription and citation placement, not chemical
interpretation. Jobs without this declaration retain their normal checks.

The public writer workflows issue manifests after verified runs. OpenCode
uses `solar-writer-generation-v1` and Pi uses `pi-writer-generation-v1`.
[OpenCode writer](solar-writer.md) · [Pi harness](pi-harness.md)

Final-mode export requires a JSON object with the following fields.

| Field | Required value |
| --- | --- |
| `model` | `solar-pro-4`, `solar-pro4`, `solar-pro-4-260806`, or `solar-pro4-260806`, optionally prefixed with `upstage/`. |
| `markdown_sha256` | SHA-256 of the exact Markdown bytes, including line endings. |
| `transcript_path` | Local path to a separate, nonempty raw generation transcript. Relative paths resolve from the manifest directory. |
| `transcript_sha256` | SHA-256 of the exact transcript bytes. |
| `image_sha256` | Required for both writer schemas. Maps every Markdown image destination to its declared SHA-256, or an empty object for a report with no images. |

Digests are 64 hexadecimal characters. Additional run metadata may be
included. The exporter checks the supplied manifest's model identifier,
files, and byte hashes. Independent review of the raw run is required to
establish which model generated the Markdown and whether its scientific
claims are supported. Keep credentials out of shared transcripts.
[Upstage model card](https://console.upstage.ai/docs/models/solar-pro-4)

For image-bound manifests, export checks the exact report-relative image
inventory and hashes the bytes it embeds. Older manifests without image
hashes still check the Markdown and transcript.

For a Pi manifest, export also checks the native identity (`harness=pi`,
`model=solar-pro4`, `provider=upstage-direct`, `api=openai-completions`)
and the recorded `thinking` value (`off` or `high`). Place the manifest
at the Pi run root and use `job/report.md` as the Markdown input. The
stored transcript path identifies the session JSONL under `sessions/`.
The `events_sha256` and `job_manifest_sha256` fields bind
`evidence/events.jsonl` and `job/job-manifest.json` in that same run.
The Pi runner checks byte-exact replay and report format before issuing
the manifest. Export rechecks the bound files and image bytes.

## Word PDF and layout verification

The converter opens the DOCX read-only in a separately created Word COM
instance, disables macros for that instance, and closes its document and
instance without saving. To render a DOCX directly for inspection, run the
PowerShell converter. Use the Python `--pdf` flow for the page-count gate.

```powershell
powershell.exe -NoProfile -NonInteractive -STA -File scripts/export_pdf.ps1 -Docx path/to/report.docx -Pdf path/to/report.pdf
```

DOCX layout uses portrait A4, Malgun Gothic for Korean text, and Word page
number fields. After exporting, review the rendered PDF for readable Korean
text, the intended figures and stereochemistry labels, complete table rows,
and working source links.

## Readability checks

The Markdown checker defaults to at most six columns per table for portrait A4 output. Keep Parrot and ASKCOS in separate tables, combine Celsius/Kelvin in one cell, and put repeated status explanations in prose rather than dropping results. A custom checker invocation may set `--max-table-columns`, but the standard report-writing workflow uses six. Use clickable `[source title](https://...)` citations, not URLs inside backticks. Table header paragraphs are kept with the following row during DOCX layout.
