# Recorded Solar job access audit

Audit a local OpenCode 2.0.18 session export against the prepared job it
records as its working directory.

```text
python -B scripts/audit_solar_access.py --session "<session-export.json>" --job "<prepared-job>"
```

The command emits JSON to standard output. Exit code 0 means
`within_recorded_scope`. Exit code 2 means `requires_review` and includes
findings. Exit code 1 means the session or guarded job manifest could not
be read. The tool never runs an audited command or writes job files.

The audit links the SHA-256 hashes of the exact session and root manifest
bytes. It checks recorded Solar Pro 4 model metadata with a single
`default` or `high` variant and a completed
`synthesis-report` invocation at the declared skill location. It counts
completed calls and failed attempts separately. A completed shell call
with a nonzero command exit still counts as an invocation. A failed tool
call remains an attempt even if its requested path was outside the job.
Unknown tools, unsupported input schemas, and uncertain scope require
review. Recognized High reasoning parts are excluded from the audit.

Direct reads and file searches may target declared inputs, the root
manifest, the current report, and recognized root checker helpers.
Writes and edits may target only the root report. Standard prior report,
session and review names and direct `raw/merge-input` access are flagged.
Generic review and provenance filenames can also require review because
their names alone do not establish their origin. A directory listing
finding describes possible exposure of an entry name.

A directory must be within the guarded job root. Simple nonrecursive
globs and directory listings are checked against the current immediate
inventory. Recursive globs, directory-wide grep, and other patterns with
unproven reach require review. The audit flags when such a scope may
include a declared ancestor merge snapshot. It does not infer actual
matches or file reads from a recursive request alone.

The shell allowlist matches `python -B verify_inputs.py` and
`python -B check_report.py` from the job root. It also accepts their
equivalent absolute script paths, optionally double-quoted. Arguments,
shell operators, other commands, and alternate working directories fall
outside the allowlist. A verifier may hash an ancestor snapshot as a
declared input. That invocation does not establish that its contents
were returned to the model.

Output contains hashes, counters, fixed reason codes, and one-based
message and part indexes. It omits private paths, tool inputs, read
results, queries, commands, and error text. The scope is the recorded
tool calls evaluated against the supplied job and current filesystem.
The export cannot establish unrecorded activity, historical symlink
state, subprocess file access, or whether prior prose was copied into a
declared file. The hashes identify audit inputs and do not attest to
content isolation or server identity.
