# Run a fresh Solar report job

Use a fresh single-target, combined, or diagnostic bundle from the
[job preparers](solar-job.md). Run these commands from the project checkout.

## Project Python setup

Use a separate project environment such as Python 3.12. Keep the inference
environments and their existing pins for their respective model runners.
Install `python-docx` and `pypdf` in the project environment for the report
checker and exporter.

```powershell
py -3.12 -m venv .venv-report
$ProjectPython = Resolve-Path .venv-report/Scripts/python.exe
& $ProjectPython -m pip install python-docx pypdf
```

When preparing a job from a new input, also install RDKit for structure
validation and Pillow for rendering in the same project environment.
`render_context.py` imports both packages, including for a diagnostic job
with an empty figure inventory. Prepared jobs and the saved-evidence replay
already have their figure inventories.

```powershell
& $ProjectPython -m pip install rdkit Pillow
```

## OpenCode writer

Supply an installed native OpenCode **2.0.18** executable and your own
authorized Upstage Solar Pro 4 connection. The runner checks the executable
version and accepts the exact version output `opencode v2.0.18` or `2.0.18`.
It does not install OpenCode, inspect or copy credentials, or
write global configuration. OpenCode itself uses its configured connection.
The job-local V2 model body sets `temperature: 0.2`, recorded as
`requested_temperature` in the run protocol. The built-in High variant
inherits that value. This setting uses the
[2.0.18 model body schema](https://github.com/anomalyco/opencode/blob/cd9a14a6b688d4021bee381dfd39d2cef9c0f862/packages/schema/src/config/provider.ts)
and preserves the existing provider registration. It is a requested setting,
not an independent capture of the final HTTP request or a quality guarantee.
Local generation verifies exact authorship separately from public excerpt
privacy. The generation record leaves scientific review pending and marks
`publication_review_required: true`. It does not authorize publishing the
report or private session logs. Use the separate public excerpt review and
the final report review before publication.

The OpenCode writing prompt also directs the author to read one manifest-declared
`references/draft-review.md` after the first passing check, review the current root
draft against the declared evidence, and run a fresh final check. This is an
instruction, not an attestation that every review read occurred. Inspect the
saved session when reporting review coverage; a generation manifest alone does
not prove that sequence or scientific correctness.

Use optional `--review-draft` to request that review in a distinct continuation
turn after the runner independently verifies the draft's first format pass,
normal stop, exact authorship and unchanged inputs. The option requires a
manifest-declared review guide. It sends one fixed review prompt to the same
session, model, variant and agent, retains each attempt's report and transcript,
and checks the resulting report again. It shares the total writer deadline with
any `--correction-attempts` retries. The defaults are unchanged.

The generation record's `same_session_review.status: completed_turn` attests the
verified continuation turn, not the guide's complete read order or scientific
acceptance. Those remain separate review questions. The option starts with a
fresh job; it does not accept an arbitrary historical session for resumption.
Native OpenCode may insert one `agent-switched` event before the continuation's
user message even when both agents are `synthesis-writer`. The verifier accepts
only that exact no-op selection shape with a new valid ID and ordered timestamp;
the complete preceding history and exact user prompt still have to match. A real
agent change or repeated selection record is rejected.

Fresh job preparation excludes the maintainer-only `reproduction-status.md`,
which contains earlier draft outcomes and review findings. It remains in the
repository for operators, not in the writer's declared input bundle. A skill
that directly requires that file is rejected during preparation.
Run without `OPENCODE_CONFIG`, `OPENCODE_CONFIG_DIR`, or
`OPENCODE_CONFIG_CONTENT` overrides. Allow the actual model call and any
associated charges before running the live command.

```powershell
$OpenCode = Resolve-Path 'path/to/opencode.exe'
& $ProjectPython -B scripts/run_solar_writer.py --job runs/target-solar-job --out runs/target-solar-run --opencode $OpenCode --variant default
```

Choose `high` for the OpenCode `upstage/solar-pro4#high` variant. Omit
`--opencode` and pass `--prepare-only` to inspect a runtime without making
any model calls. Use a new output directory for each attempt, including
the live attempt after offline inspection. The runner refuses an existing
output directory, a source report, or an existing job or inherited project
configuration. It verifies the root manifest and copies only its declared
inputs to the new run's `job/` directory. The source bundle stays intact.

Optional `--correction-attempts 1` or `2` lets the writer continue its exact
new session after a recognized citation-format failure (`coded_link_lines`). The default is
`0`. Each continuation keeps the same job, model and permissions; it is not
a command to resume an arbitrary historical session. All attempt subprocesses
share the writer time budget and retain their evidence. Timeout cleanup may
take additional bounded time to stop the owned process tree. Input, runtime,
model, session or authorship failures and unrecognized reported checker failures
do not authorize a continuation. The checker reports its first failure, so a
recognized formatting error does not establish that later checks or scientific
claims are valid. The final report still needs full-session byte replay, a fresh
check and separate scientific review. More attempts do not establish accuracy.

For [enriched examples](enriched-examples.md), assemble the source job with
`--section-format pretty`. Both offline preparation and live startup reject
any manifest-declared research section with a line of 2,000 or more UTF-16
code units before creating the run directory. Other job inputs are outside
this check.

The runtime supplies the no-argument `verify_inputs.py` and
`check_report.py` wrappers that the skill expects. Required target and
step images come from each figure manifest. When the root manifest declares
`report-facts/research-facts.json`, the runner verifies its hash and requires
every job-relative `additional_analysis_figures[].image` in that index.
Each image must also be a declared job input. Use repeated
`--required-image JOB_RELATIVE_PATH` for any other reviewed declared figure.
Diagnostic jobs require no images and reject image placements. The
checker validates the exact required paths, so duplicate placements cannot
replace a missing figure. Preparation copies the current checker, exporter,
and their project dependencies into the run's `checker/` directory. The
wrappers call that snapshot. The protocol records its hashes, and the runner
rejects changes to the staged copy.

With `--check-pdf`, each successful format check also renders a temporary
PDF through desktop Word on Windows and enforces the 20-page limit. Without
that switch the wrapper reports `FORMAT PASS`, and layout review remains
pending. Word automation also gates final PDF export. DOCX-only export does
not require Word.

The runner uses a standalone OpenCode session, permits only the declared
writing inputs and checker commands, and restricts report writes to
`report.md`. The runner stops only its launched process tree on timeout or
interruption. The OpenCode permissions describe the expected tool scope.
They do not establish operating-system isolation or unrecorded activity.

Keep the run directory private. It contains event and error logs, the
raw session export, and the original Markdown snapshot. A successful
`generation.json` requires matching session and job identities, the
requested model and variant on every assistant message, the completed
bundled skill invocation, byte-exact replay, unchanged input hashes, and
the independent report check. The launcher verifies input bytes before
and after the writer run. The generation record does not attest to when
the writer itself called the verification wrapper. If a check fails, inspect
the retained artifacts and restart in a new directory. Scientific review
remains pending.

Export using the Markdown inside `job/` so that relative images resolve.
The generation manifest binds every embedded image to its verified input
hash. Export rejects an image whose bytes have changed.

```powershell
& $ProjectPython -B scripts/export_report.py --markdown runs/target-solar-run/job/report.md --output runs/target-solar-run/report.docx --generation-manifest runs/target-solar-run/generation.json --pdf runs/target-solar-run/report.pdf
```

Omit `--pdf` for DOCX-only output. Review the exported figures, tables,
page count, and scientific claims separately. [Report export](report-export.md)

## Verified diagnostic smoke test

On the existing Windows host, the public runner completed a standalone
OpenCode 2.0.18 run using Solar Pro 4 High for the invalid explicit SMILES
`C(`. It verified 39 declared inputs, a completed skill invocation and 12
assistant messages, and replayed the saved Markdown byte for byte. The
diagnostic reported the invalid input and left prediction stages unrun.
The final checker and DOCX/PDF export passed. The PDF has two pages and
zero images. This result covers the diagnostic path on that host.
