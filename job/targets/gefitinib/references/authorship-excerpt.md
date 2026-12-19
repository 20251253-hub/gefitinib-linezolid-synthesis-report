# Solar Pro 4 authorship excerpt

`scripts/export_authorship_excerpt.py` derives a shareable JSON excerpt from a
local OpenCode 2.0.18 session export and the exact UTF-8 Markdown to verify.
It checks each assistant message for the exact `upstage/solar-pro4` model
metadata with variant `default` or `high`. It preserves the recorded variant
on each message and rejects mixed variants within a run, unexpected model
fields, and any other model or provider. A completed `synthesis-report`
skill call must precede the first report write.

Local generation uses `verify_authorship` from this module for the same strict
replay and identity checks. Its result contains only allowlisted hashes and
metadata, not authored text or edit payloads. A valid private replay is not
publication clearance: the public `export_excerpt` entry point and CLI still
scan every retained authored mutation for private paths. The writer marks
publication review required even when private verification succeeds.

From `project/`, pass the exact report file targeted by the tool actions.

```text
python -B scripts/export_authorship_excerpt.py --session <session-export.json> --report <report.md> --out <new-excerpt.json>
```

If `--report` points to a separate snapshot, also set `--authored-report` to the
original tool target. That argument selects the exact path from the session.
The verifier reads the Markdown bytes from `--report`. Supply paths on the
same filesystem and platform as the saved tool paths. The output directory
must exist, and the exporter refuses to overwrite an existing excerpt.

A literal relative tool target `report.md` is resolved only against the saved
session's absolute `info.location.directory`, which must match the supplied
authored report's parent. Missing or foreign session directories, traversal
and drive-relative targets are rejected; the caller's working directory is
not a fallback.

The excerpt carries SHA-256 digests of the original session export and verified
Markdown, raw assistant model fields and timestamps, successful skill status,
and successful report writes and edits in recorded order. Each retained tool
path becomes `report.md`. The report write content and both edit strings
remain exact. User messages, assistant chat text, recognized High reasoning
parts, session IDs, read payloads, tool results, and unrelated tool actions
stay private. Unknown reasoning-part schemas fail closed.

For replay, each write replaces the current text. An edit with
`replaceAll: true` replaces every non-overlapping exact occurrence of the old
string with the new string and requires at least one literal match. The
excerpt preserves the boolean flag when present. With the flag omitted or
false, a literal edit requires a unique match. A non-global whitespace edit
can replace the sole window of equally trimmed lines when the result agrees
with the recorded single-hunk tool patch.

Overlapping report actions are accepted only for batches of literal global
edits or unique literal ordinary edits in the same assistant message whose
start and completion timestamps both strictly increase in the stored order.
Every edit in such a batch, including its first edit, must agree with its
recorded patch, which may have multiple hunks. Cross-message overlap, mixed
match types and missing or conflicting patches fail. The excerpt retains the
authored strings and timestamps and omits the tool patches.

The final UTF-8 bytes must equal the supplied Markdown byte for byte. Unknown
action shapes, non-boolean `replaceAll` values, global edits without an exact
literal match, ambiguous single edits and byte mismatches fail without an
excerpt.

The exporter flags common absolute path forms inside every retained authored
string, including intermediate versions. It preserves all authored prose
verbatim. Publication review still needs to check the retained prose for
private material and paths written in unusual forms. The scan recognizes
the verified inline JSON locators, including bounded rank-one candidate
locators and specific source-citation field pointers, the numeric candidate
locator with an ellipsis, numeric ratios, three exact `targets/<target>` or
`targets/<slug>` raw-output placeholders, and one observed hyphenated Korean
chemistry phrase. A Markdown destination with one leading `../` is accepted
only for supported reference and linked-analysis path forms whose counterpart
is declared in the authored report's job manifest and matches its size and
SHA-256. These exceptions affect the privacy check only. The excerpt
preserves each authored string verbatim.

The excerpt is a derived record of local model metadata and byte-exact replay.
The digests support comparison with the private originals. They provide no
signed transcript or server identity attestation.
