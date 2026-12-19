import assert from "node:assert/strict";
import { test } from "node:test";
import { correctionMode, correctionPrompt, correctionType, correctableCheck, correctionEvidence } from "./correction.mjs";
import { sha256 } from "./files.mjs";

const formatFailure = { status: "fail", error: "line 22: unsupported inline Markdown near '*'.",
  checker_details: {}, checker_details_truncated_count: 0 };
const failed = { ok: false, exitCode: 1, output: JSON.stringify(formatFailure) };

test("declared table and source transcription checks qualify under the new policy only", () => {
  const diagnostics = [
    ["literature_crosswalk_issues", "Required literature crosswalk rows differ from declared facts."],
    ["condition_row_issues", "Required rank-one condition rows differ from declared facts."],
    ["harness_table_issues", "Required harness comparison rows differ from declared facts."],
    ["missing_condition_artifact_paths", "Required condition artifact paths are missing."],
    ["missing_model_repository_links", "Required model repository links are missing."],
  ];
  const summary = (error, checker_details) => ({
    ...failed, output: JSON.stringify({ status: "fail", error, checker_details }),
  });
  for (const [field, error] of diagnostics) {
    const details = { [field]: ["bounded diagnostic"] };
    assert.equal(correctableCheck(summary(error, details)), true, field);
    assert.equal(correctableCheck(summary(error, details), "bounded-markdown-v1"), false, field);
    assert.equal(correctableCheck(summary(error, { [field]: [] })), false, field);
    assert.equal(correctableCheck(summary("Word COM export failed", details)), false, field);
    assert.equal(correctableCheck(summary("Declared input SHA-256 mismatch", details)), false, field);
  }
  assert.equal(correctableCheck(failed, "bounded-markdown-v1"), true);
});

test("only v2 recognizes the typed indentation and hard-break diagnostic", () => {
  const diagnostic = { ...formatFailure, error: "line 293: unsupported indentation or Markdown hard line break" };
  const coded = { ...diagnostic, checker_code: "markdown_indentation_or_hard_line_break" };
  const summary = (result) => ({ ...failed, output: JSON.stringify(result) });
  assert.equal(correctableCheck(summary(coded)), true);
  assert.equal(correctableCheck(summary(coded), "bounded-markdown-v1"), false);
  assert.equal(correctableCheck(summary(diagnostic)), false);
  assert.equal(correctableCheck(summary({ ...diagnostic, checker_code: "unknown_format" })), false);
  assert.equal(correctableCheck({ ...summary(coded), exitCode: 75 }), false);
  assert.equal(correctableCheck(summary({ status: "fail", error: "Declared input SHA-256 mismatch" })), false);
});

test("only v2 accepts the exact typed verifier malformed-table diagnostic", () => {
  const message = "malformed table row or missing blank line after table";
  const coded = { ...formatFailure, error: `line 292: ${message}`, checker_code: "markdown_malformed_table_row" };
  const summary = (d) => ({ ...failed, output: JSON.stringify(d) });
  assert.equal(correctableCheck(summary(coded)), true);
  assert.equal(evidenceFixture(correctionMode, summary(coded)).proof(), true);
  assert.equal(correctableCheck(summary(coded), "bounded-markdown-v1"), false);
  assert.equal(correctableCheck({ ...summary(coded), exitCode: 75 }), false);
  for (const invalid of [
    { ...coded, checker_code: undefined }, { ...coded, checker_code: "unknown_format" },
    { ...coded, error: `line 0: ${message}` }, { ...coded, error: `line 524289: ${message}` },
    { ...coded, error: `line 292, column 1: ${message}` }, { ...coded, error: coded.error + "\n" },
    { ...coded, error: coded.error + ": supplied data" }, { ...coded, additional: "untrusted" },
    { ...coded, checker_details_truncated_count: 1 }, { ...coded, checker_details_truncated_count: undefined },
    { ...coded, checker_details: { coded_link_lines: [292] } },
    { ...coded, error: "Word COM export failed", checker_details: { coded_link_lines: [292] } },
  ]) assert.equal(correctableCheck(summary(invalid)), false);
  assert.equal(evidenceFixture(correctionMode, summary({ ...coded, checker_code: undefined })).proof(), false);
});

test("declared SDF image repair requires exact verifier shape and current report and input pins", () => {
  const path = "targets/gefitinib/figures/target.sdf";
  const reportSha256 = sha256("draft"), manifestSha256 = sha256("manifest");
  const inputs = [{ path: "job-manifest.json", sha256: manifestSha256 }, { path, sha256: sha256("sdf") }];
  const binding = { inputs, reportSha256 };
  const diagnostic = { status: "fail", error: "Declared SDF files are structure inputs, not images. Use the declared PNG or JPEG images.",
    checker_code: "declared_sdf_as_markdown_image", checker_details: { declared_sdf_image_paths: [path] },
    checker_details_truncated_count: 0, report_sha256: reportSha256, job_manifest_sha256: manifestSha256 };
  const summary = (d = diagnostic) => ({ ...failed, output: JSON.stringify(d) });
  assert.equal(correctableCheck(summary(), correctionMode, binding), true);
  const evidence = evidenceFixture(correctionMode, summary());
  assert.equal(correctionEvidence(evidence.transcript, evidence.events, correctionMode, false, false, inputs).verified, true);
  assert.equal(evidence.proof(), false);
  assert.equal(correctableCheck(summary(), "bounded-markdown-v1", binding), false);
  assert.equal(correctableCheck(summary(), correctionMode), false);
  assert.equal(correctableCheck(summary(), correctionMode, { ...binding, reportSha256: sha256("old") }), false);
  for (const paths of [[path, path], [path, "targets/linezolid/figures/target.sdf"], ["../target.sdf"],
    ["C:/fixture/target.sdf"], ["https://example.invalid/target.sdf"], ["file:///fixture/target.sdf"], ["figures/CON.sdf"]]) {
    assert.equal(correctableCheck(summary({ ...diagnostic, checker_details: { declared_sdf_image_paths: paths } }),
      correctionMode, { ...binding, inputs: [...inputs, ...paths.filter((p) => p !== path && !p.startsWith("targets/"))
        .map((p) => ({ path: p, sha256: sha256("sdf") }))] }), false);
  }
  for (const forged of [
    { ...diagnostic, checker_code: undefined, checker_details: { ...diagnostic.checker_details, coded_link_lines: [1] } },
    { ...diagnostic, error: "Use a job-relative PNG or JPEG path" },
    { ...diagnostic, job_manifest_sha256: sha256("wrong manifest") },
    { ...diagnostic, checker_details_truncated_count: 1 }, { ...diagnostic, extra: true },
  ]) assert.equal(correctableCheck(summary(forged), correctionMode, binding), false);
});

test("only v2 recognizes the fixed condition layout diagnostic with bounded line numbers", () => {
  const error = "Remove standalone lists from the condition section on the listed lines. "
    + "Keep both candidate tables and the capability table. Use concise prose where interpretation is needed.";
  const summary = (lines, message = error) => ({ ...failed, output: JSON.stringify({
    status: "fail", error: message, checker_details: { condition_section_list_lines: lines },
  }) });
  assert.equal(correctableCheck(summary([128, 140])), true);
  assert.equal(correctableCheck(summary([128]), "bounded-markdown-v1"), false);
  for (const lines of [[], ["128"], [true], [1.5], [0], [524289], Array(33).fill(128)]) {
    assert.equal(correctableCheck(summary(lines)), false);
  }
  for (const message of [error + " Unexpected data.", "Word COM export failed", "Declared input SHA-256 mismatch"]) {
    assert.equal(correctableCheck(summary([128], message)), false);
  }
});

test("correction eligibility recognizes bounded Markdown failure, excludes infrastructure and science", () => {
  assert.equal(correctableCheck(failed), true);
  for (const summary of [
    { ...failed, ok: true }, { ...failed, exitCode: null }, { ...failed, exitCode: 75 },
    { ...failed, output: "not structured" }, { ...failed, output: JSON.stringify({ status: "fail", error: "Word COM export failed" }) },
    { ...failed, output: JSON.stringify({ ...formatFailure, error: "Condition facts fingerprint mismatch" }) },
    { ...failed, output: JSON.stringify({ ...formatFailure, error: "invalid ee", checker_details: { invalid_ee_lines: [2] } }) },
  ]) assert.equal(correctableCheck(summary), false);
});

test("tables-only layout is a separate v2 diagnostic with an exact summary and line array", () => {
  const error = "Keep the two rank-one tables followed by one capability table in the condition section. "
    + "Cite raw artifacts in Methods. Follow the declared layout for interpretation and avoid repeating candidate or capability information.";
  const historical = "Keep the two rank-one tables followed by one capability table in the condition section. "
    + "Move raw artifact citations to Methods and source-supported interpretation to Literature.";
  const summary = (message, details) => ({ ...failed, output: JSON.stringify({
    status: "fail", error: message, checker_details: details,
  }) });
  const details = { condition_section_layout_lines: [17, 19] };
  assert.equal(correctableCheck(summary(error, details)), true);
  assert.equal(correctableCheck(summary(error, details), "bounded-markdown-v1"), false);
  assert.equal(correctableCheck(summary(error, { condition_section_list_lines: [17] })), false);
  assert.equal(correctableCheck(summary(error, { condition_section_layout_lines: ["17"] })), false);
  assert.equal(correctableCheck(summary(historical, details)), false);
  assert.equal(correctableCheck(summary(error + " Altered.", details)), false);
  assert.equal(correctableCheck(summary("Word COM export failed", details)), false);
});

test("candidate matrix accepts only its fixed typed diagnostic in v2", () => {
  const error = "Use the declared five-column candidate–precedent table and copy its cells exactly.";
  const issue = { code: "cell_mismatch", line: 9, row: 1, column: 3 };
  const summary = (items, message = error) => ({ ...failed, output: JSON.stringify({
    status: "fail", error: message, checker_details: { candidate_precedent_issues: items },
  }) });
  assert.equal(correctableCheck(summary([issue, { code: "missing_row", row: 2 }])), true);
  assert.equal(correctableCheck(summary([{ code: "missing_table" }])), true);
  assert.equal(correctableCheck(summary([issue]), "bounded-markdown-v1"), false);
  assert.equal(correctableCheck(summary([{ ...issue, token: "untrusted" }])), false);
  assert.equal(correctableCheck(summary([{ code: ["missing_table"] }])), false);
  assert.equal(correctableCheck(summary([{ ...issue, row: true }])), false);
  assert.equal(correctableCheck(summary([{ ...issue, column: 6 }])), false);
  assert.equal(correctableCheck(summary([issue], "Word COM export failed")), false);
});

test("candidate matrix layout accepts only its own bounded diagnostic in v2", () => {
  const error = "Keep the declared candidate comparison matrix as the only content in its own subsection.";
  const issue = { code: "extra_subsection_block", line: 9 };
  const field = "candidate_precedent_layout_issues";
  const summary = (items, name = field, message = error) => ({ ...failed, output: JSON.stringify({
    status: "fail", error: message, checker_details: { [name]: items },
  }) });
  assert.equal(correctableCheck(summary([issue, { code: "missing_subsection", line: 10 }])), true);
  assert.equal(correctableCheck(summary([issue]), "bounded-markdown-v1"), false);
  assert.equal(correctableCheck(summary([issue], "candidate_precedent_issues")), false);
  assert.equal(correctableCheck(summary([issue], field, "Word COM export failed")), false);
  assert.equal(correctableCheck(summary([{ ...issue, code: "duplicate_table" }])), false);
  assert.equal(correctableCheck(summary([{ ...issue, line: true }])), false);
  assert.equal(correctableCheck(summary([{ ...issue, line: 512 * 1024 + 1 }])), false);
  assert.equal(correctableCheck(summary([{ ...issue, text: "untrusted" }])), false);
  assert.equal(correctableCheck(summary(Array(21).fill(issue))), false);
});

test("Literature chapter layout requires a bounded typed v2 diagnostic", () => {
  const error = "Keep the Literature chapter to headings, the declared crosswalk, and the declared candidate comparison matrix.";
  const field = "literature_chapter_layout_issues";
  const issue = { code: "extra_chapter_block", line: 230 };
  const summary = (items, name = field, message = error) => ({ ...failed, output: JSON.stringify({
    status: "fail", error: message, checker_details: { [name]: items },
  }) });
  assert.equal(correctableCheck(summary([issue, { code: "missing_chapter", line: 221 }])), true);
  assert.equal(correctableCheck(summary([issue]), "bounded-markdown-v1"), false);
  assert.equal(correctableCheck(summary([issue], "candidate_precedent_layout_issues")), false);
  assert.equal(correctableCheck(summary([issue], field, "Word COM export failed")), false);
  assert.equal(correctableCheck(summary([{ ...issue, code: "extra_subsection_block" }])), false);
  assert.equal(correctableCheck(summary([{ ...issue, line: false }])), false);
  assert.equal(correctableCheck(summary([{ ...issue, line: 512 * 1024 + 1 }])), false);
  assert.equal(correctableCheck(summary(Array(21).fill(issue))), false);
});

test("physical control rows accept bounded typed v2 correction only", () => {
  const error = "Use each declared physical control row once in the four-column property comparison table. Preserve its values, units and source destination.";
  const issue = { code: "cell_mismatch", row: 2, line: 230, column: 4 };
  const summary = (issues, message = error) => ({ ...failed, output: JSON.stringify({
    status: "fail", error: message, checker_details: { physical_control_row_issues: issues },
  }) });
  assert.equal(correctableCheck(summary([issue, { code: "missing_row", row: 1 }])), true);
  assert.equal(correctableCheck(summary([{ code: "split_table", row: 2, line: 240 }])), true);
  assert.equal(correctableCheck(summary([{ code: "split_table", row: 2 }])), false);
  assert.equal(correctableCheck(summary([issue]), "bounded-markdown-v1"), false);
  assert.equal(correctableCheck(summary([issue], error + " Altered.")), false);
  assert.equal(correctableCheck(summary([{ ...issue, row: 3 }])), false);
  assert.equal(correctableCheck(summary([{ ...issue, column: 5 }])), false);
  assert.equal(correctableCheck(summary([{ ...issue, line: true }])), false);
  assert.equal(correctableCheck(summary([{ ...issue, raw: "untrusted" }])), false);
  assert.equal(correctableCheck(summary(Array(21).fill(issue))), false);
  assert.equal(evidenceFixture(correctionMode, summary([issue])).proof(), true);
});

test("measured property rows accept only the pinned transcription diagnostic shape", () => {
  const error = "Use each declared measured target property row once in the measured property table. "
    + "Copy the first two cells (target and measurement) exactly from the declared display, without translating them. "
    + "Use expected_identity when listed. Preserve each row's value, form, method, conditions and source.";
  const missing = { code: "missing_row", row: 2, expected_identity: { target: "alpha-2", measurement: "DSC \uD53C\uD06C" } };
  const mismatch = { code: "cell_mismatch", line: 23, row: 1, column: 5 };
  const summary = (issues, message = error, additional = {}) => ({ ...failed, output: JSON.stringify({
    status: "fail", error: message, checker_details: { measured_property_row_issues: issues, ...additional },
  }) });
  const valid = summary([missing, mismatch, { code: "missing_row", row: 3 },
    { code: "split_table", row: 4, line: 24 }, { code: "duplicate_row", row: 3, line: 25 }]);
  assert.equal(correctableCheck(valid), true);
  assert.equal(correctableCheck(valid, "bounded-markdown-v1"), false);
  assert.equal(evidenceFixture(correctionMode, valid).proof(), true);
  for (const issue of [{ ...missing, code: "unexpected_row" }, { ...missing, row: true },
    { ...missing, expected_identity: null }, { ...missing, expected_identity: { target: "../alpha", measurement: "MP" } },
    { ...missing, expected_identity: { target: "alpha", measurement: "invented" } },
    { ...missing, expected_identity: { target: "alpha", measurement: "MP", path: "untrusted" } },
    { ...mismatch, expected_identity: missing.expected_identity }, { ...mismatch, column: 2 },
    { ...mismatch, column: 6 }, { ...mismatch, payload: "untrusted" }]) {
    assert.equal(correctableCheck(summary([issue])), false);
  }
  assert.equal(correctableCheck(summary([missing], error + " Altered.")), false);
  assert.equal(correctableCheck(summary([missing], error, { current_yield_row_issues: [missing] })), false);
  assert.equal(correctableCheck(summary([missing], error, { coded_link_lines: [5] })), false);
  assert.equal(correctableCheck(summary(Array(21).fill(missing))), false);
  assert.equal(evidenceFixture(correctionMode, summary([{ ...mismatch, column: 2 }])).proof(), false);
});

test("current yield rows accept only the declared column-specific values in v2", () => {
  const error = "Copy each declared current yield row exactly once. Keep execution, evidence, applicability and validated yield in their own cells.";
  const summary = (issues, message = error, other = {}) => ({ ...failed, output: JSON.stringify({
    status: "fail", error: message, checker_details: { current_yield_row_issues: issues, ...other },
  }) });
  const mismatch = (column, expected) => ({ code: "cell_mismatch", line: 42, row: 1, column, expected });
  const unchanged = [{ code: "missing_row", row: 2 }, { code: "unexpected_row", line: 43 },
    { code: "duplicate_row", line: 44, row: 1 }, { code: "duplicate_table", line: 45 }];
  const valid = summary([...unchanged, mismatch(2, "0.00"), mismatch(3, "부분 완료"),
    mismatch(4, "미지원"), mismatch(5, "적용 범위 밖"), mismatch(6, "부재"), mismatch(6, "-4.10%")]);
  assert.equal(correctableCheck(valid), true);
  assert.equal(correctableCheck(valid, "bounded-markdown-v1"), false);
  assert.equal(evidenceFixture(correctionMode, valid).proof(), true);
  for (const issue of [mismatch(1, "0.00"), mismatch(2, "0.00%"), mismatch(3, "실패"), mismatch(4, "미확인"),
    mismatch(5, "unknown"), mismatch(6, "7.5%"), mismatch(6, "7.50"), mismatch(6, "<secret>"),
    { ...mismatch(2, "0.00"), line: true }, { ...mismatch(2, "0.00"), raw: "untrusted" },
    { code: "split_table", row: 2, line: 45 }, { ...unchanged[0], expected: "미지원" }]) {
    assert.equal(correctableCheck(summary([issue])), false);
  }
  assert.equal(correctableCheck(summary(unchanged, error + " Altered.")), false);
  assert.equal(correctableCheck(summary(unchanged, error, { coded_link_lines: [5] })), false);
  assert.equal(correctableCheck(summary(Array(21).fill(unchanged[0]))), false);
});

test("yield order-probe rows accept only the exact bounded v2 diagnostic", () => {
  const error = "Copy each declared yield order-probe row exactly once from yield_input_distinction.order_probe_display. "
    + "Keep original and reversed percentages in their own columns.";
  const summary = (issues, message = error, mixed = {}) => ({ ...failed, output: JSON.stringify({
    status: "fail", error: message, checker_details: { order_probe_row_issues: issues, ...mixed },
  }) });
  const mismatch = (column, expected) => ({ code: "cell_mismatch", line: 5, row: 1, column, expected });
  const missing = { code: "missing_row", row: 2 };
  const valid = summary([missing, { code: "duplicate_table", line: 2 }, { code: "unexpected_row", line: 4 },
    { code: "duplicate_row", line: 6, row: 1 }, mismatch(2, "0.00"), mismatch(3, "-112.24"),
    mismatch(4, "원순서"), mismatch(4, "역순서")]);
  assert.equal(correctableCheck(valid), true);
  assert.equal(correctableCheck(valid, "bounded-markdown-v1"), false);
  assert.equal(evidenceFixture(correctionMode, valid).proof(), true);
  for (const issue of [mismatch(1, "0.00"), mismatch(2, "0.00%"), mismatch(3, "역순서"),
    mismatch(3, "1.23\n"), mismatch(4, "original"), mismatch(4, "역순서\n"), mismatch(5, "원순서"),
    { ...mismatch(2, "0.00"), line: true }, { ...mismatch(2, "0.00"), raw: "untrusted" },
    { ...missing, expected: "untrusted" }, { code: "unknown", row: 2 }]) {
    const rejected = summary([issue]);
    assert.equal(correctableCheck(rejected), false);
    assert.equal(evidenceFixture(correctionMode, rejected).proof(), false);
  }
  assert.equal(correctableCheck(summary([missing], error + " Altered.")), false);
  assert.equal(correctableCheck(summary([missing], error, { coded_link_lines: [5] })), false);
  assert.equal(correctableCheck(summary([missing], "line 1: Invalid Markdown link URL")), false);
  assert.equal(correctableCheck(summary(Array(21).fill(missing))), false);
});

test("enriched display correction requires exact typed issues and current report and manifest pins", () => {
  const reportSha256 = sha256("draft"), manifestSha256 = sha256("manifest");
  const inputs = [{ path: "job-manifest.json", sha256: manifestSha256 }];
  const binding = { inputs, reportSha256 };
  const issues = [
    { display: "course_sources", code: "cell_mismatch", line: 5, row: 5, column: 3 },
    { display: "current_yield_scope", code: "missing_table" },
    { display: "uspto_control", code: "duplicate_table", line: 7 },
    { display: "drfp_control", code: "missing_row", row: 8 },
    { display: "selectivity_ratio", code: "ratio_mismatch", line: 16, column: 4 },
  ];
  const diagnostic = {
    status: "fail", error: "Use the declared enriched evidence display facts in the assigned tables and selectivity cell.",
    checker_code: "declared_enriched_display", checker_details: { enriched_display_issues: issues },
    checker_details_truncated_count: 0, report_sha256: reportSha256, job_manifest_sha256: manifestSha256,
  };
  const summary = (value = diagnostic) => ({ ...failed, output: JSON.stringify(value) });
  const replay = (value, pins = inputs) => {
    const { transcript, events } = evidenceFixture(correctionMode, summary(value));
    return correctionEvidence(transcript, events, correctionMode, false, false, pins).verified;
  };
  assert.equal(correctableCheck(summary(), correctionMode, binding), true);
  assert.equal(replay(diagnostic), true);
  const roleIssue = { ...issues[0], column: 4 };
  const roleDiagnostic = { ...diagnostic, checker_details: { enriched_display_issues: [roleIssue] } };
  assert.equal(correctableCheck(summary(roleDiagnostic), correctionMode, binding), true);
  assert.equal(replay(roleDiagnostic), true);
  const mixed = { ...roleDiagnostic, checker_details: { ...roleDiagnostic.checker_details, coded_link_lines: [5] } };
  assert.equal(correctableCheck(summary(mixed), correctionMode, binding), false);
  assert.equal(replay(mixed), false);
  assert.equal(correctableCheck(summary(), "bounded-markdown-v1", binding), false);
  assert.equal(correctableCheck(summary(), correctionMode), false);
  assert.equal(correctableCheck(summary(), correctionMode, { ...binding, reportSha256: sha256("old") }), false);
  assert.equal(replay(diagnostic, []), false);
  for (const forged of [
    { ...diagnostic, checker_details_truncated_count: 1 },
    { ...diagnostic, job_manifest_sha256: sha256("other") },
    { ...diagnostic, checker_code: undefined },
    { ...diagnostic, error: "line 1: Invalid Markdown link URL" },
    { ...diagnostic, checker_details: { ...diagnostic.checker_details, coded_link_lines: [5] } },
    { ...diagnostic, checker_details: { coded_link_lines: [5] } },
    { ...diagnostic, extra: "untrusted" },
  ]) {
    assert.equal(correctableCheck(summary(forged), correctionMode, binding), false);
    assert.equal(replay(forged), false);
  }
  for (const issue of [
    { ...issues[0], display: "unknown" }, { ...issues[0], row: 6 }, { ...issues[0], column: 1 },
    { ...roleIssue, column: 5 }, { ...roleIssue, display: "uspto_control" },
    { ...issues[0], display: "drfp_control" }, { ...issues[0], line: 524289 },
    { ...issues[0], expected: "untrusted" }, { ...issues[1], code: "unknown" },
    { ...issues[1], line: 2 }, { ...issues[3], row: false }, { ...issues[4], column: 3 },
    { ...issues[4], row: 1 }, { ...issues[4], display: "course_sources" },
  ]) {
    const forged = { ...diagnostic, checker_details: { enriched_display_issues: [issue] } };
    assert.equal(correctableCheck(summary(forged), correctionMode, binding), false);
    assert.equal(replay(forged), false);
  }
  for (const list of [[], Array(21).fill(issues[0])]) {
    assert.equal(correctableCheck(summary({ ...diagnostic, checker_details: { enriched_display_issues: list } }),
      correctionMode, binding), false);
  }
});

test("target EPI rows and verification limits accept bounded issues including the sixth statement", () => {
  const error = "Use each declared target EPI estimate row once and state the declared verification limits.";
  const summary = (issues, message = error, extra = {}) => ({ ...failed, output: JSON.stringify({
    status: "fail", error: message, checker_details: { target_epi_row_issues: issues, ...extra },
  }) });
  const mismatch = { code: "cell_mismatch", line: 25, row: 2, column: 4 };
  const valid = summary([{ code: "missing_table" }, { code: "duplicate_table", line: 7 },
    { code: "unexpected_row", line: 8 }, { code: "duplicate_row", line: 9, row: 1 },
    { code: "missing_row", row: 1 }, mismatch, { code: "missing_verification_statement", row: 3 }]);
  assert.equal(correctableCheck(valid), true);
  assert.equal(correctableCheck(valid, "bounded-markdown-v1"), false);
  assert.equal(evidenceFixture(correctionMode, valid).proof(), true);
  for (const row of [5, 6]) {
    const missingStatement = summary([{ code: "missing_verification_statement", row }]);
    assert.equal(correctableCheck(missingStatement), true);
    assert.equal(evidenceFixture(correctionMode, missingStatement).proof(), true);
  }
  for (const issue of [{ ...mismatch, column: 1 }, { ...mismatch, column: 5 }, { ...mismatch, row: true },
    { ...mismatch, line: 0 }, { ...mismatch, expected: "untrusted" }, { code: "missing_table", row: 1 },
    { code: "missing_verification_statement", row: 3, statement: "untrusted" }, { code: "unknown", row: 1 }]) {
    assert.equal(correctableCheck(summary([issue])), false);
  }
  assert.equal(correctableCheck(summary([mismatch], error + " Altered.")), false);
  assert.equal(correctableCheck(summary([mismatch], error, { coded_link_lines: [5] })), false);
  assert.equal(correctableCheck(summary(Array(21).fill(mismatch))), false);
});

test("assessment closing accepts bounded typed v2 correction only", () => {
  const error = "Finish the report with the declared four-row assessment table and one closing sentence.";
  const issue = { code: "closing_sentence", line: 257 };
  const summary = (items, message = error) => ({ ...failed, output: JSON.stringify({
    status: "fail", error: message, checker_details: { assessment_closing_issues: items },
  }) });
  assert.equal(correctableCheck(summary([issue, { code: "extra_closing_block", line: 259 }])), true);
  assert.equal(correctableCheck(summary([{ code: "missing_table" }])), true);
  const emptyCheck = { code: "missing_pre_synthesis_check", line: 257, column: 4 };
  assert.equal(correctableCheck(summary([emptyCheck, issue])), true);
  assert.equal(correctableCheck(summary([{ ...emptyCheck, column: 3 }])), false);
  assert.equal(correctableCheck(summary([{ ...emptyCheck, label: "untrusted" }])), false);
  assert.equal(evidenceFixture(correctionMode, summary([emptyCheck])).proof(), true);
  assert.equal(correctableCheck(summary([issue]), "bounded-markdown-v1"), false);
  assert.equal(correctableCheck(summary([issue], "Word COM export failed")), false);
  assert.equal(correctableCheck(summary([{ ...issue, line: true }])), false);
  assert.equal(correctableCheck(summary([{ ...issue, line: 512 * 1024 + 1 }])), false);
  assert.equal(correctableCheck(summary([{ ...issue, raw: "untrusted" }])), false);
  assert.equal(correctableCheck(summary(Array(21).fill(issue))), false);
  assert.equal(evidenceFixture(correctionMode, summary([issue])).proof(), true);
});

function evidenceFixture(mode = correctionMode, checkSummary = failed) {
  const user = { role: "user", content: "initial" };
  const reportSha256 = sha256("draft");
  const details = { ordinal: 1, checkCallId: "check-1", reportSha256 };
  const check = { role: "assistant", stopReason: "toolUse", content: [{ type: "toolCall", id: details.checkCallId, name: "verify_report",
    arguments: { action: "check" } }] };
  const tool = { role: "toolResult", toolCallId: details.checkCallId, toolName: "verify_report", isError: false,
    content: [{ type: "text", text: JSON.stringify(checkSummary) }] };
  const stop = { role: "assistant", stopReason: "stop", content: [] };
  const nudge = { type: "custom_message", id: "fixture-entry", customType: correctionType,
    content: correctionPrompt(mode), details, display: false };
  const match = { type: "entry_appended", entry: nudge };
  const request = { type: "custom", id: "fixture-request", customType: "pi-writer-request",
    data: { matches: true, profile: "fixture-profile", projection: { model: "solar-pro4" } } };
  const requestEvent = { type: "entry_appended", entry: request };
  const transcript = [user, check, tool, stop].map((message) => ({ type: "message", message })).concat(nudge,
    request, { type: "message", message: stop });
  const events = [user, check].map((message) => ({ type: "message_end", message })).concat(
    { type: "tool_execution_end", toolCallId: details.checkCallId, toolName: "verify_report", isError: false,
      result: { content: tool.content } }, { type: "message_end", message: tool }, { type: "message_end", message: stop },
    match, requestEvent, { type: "message_start", message: stop }, { type: "message_end", message: stop },
    { type: "agent_settled", aborted: false });
  const proof = (rows = transcript, stream = events) => correctionEvidence(rows, stream, mode).verified;
  return { transcript, events, proof, user, nudge, match, request, requestEvent };
}

test("previous Markdown-only evidence keeps its original fixed nudge and mode", () => {
  const { transcript, events, proof } = evidenceFixture("bounded-markdown-v1");
  assert.equal(proof(), true);
  assert.equal(correctionEvidence(transcript, events, correctionMode).verified, false);
});

test("historical tables-only wording replays only as exact bounded v2 evidence", () => {
  const historical = "Keep the two rank-one tables followed by one capability table in the condition section. "
    + "Move raw artifact citations to Methods and source-supported interpretation to Literature.";
  const neutral = "Keep the two rank-one tables followed by one capability table in the condition section. "
    + "Cite raw artifacts in Methods. Follow the declared layout for interpretation and avoid repeating candidate or capability information.";
  const summary = (error, lines = [17, 19]) => ({ ...failed, output: JSON.stringify({
    status: "fail", error, checker_details: { condition_section_layout_lines: lines },
  }) });
  const older = evidenceFixture(correctionMode, summary(historical));
  const current = evidenceFixture(correctionMode, summary(neutral));
  assert.equal(older.proof(), true);
  assert.equal(current.proof(), true);
  assert.equal(older.proof(older.transcript, current.events), false);
  assert.equal(evidenceFixture("bounded-markdown-v1", summary(historical)).proof(), false);
  assert.equal(evidenceFixture(correctionMode, summary(historical + " Altered.")).proof(), false);
  assert.equal(evidenceFixture(correctionMode, summary(historical, [0])).proof(), false);
});

test("reviewed correction evidence rejects added user messages and mismatched or excessive nudges", () => {
  const { transcript, events, proof, user, nudge, match } = evidenceFixture();
  assert.equal(proof(), true);
  assert.equal(proof(transcript.concat({ type: "message", message: user })), false);
  assert.equal(proof(transcript, events.filter((item) => item !== match)), false);
  assert.equal(proof(transcript, events.map((item) => item === match
    ? { ...match, entry: { ...match.entry, content: "unapproved" } } : item)), false);
  assert.equal(proof(transcript.concat(nudge, nudge)), false);
  assert.equal(proof(transcript, events.map((item) => item.type === "tool_execution_end"
    ? { ...item, result: { content: [] } } : item)), false);
});

test("a correction requires its matching request strictly before the next assistant response in both streams", () => {
  const { transcript, events, proof, nudge, match, request, requestEvent } = evidenceFixture();
  assert.equal(proof(), true);
  const moveBefore = (rows, subject, boundary) => rows.filter((row) => row !== subject)
    .flatMap((row) => row === boundary ? [subject, row] : [row]);
  assert.equal(proof(moveBefore(transcript, request, nudge), moveBefore(events, requestEvent, match)), false);
  assert.equal(proof(moveBefore(transcript, request, nudge)), false);
  assert.equal(proof(transcript, moveBefore(events, requestEvent, match)), false);
  assert.equal(proof(transcript, events.map((row) => row === requestEvent
    ? { ...row, entry: { ...request, id: "different-request" } } : row)), false);
  assert.equal(proof(transcript, events.filter((row) => row !== requestEvent)), false);
  const started = events.find((row) => row.type === "message_start");
  const late = events.filter((row) => row !== requestEvent)
    .flatMap((row) => row === started ? [row, requestEvent] : [row]);
  assert.equal(proof(transcript, late), false);
  assert.equal(proof(transcript, events.map((row) => row === requestEvent
    ? { ...row, entry: { ...request, data: { ...request.data, projection: { model: "different" } } } } : row)), false);
});

test("a later completed check supersedes a failure on the same draft hash in either stream", () => {
  const { transcript, events, proof, nudge, match } = evidenceFixture();
  const id = "later-check";
  const check = { role: "assistant", stopReason: "toolUse", content: [
    { type: "toolCall", id, name: "verify_report", arguments: { action: "check" } },
  ] };
  const tool = { role: "toolResult", toolCallId: id, toolName: "verify_report", isError: false,
    content: [{ type: "text", text: JSON.stringify({
      ok: true, exitCode: 0, output: JSON.stringify({ status: "pass", report_sha256: nudge.details.reportSha256 }),
    }) }] };
  const stop = { role: "assistant", stopReason: "stop", content: [] };
  const finish = { type: "tool_execution_end", toolCallId: id, toolName: "verify_report", isError: false,
    result: { content: tool.content } };
  const withSessionCheck = transcript.flatMap((row) => row === nudge
    ? [...[check, tool, stop].map((message) => ({ type: "message", message })), row] : [row]);
  const withEventCheck = events.flatMap((row) => row === match
    ? [{ type: "message_end", message: check }, finish, { type: "message_end", message: tool },
      { type: "message_end", message: stop }, row] : [row]);
  assert.equal(proof(), true);
  assert.equal(proof(withSessionCheck, withEventCheck), false);
  assert.equal(proof(withSessionCheck), false);
  assert.equal(proof(transcript, withEventCheck), false);
  check.content[0].arguments.action = "verify";
  assert.equal(proof(withSessionCheck, withEventCheck), true);
});
