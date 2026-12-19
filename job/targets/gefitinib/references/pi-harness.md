# Replay a prepared report job with Pi

The Pi comparison uses the canonical skill in a fresh [prepared Solar job](solar-job.md) and an explicit prompt file. The prepared job can be single-target, combined, or diagnostic. Use a new output path outside the prepared job. Its parent must already exist. The command verifies every declared file and stages a copy of the manifest and its inventory. The original job and prompt stay intact.

## Local prerequisites

- Windows x64, Node.js 24, and the full Pi 1.7.0 Windows x64 release. Verify the ZIP against the publisher checksum and extract it with its companion files. The SHA-256 for the ZIP is `e98bb945fb7f6917a4bea1956759ce9faf07cf6bdd8c42bfef521eccf2276a17`. The CLI pins the extracted `pi.exe` to `f7b0c9ed605d2f38b80c7282f63c8828e43c7c21fb5451050a3ff37288b7aae0`. [Release ZIP](https://github.com/earendil-works/pi/releases/download/v1.7.0/pi-windows-x64.zip) · [Publisher checksums](https://github.com/earendil-works/pi/releases/download/v1.7.0/SHA256SUMS)
- Native OpenCode 2.0.18. Live writing also requires your authorized Upstage API-key connection saved through OpenCode. The CLI locates the existing database from the `db` line of `opencode debug paths` or accepts `--opencode-db FILE`. OpenCode can perform normal SQLite checkpoint or migration writes when it opens that database during a live run.
- A modern report Python such as CPython 3.12, with `python-docx` and `pypdf`, plus desktop Word configured for the current Windows user for live PDF checks. Install and check the report dependencies before assembly, including for saved evidence. [Report Python setup](model-setup.md#보고서용-python-준비) The CLI uses the current Windows profile for the Word checker. Preparation and the offline tests below do not start Word.

## Prepare and run

For a fresh Windows installation, install the x64 release from the [Node.js 24 archive](https://nodejs.org/en/download/archive/v24) and confirm `node --version` reports `v24.x`. Extract the [native OpenCode 2.0.18 Windows ZIP](https://opencode.ai/files/bin/2.0.18/opencode-windows-x64.zip) and confirm that executable reports `2.0.18` with `--version`. Use these pinned versions with this harness; replacing them with a newer release has not been verified.

Under the Windows profile that will run Pi, open that OpenCode executable, use `/connect`, select Upstage, and complete the API-key prompt using your own authorized connection. Use `/models` to confirm `upstage/solar-pro4` is available. The harness uses the saved connection and retains the `solar-pro4` model ID. API access, credits, and usage limits depend on the reproducer's own Upstage organization; this project does not supply credentials or free API access. [Upstage API-key setup](https://console.upstage.ai/docs/getting-started#get-an-api-key) · [Version-pinned OpenCode provider instructions](https://github.com/anomalyco/opencode/blob/cd9a14a6b688d4021bee381dfd39d2cef9c0f862/services/www/src/docs/content/cli/providers.mdx#L6-L27) · [Upstage Chat API](https://console.upstage.ai/api/chat)

From the project checkout, point to your installed executables and fresh prepared input bundle. Set `$ProjectPython` to the executable in your report Python environment. For the saved-evidence example, prepare the Pi bundle with `--section-format compact`. The output parent must exist. [Prepare the Pi example](enriched-examples.md#pi)

```powershell
$Pi = Resolve-Path 'tools/pi-1.7.0/pi.exe'
$OpenCode = Resolve-Path 'tools/opencode/opencode.exe'
$ProjectPython = Resolve-Path '<path-to-project-python.exe>'
$Job = Resolve-Path 'runs/prepared-job'
$Prompt = Resolve-Path 'runs/comparison-prompt.txt'

node harnesses/pi/run.mjs --pi-exe $Pi --opencode-exe $OpenCode --python $ProjectPython --job $Job --prompt $Prompt --out runs/pi-prepare
node harnesses/pi/run.mjs --pi-exe $Pi --opencode-exe $OpenCode --python $ProjectPython --job $Job --prompt $Prompt --out runs/pi-live --run
```

Save your report task as the UTF-8 file passed to `--prompt`. The [enriched recipe](#reproduce-the-enriched-pi-setup) includes a reusable prompt. Include this mapping so the same skill can use Pi’s tools in place of the OpenCode commands it describes.

> Use `verify_report` with action `verify` before writing and action `check` on the finished report. Use `job_read`, `job_glob` and `job_grep` for job inputs, and `job_write` and `job_edit` for the current root `report.md`. Use paths relative to the job root.

The default command stages and verifies inputs without requesting credentials. It runs OpenCode only to check the native version and locate the database when needed. `--run` enables the live model call. Use a new output directory on every attempt. The default Pi thinking setting is `high`. Use `--thinking off` for the run without a requested reasoning effort. Record the setting when comparing runs. Pi sends its own Upstage Chat Completions request, with streaming usage enabled and the `store` field omitted. The harness checks that request profile. The two harnesses can generate different requests from the same task and skill.

Each invocation generates a machine-local reviewed spec and SHA-256 from the staged job, prompt and verifier inputs. A live run uses a fresh Pi agent, XDG and session directory and a separate authenticated loopback OpenCode host. The bridge resolves only the selected Upstage connection and passes the resolved key to the Pi child through its environment. The verifier receives no provider credentials. The tool policy limits file reads to declared inputs and the current report, limits edits to the current report, and offers only the fixed verification and report-check actions. This is a harness-level boundary. The checkout and user account remain trusted.

File tools use job-root-relative paths with forward slashes, such as `task.md`. Absolute read paths remain rejected even when they point inside the job. The error gives a fixed relative-path hint without echoing the submitted path; traversal and undeclared paths remain blocked.

Optionally pass `--temperature 0.2` (a finite number from 0 to 2). The reviewed spec and request evidence bind the explicit value, and the transport rejects a mismatch. Omitting this option leaves temperature unspecified in the request, preserving the existing behavior. Lower temperature is an experiment in output variability, not evidence of better scientific accuracy. Record it alongside thinking level when comparing runs.

Pass `--writer-system` to opt into the packaged [scientific author prompt](../harnesses/pi/scientific-writer-system.md). The reviewed spec binds the exact UTF-8 bytes and SHA-256. Report launch passes an absolute, hash-checked staged file to Pi's `--system-prompt`. The harness verifies the effective prompt before sending and compares the system message in every observed provider request. The saved session and event records correlate the structured system message, approval, and request digests. The six-tool policy, expanded skill, and final checks still apply. Omitting the switch preserves the default Pi preamble. Local request checks establish what the harness observed. They do not establish provider receipt. [Pinned Pi CLI](https://github.com/earendil-works/pi/blob/fb0fe823539f6d04850f6e34748c01f01f212e1f/packages/coding-agent/docs/cli.md#prompt-and-display-options) · [Pinned Pi extension hooks](https://github.com/earendil-works/pi/blob/fb0fe823539f6d04850f6e34748c01f01f212e1f/packages/coding-agent/docs/extensions.md#before_agent_start)

Pass `--correct-markdown` to opt in through a fresh reviewed spec. The policy allows up to two fixed revision messages in the same session for recognized Markdown failures and declared table or source transcription mismatches. It includes the verifier-confirmed measured-property and current-yield row diagnostics and the missing pre-synthesis check in the closing table. Read the current draft and declared inputs as needed, correct the indicated rows or formatting, and rerun the checker.

The bounded policy also accepts the typed malformed-table-row diagnostic when the verifier reproduces the same error on the same line. For a job with a declared [target EPI display](enriched-examples.md#required-methods-and-sources), the verifier recomputes the row and verification-statement issues from pinned inputs before forwarding them for correction.

For an enriched job that declares `yield_input_distinction.order_probe_display`, the same bounded policy also permits correction of missing, duplicated, or mismatched original/reversed yield rows. The verifier recomputes those issues from the pinned facts and current draft. A forged or mixed diagnostic cannot authorize this correction. Older jobs without this optional display retain their existing checks.

Eligibility requires the expected diagnostic shape. Aborts, provider or Word failures, and input integrity failures remain ineligible, and a later pass does not clear an unsafe failure. The 30-minute native timeout, final independent check, and exact replay still apply. When requested, same-session draft review and its passing recheck remain required. Scientific approval is separate. The session and event records bind each correction to its failed check and replayed draft hash. Previously reviewed Markdown-only specs retain their original scope. [Pi 1.7.0 extension lifecycle](https://github.com/earendil-works/pi/blob/fb0fe823539f6d04850f6e34748c01f01f212e1f/packages/coding-agent/docs/extensions.md#agent_start--agent_end--agent_settled)

Pass `--review-draft references/draft-review.md` for a single-target job, or
`--review-draft targets/gefitinib/references/draft-review.md` for a combined
job with that declared reference. The reviewed spec binds the selected
job-relative path and its manifest SHA-256. After a normal stop and a passing
check on the current bytes, Pi receives the declared instruction once in the
same session. Read the entire starting draft through `job_read` before
editing or rechecking. Revision may keep the draft as written by completing
the read and passing the recheck. The existing correction option can run
before draft review. The evidence
correlates the review turn, starting hash, paginated reads and final check
with the exact byte replay. This verifies delivery and execution. Scientific
review remains separate. Omitting the flag preserves the default behavior.

Add `--review-reminder` with `--review-draft` to authorize one fixed reminder
if the writer stops normally during review with unread draft pages or without
a current passing check. The reminder continues the same review and cursor.
A failed check on the current draft, changed inputs, provider failure or
abort cannot trigger it. The original 30-minute deadline, exact replay and
independent check still apply. Without this opt-in there is no reminder.

## Reproduce the enriched Pi setup

Run this recipe from the source checkout root after setting the executable
paths for your installation. Configure your authorized Upstage connection in
OpenCode under your own account. The compact job reuses saved route, condition,
yield, and research evidence. The live command makes a new Solar writing
request using the recorded settings. Expect the wording to vary between runs.
Fresh prediction runs follow the [model pipeline](pipeline.md).

```powershell
$Pi = (Resolve-Path '<path-to-pi.exe>').Path
$OpenCode = (Resolve-Path '<path-to-native-opencode.exe>').Path
$ProjectPython = (Resolve-Path '<path-to-report-python.exe>').Path

$RunRoot = Join-Path (Get-Location).Path ("runs/enriched-pi-" + [guid]::NewGuid().ToString("N"))
[IO.Directory]::CreateDirectory($RunRoot) | Out-Null
$Job = Join-Path $RunRoot 'job'
$Prompt = Join-Path $RunRoot 'prompt.txt'
$Output = Join-Path $RunRoot 'writer'

& $ProjectPython -B scripts/prepare_enriched_examples.py --section-format compact --out $Job
if ($LASTEXITCODE -ne 0) { throw 'Enriched job preparation failed.' }
& $ProjectPython -B scripts/verify_solar_inputs.py --job $Job
if ($LASTEXITCODE -ne 0) { throw 'Prepared job verification failed.' }

$Instructions = @'
준비된 task.md와 synthesis-report 스킬에 따라 한국어 보고서를 작성한다.
작성 전에 verify_report의 verify 작업을 실행한다. job_read, job_glob, job_grep으로 선언된 입력만 읽고, 잘린 읽기는 next의 offset과 column을 따라 끝까지 이어서 읽는다. 경로는 작업 루트 기준 상대경로를 사용한다.
job_write와 job_edit로 현재 작업 루트의 report.md만 작성하거나 수정한다. 이전 실행의 보고서, 세션, 검토 기록은 사용하지 않는다.
마지막 수정 뒤 verify_report의 check 작업을 실행한다. 같은 세션의 초안 검토 지시를 받으면 현재 초안과 선언된 근거를 대조한 뒤 다시 검사한다.
'@
[IO.File]::WriteAllText($Prompt, $Instructions, [Text.UTF8Encoding]::new($false))

node harnesses/pi/run.mjs --pi-exe $Pi --opencode-exe $OpenCode --python $ProjectPython `
  --job $Job --prompt $Prompt --out $Output --thinking high --temperature 0.2 `
  --writer-system --correct-markdown --review-draft targets/gefitinib/references/draft-review.md `
  --review-reminder --review-evidence --run
```

For offline preparation, keep the documented `--review-evidence` options and remove `--run`. Use a new output path. To avoid consulting the existing OpenCode database path, create a disposable regular file under the run root and pass it explicitly:

```powershell
$OfflineDb = Join-Path $RunRoot 'offline-placeholder.db'
[IO.File]::WriteAllText($OfflineDb, 'prepare-only')
node harnesses/pi/run.mjs --pi-exe $Pi --opencode-exe $OpenCode --python $ProjectPython `
  --job $Job --prompt $Prompt --out (Join-Path $RunRoot 'writer-prepare') --thinking high --temperature 0.2 `
  --writer-system --correct-markdown --review-draft targets/gefitinib/references/draft-review.md `
  --review-reminder --review-evidence --opencode-db $OfflineDb
```

The placeholder is only for prepare-only; a live run requires the actual configured database. A successful prepare-only run reports `mode: "prepare-only"` and stages a reviewed spec without a report or generation record.

After successful live generation, use the reported run directory for [verified report export](#export-a-verified-pi-report).

## Required reading for enriched jobs

When the pinned root manifest declares `research_sections`, the tool policy requires a successful `verify_report` verify action before report creation. For `research-sections-v2`, it requires contiguous `job_read` delivery of declared research sections, root task and structure features when present. Legacy enriched jobs also require the root manifest and target writer indexes. Both versions verify all manifest-pinned inputs. Follow each returned `next.offset` and `next.column` until `next` is null. Search hits, reading only the final page, and reading the duplicate aggregate do not complete these required reads.

An attempted write or final check before completion fails without changing the report and returns the next missing read cursors. Verification results include reading coverage counts and up to five pending paths with continuation cursors. If required reading blocks initial creation, finish reading, then retry `job_write` with the full text before using edit or check. Missing-report errors state this recovery step explicitly. These counts establish delivered tool output, not comprehension, scientific accuracy, or inclusion in the report. Scientific review remains mandatory. Jobs without declared research sections retain their existing workflow.

After creating `report.md`, use `job_edit` for revisions. If `oldText` has no exact match, reread the current passage and use a shorter exact span. If it matches more than once, add adjacent text to make it unique. An identical `oldText` and `newText` is rejected before writing; provide a different replacement or check the draft if no revision is needed. Rejected edits leave the draft unchanged, and the fixed errors omit the submitted text.

Copy the prepared `table_cells` for the five-column rank-one condition rows and `source_cell` for each literature citation. For `literal-conditions-v1`, the checker matches `conditions_cell` by step, locator, and URL and permits whitespace changes in the cell. For `harness-comparison-three-column-v1`, it requires every declared summary and coverage row once and verifies both harness counts and their denominators. Solar authors the interpretation. [Enriched examples](enriched-examples.md#transcribed-table-cells)

After the writer exits, the independent verifier checks pinned inputs, report and images directly. Read coverage comes from the writer's actual tool session. For a failed Markdown check, inspect `checker_details` in the tool's `output` JSON, including `literature_crosswalk_issues` and `harness_table_issues` when present. `checker_details_truncated_count` reports entries this verifier shortened or omitted.

For an enriched job, add `--review-evidence` alongside `--review-draft` to enforce the guide's evidence rereads. The reviewed spec pins `enriched-review-evidence-v1`. The root manifest must declare the ten review sections at their exact `report-facts/research-sections/` paths. The contract also includes `interpretation_scope.json` when declared. During review, first finish reading the whole starting draft. Then reread every required evidence section in any order, following both cursor fields to the end of each file. Initial reads, early review reads, and search results cannot fill these cursors. Edits and checks return pending paths and cursors until the rereads finish. With `--review-reminder`, the single completion reminder reports that same pending state. The gate verifies delivery. Scientific review remains separate. Omit `--review-evidence` for diagnostic jobs or to use the historical draft-only gate.

## Evidence

Keep the output directory private. For a live run, the JSON result points to the Pi run directory. That directory retains the job, private session, verifier evidence, redacted event/error logs and report. Its verifier hashes the job inputs and Markdown, checks the exact required target and step images, checks declared additional analysis figures, and enforces the PDF page limit via Word. Jobs with `job_mode: diagnostic_only` require zero image placements. For a validated target without a usable route, the target-only `report` job uses its declared target figure. The checked DOCX and PDF are temporary. Pi proof correlates the recorded model messages, expanded skill and prompt, and request metadata. Scientific review remains separate.

The Word helper opens the exact scratch DOCX with the read-only flag and verifies its window against a new Word PID. It releases child COM references and calls `Quit` only when the owned application's document and Protected View collections are empty. After a successful `Quit`, it waits up to 20 seconds on the pinned process handle. A skipped `Quit` or an expired shutdown wait returns retryable exit `75`. The full Word helper invocation has an 85-second timeout. [Report export and layout verification](report-export.md#word-pdf-and-layout-verification)

With draft review enabled, an actual PDF over 20 pages returns a layout failure bound to the current report, manifest, temporary DOCX and PDF. Revise the Markdown and run a fresh check on the revised bytes. The check must render a PDF within the limit before draft review can start or finish. The layout failure provides no automatic reminder or evidence-read credit.

A successful run also requires byte-exact report replay. The replay links each saved mutation call to its finalized tool result and execution-end event by call ID. It applies the successful root write and unique literal edits in execution-end order. Failed calls count as attempts. The replay must match both the final Markdown bytes and the independent checker's Markdown hash. The run saves the replay counts and hashes in `evidence/report-replay.json`.

To verify a saved Pi run offline, pass its single session JSONL, event JSONL and Markdown file explicitly.

```powershell
node harnesses/pi/verify-report-replay.mjs --session $Session --events $Events --report $Report
```

The standalone command emits byte counts, mutation counts and file hashes,
plus the check identifiers and hashes for any recorded draft review. It exits
nonzero on uncorrelated records or a byte mismatch. It checks consistency of
the supplied local records. Server identity and scientific acceptance require
separate evidence.

For a run that used a reminder or opted in to evidence rereads, add `--reviewed-spec $ReviewedSpec` to the
standalone command. Use the saved `reviewed-spec.json` from the invocation
output. Replay derives the authorized reminder option and draft-review and
job-manifest fingerprints from that spec. The native runner passes those
pins automatically and records the correlated reminder count in its review
proof. For the evidence contract, point `$Report` to `report.md` inside the staged job with its pinned manifest and section files. Replay rehashes those inputs and reconstructs the exact review pages, cursor progress, and order. The proof records `evidenceSha256` and `evidenceFilesRead`.

## Export a verified Pi report

After a successful run, Pi saves a `pi-writer-generation-v1` manifest at the run root. It records Pi's direct Upstage identity and thinking level and binds the Markdown, session JSONL, event JSONL, job manifest, and exact report image bytes. Use the run directory printed by the runner as `$PiRun`.

```powershell
& $ProjectPython -B scripts/export_report.py --markdown "$PiRun/job/report.md" --generation-manifest "$PiRun/generation.json" --output "$PiRun/report.docx" --pdf "$PiRun/report.pdf"
```

Omit `--pdf` for DOCX-only export without Word. Keep the manifest and private evidence in the run directory. The [OpenCode authorship excerpt](authorship-excerpt.md) uses a different transcript format. [Report export](report-export.md)

## Offline checks

```powershell
node --test harnesses/pi/run.test.mjs harnesses/pi/harness.test.mjs harnesses/pi/verify-report-replay.test.mjs harnesses/pi/generation.test.mjs harnesses/pi/correction.test.mjs

$env:PI_WRITER_TEST_PI = [string]$Pi
$env:PI_WRITER_TEST_OPENCODE = [string]$OpenCode
$env:PI_WRITER_TEST_PYTHON = [string]$ProjectPython
node --test harnesses/pi/run.test.mjs harnesses/pi/harness.test.mjs harnesses/pi/verify-report-replay.test.mjs harnesses/pi/generation.test.mjs harnesses/pi/correction.test.mjs

& $ProjectPython -B -m unittest tests.test_pi_word_shutdown tests.test_pi_verifier
```

The second Node command also checks relocated preparation, CRLF handling, the pinned native Pi tool startup, and synthetic request compatibility. The Python tests cover verifier diagnostics and stubbed Word shutdown. Both run offline.

## Software acknowledgment

The installed `pi-agent` skill helped map the extension and JSON event documentation. Runtime behavior is checked against the pinned Pi 1.7.0 documentation and native regressions. Timothy Kassis, Vinayak Agarwal, Yuhuan He, Darshil Patel, and Aubrey M. Brueckner (2026). [Scientific Agent Skills: A Library of Procedural Knowledge for Research Agents](https://doi.org/10.48550/arXiv.2609.00065).
