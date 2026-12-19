import { isDeepStrictEqual } from "node:util";
import { draftReviewReminderType, draftReviewType } from "./draft-review.mjs";
import { inputName } from "./files.mjs";

const legacyMode = "bounded-markdown-v1";
export const correctionMode = "bounded-transcription-v2";
export const correctionType = "pi-writer-markdown-correction";
export const correctionLimit = 2;
const legacyPrompt = "The current report failed Markdown format checking. Run verify_report with action check, "
  + "read only the current report.md as needed, correct the reported formatting with job_edit, and rerun the check before stopping.";
export const correctionText = "The current report failed Markdown or declared table/source transcription checking. "
  + "Run verify_report with action check and use job_read only on declared job inputs and the current report.md as needed. "
  + "Use job_edit to fix the reported formatting or copy the declared table cells and source references verbatim. "
  + "Rerun the check before stopping.";

export function correctionPrompt(mode) {
  if (mode === correctionMode) return correctionText;
  if (mode === legacyMode) return legacyPrompt;
}

const formatFields = new Set(["coded_link_lines", "unseparated_table_lines", "wide_table_lines",
  "syntax_lines", "writer_instruction_lines"]);
const inlineFormat = /^line [1-9]\d{0,5}(?:, column [1-9]\d{0,5})?: (?:unsupported inline Markdown\b|Invalid Markdown link URL\b)/u;
const malformedTableCode = "markdown_malformed_table_row";
const malformedTableLine = /^line ([1-9][0-9]{0,5}): malformed table row or missing blank line after table(?![\s\S])/u;
const declaredSdfImageCode = "declared_sdf_as_markdown_image";
const declaredSdfImageField = "declared_sdf_image_paths";
const declaredSdfImageSummary = "Declared SDF files are structure inputs, not images. Use the declared PNG or JPEG images.";
const enrichedDisplayCode = "declared_enriched_display";
const enrichedDisplayField = "enriched_display_issues";
const enrichedDisplaySummary = "Use the declared enriched evidence display facts in the assigned tables and selectivity cell.";
const enrichedDisplayRows = { course_sources: 5, current_yield_scope: 3, uspto_control: 5, drfp_control: 8 };
const historicalConditionLayoutSummary = "Keep the two rank-one tables followed by one capability table in the condition section. "
  + "Move raw artifact citations to Methods and source-supported interpretation to Literature.";
const conditionLayoutSummaries = {
  condition_section_list_lines: "Remove standalone lists from the condition section on the listed lines. "
    + "Keep both candidate tables and the capability table. Use concise prose where interpretation is needed.",
  condition_section_layout_lines: "Keep the two rank-one tables followed by one capability table in the condition section. "
    + "Cite raw artifacts in Methods. Follow the declared layout for interpretation "
    + "and avoid repeating candidate or capability information.",
};
const transcriptionSummaries = {
  condition_row_issues: "Required rank-one condition rows differ from declared facts.",
  literature_crosswalk_issues: "Required literature crosswalk rows differ from declared facts.",
  harness_table_issues: "Required harness comparison rows differ from declared facts.",
  missing_condition_artifact_paths: "Required condition artifact paths are missing.",
  missing_model_repository_links: "Required model repository links are missing.",
};
const candidatePrecedentSummary = "Use the declared five-column candidate–precedent table and copy its cells exactly.";
const candidatePrecedentLayoutSummary = "Keep the declared candidate comparison matrix as the only content in its own subsection.";
const literatureChapterLayoutSummary = "Keep the Literature chapter to headings, the declared crosswalk, and the declared candidate comparison matrix.";
const assessmentClosingSummary = "Finish the report with the declared four-row assessment table and one closing sentence.";
const assessmentClosingIssueFields = {
  missing_table: [],
  duplicate_table: ["line"],
  assessment_rows: ["line"],
  missing_pre_synthesis_check: ["line", "column"],
  missing_closer: ["line"],
  closing_sentence: ["line"],
  extra_closing_block: ["line"],
};

const physicalControlSummary = "Use each declared physical control row once in the four-column property comparison table. Preserve its values, units and source destination.";
const measuredPropertySummary = "Use each declared measured target property row once in the measured property table. "
  + "Copy the first two cells (target and measurement) exactly from the declared display, without translating them. "
  + "Use expected_identity when listed. Preserve each row's value, form, method, conditions and source.";
const propertyRowIssueFields = {
  missing_row: ["row"],
  split_table: ["line", "row"],
  duplicate_row: ["line", "row"],
  cell_mismatch: ["line", "row", "column"],
};
const currentYieldSummary = "Copy each declared current yield row exactly once. Keep execution, evidence, applicability and validated yield in their own cells.";
const orderProbeSummary = "Copy each declared yield order-probe row exactly once from yield_input_distinction.order_probe_display. "
  + "Keep original and reversed percentages in their own columns.";
const currentYieldIssueFields = {
  duplicate_table: ["line"],
  unexpected_row: ["line"],
  duplicate_row: ["line", "row"],
  missing_row: ["row"],
  cell_mismatch: ["line", "row", "column"],
};
const targetEpiSummary = "Use each declared target EPI estimate row once and state the declared verification limits.";
const targetEpiIssueFields = {
  ...currentYieldIssueFields,
  missing_table: [],
  missing_verification_statement: ["row"],
};
const yieldColumnValues = {
  2: /^-?[0-9]{1,309}\.[0-9]{2}$/u,
  3: /^(?:완료|부분 완료)$/u,
  4: /^(?:미지원|성공|실패|미실행)$/u,
  5: /^(?:미확인|지원|미지원|적용 범위 밖)$/u,
  6: /^(?:부재|-?[0-9]{1,309}\.[0-9]{2}%)$/u,
};
const orderProbeColumnValues = {
  2: yieldColumnValues[2],
  3: yieldColumnValues[2],
  4: /^(?:원순서|역순서)$/u,
};

const candidateIssueFields = {
  missing_table: [],
  duplicate_table: ["line"],
  unexpected_row: ["line"],
  duplicate_row: ["line", "row"],
  missing_row: ["row"],
  cell_mismatch: ["line", "row", "column"],
};

const candidateLayoutIssueFields = {
  missing_subsection: ["line"],
  extra_subsection_block: ["line"],
};

const literatureChapterIssueFields = {
  missing_chapter: ["line"],
  ambiguous_chapter: ["line"],
  misplaced_table: ["line"],
  extra_chapter_block: ["line"],
};

function validComparisonIssue(issue, allowedFields, maxColumn = 5) {
  if (!issue || typeof issue !== "object" || Array.isArray(issue) || typeof issue.code !== "string"
      || !Object.hasOwn(allowedFields, issue.code)) {
    return false;
  }
  const fields = allowedFields[issue.code];
  return Object.keys(issue).length === fields.length + 1
    && fields.every((key) => Number.isInteger(issue[key]) && issue[key] >= 1
      && issue[key] <= (key === "column" ? maxColumn : 512 * 1024));
}

function validMeasuredPropertyIssue(issue) {
  if (!issue || typeof issue !== "object" || Array.isArray(issue)) return false;
  if (!Object.hasOwn(issue, "expected_identity")) {
    return validComparisonIssue(issue, propertyRowIssueFields) && (issue.column ?? 3) >= 3;
  }
  const { expected_identity: identity, ...location } = issue;
  return location.code === "missing_row" && validComparisonIssue(location, propertyRowIssueFields)
    && identity && typeof identity === "object" && !Array.isArray(identity)
    && Object.keys(identity).length === 2 && typeof identity.target === "string" && identity.target.length <= 64
    && /^[a-z0-9]+(?:-[a-z0-9]+)*$/u.test(identity.target)
    && (identity.measurement === "MP" || identity.measurement === "DSC 피크");
}

function validYieldIssue(issue, columnValues, maxColumn) {
  if (issue?.code !== "cell_mismatch") return validComparisonIssue(issue, currentYieldIssueFields);
  const { expected, ...location } = issue;
  return validComparisonIssue(location, currentYieldIssueFields, maxColumn) && typeof expected === "string"
    && columnValues[location.column]?.test(expected) === true;
}

function boundedIssues(issues, validate) {
  return Array.isArray(issues) && issues.length > 0 && issues.length <= 20 && issues.every(validate);
}

function validEnrichedDisplayIssue(issue) {
  if (!issue || typeof issue !== "object" || Array.isArray(issue)) return false;
  const { display, ...location } = issue;
  if (display === "selectivity_ratio") {
    return validComparisonIssue(location, { ratio_mismatch: ["line", "column"] }, 4) && location.column === 4;
  }
  return typeof display === "string" && Object.hasOwn(enrichedDisplayRows, display)
    && validComparisonIssue(location, candidateIssueFields, display === "course_sources" ? 4 : 2)
    && (location.column ?? 2) >= 2 && (location.row ?? 1) <= enrichedDisplayRows[display];
}

function enrichedDisplayFailure(result, details, binding) {
  return result.checker_code === enrichedDisplayCode && result.error === enrichedDisplaySummary
    && Object.keys(result).length === 7 && Object.keys(details).length === 1
    && result.checker_details_truncated_count === 0 && /^[a-f0-9]{64}$/u.test(result.report_sha256 ?? "")
    && result.report_sha256 === binding?.reportSha256 && /^[a-f0-9]{64}$/u.test(result.job_manifest_sha256 ?? "")
    && Array.isArray(binding?.inputs) && binding.inputs.some((pin) => pin.path === "job-manifest.json"
      && pin.sha256 === result.job_manifest_sha256)
    && boundedIssues(details[enrichedDisplayField], validEnrichedDisplayIssue);
}

function comparisonFailure(details, error) {
  const [field] = Object.keys(details);
  let issueFields;
  if (field === "candidate_precedent_issues" && error === candidatePrecedentSummary) {
    issueFields = candidateIssueFields;
  } else if (field === "candidate_precedent_layout_issues" && error === candidatePrecedentLayoutSummary) {
    issueFields = candidateLayoutIssueFields;
  } else if (field === "literature_chapter_layout_issues" && error === literatureChapterLayoutSummary) {
    issueFields = literatureChapterIssueFields;
  } else if (field === "physical_control_row_issues" && error === physicalControlSummary) {
    issueFields = propertyRowIssueFields;
  } else if (field === "assessment_closing_issues" && error === assessmentClosingSummary) {
    issueFields = assessmentClosingIssueFields;
  } else {
    return false;
  }
  return boundedIssues(details[field], (issue) => validComparisonIssue(issue, issueFields)
    && (field !== "physical_control_row_issues" || issue.row <= 2 && (issue.column ?? 2) >= 2
      && (issue.column ?? 2) <= 4)
    && (field !== "assessment_closing_issues" || issue.code !== "missing_pre_synthesis_check" || issue.column === 4));
}

function declaredSdfImageFailure(result, details, binding) {
  const paths = details[declaredSdfImageField];
  return result.checker_code === declaredSdfImageCode && result.error === declaredSdfImageSummary
    && Object.keys(result).length === 7 && Object.keys(details).length === 1
    && result.checker_details_truncated_count === 0 && /^[a-f0-9]{64}$/u.test(result.report_sha256 ?? "")
    && result.report_sha256 === binding?.reportSha256 && /^[a-f0-9]{64}$/u.test(result.job_manifest_sha256 ?? "")
    && Array.isArray(binding?.inputs) && binding.inputs.some((pin) => pin.path === "job-manifest.json"
      && pin.sha256 === result.job_manifest_sha256)
    && Array.isArray(paths) && paths.length > 0 && paths.length <= 8 && new Set(paths).size === paths.length
    && paths.every((path) => typeof path === "string" && /\.sdf$/iu.test(path) && Buffer.byteLength(path) <= 192
      && inputName(path) === path && binding.inputs.some((pin) => pin.path === path && /^[a-f0-9]{64}$/u.test(pin.sha256 ?? "")));
}

export function correctableCheck(summary, mode = correctionMode, binding) {
  return eligibleCheck(summary, mode, false, binding);
}

function eligibleCheck(summary, mode, savedEvidence, binding) {
  if (!correctionPrompt(mode) || summary?.ok !== false || summary.exitCode !== 1 || typeof summary.output !== "string") return false;
  try {
    const result = JSON.parse(summary.output);
    const details = result?.checker_details;
    if (result?.status !== "fail" || typeof result.error !== "string"
        || !details || typeof details !== "object" || Array.isArray(details)) return false;
    const fields = Object.keys(details);
    if (result.checker_code === declaredSdfImageCode || Object.hasOwn(details, declaredSdfImageField)
        || result.error === declaredSdfImageSummary) {
      return mode === correctionMode && declaredSdfImageFailure(result, details, binding);
    }
    if (result.checker_code === enrichedDisplayCode || Object.hasOwn(details, enrichedDisplayField)
        || result.error === enrichedDisplaySummary) {
      return mode === correctionMode && enrichedDisplayFailure(result, details, binding);
    }
    const tableLine = malformedTableLine.exec(result.error);
    if (result.checker_code === malformedTableCode || tableLine) {
      return mode === correctionMode && result.checker_code === malformedTableCode && tableLine !== null
        && Number(tableLine[1]) <= 512 * 1024 && fields.length === 0
        && result.checker_details_truncated_count === 0 && Object.keys(result).length === 5;
    }
    if (Object.hasOwn(details, "measured_property_row_issues")) {
      return mode === correctionMode && fields.length === 1 && result.error === measuredPropertySummary
        && boundedIssues(details.measured_property_row_issues, validMeasuredPropertyIssue);
    }
    if (Object.hasOwn(details, "current_yield_row_issues")) {
      return mode === correctionMode && fields.length === 1 && result.error === currentYieldSummary
        && boundedIssues(details.current_yield_row_issues, (issue) => validYieldIssue(issue, yieldColumnValues, 6));
    }
    if (Object.hasOwn(details, "order_probe_row_issues")) {
      return mode === correctionMode && fields.length === 1 && result.error === orderProbeSummary
        && boundedIssues(details.order_probe_row_issues, (issue) => validYieldIssue(issue, orderProbeColumnValues, 4));
    }
    if (Object.hasOwn(details, "target_epi_row_issues")) {
      return mode === correctionMode && fields.length === 1 && result.error === targetEpiSummary
        && boundedIssues(details.target_epi_row_issues, (issue) => validComparisonIssue(issue, targetEpiIssueFields, 4)
          && (issue.column ?? 2) >= 2);
    }
    if (Object.hasOwn(details, "assessment_closing_issues")) {
      return mode === correctionMode && fields.length === 1 && comparisonFailure(details, result.error);
    }
    return inlineFormat.test(result.error) || Object.keys(details).some((name) => formatFields.has(name))
      || mode === correctionMode && (result.checker_code === "markdown_indentation_or_hard_line_break"
        || Object.keys(details).length === 1 && comparisonFailure(details, result.error)
        || Object.keys(details).length === 1 && Object.entries(conditionLayoutSummaries).some(([field, message]) => {
          const lines = details[field];
          const exactMessage = result.error === message || (savedEvidence && field === "condition_section_layout_lines"
            && result.error === historicalConditionLayoutSummary);
          return exactMessage && Array.isArray(lines) && lines.length > 0 && lines.length <= 32
            && lines.every((line) => Number.isInteger(line) && line >= 1 && line <= 512 * 1024);
        })
        || Object.entries(transcriptionSummaries).some(([field, prefix]) =>
        result.error.startsWith(prefix) && Array.isArray(details[field]) && details[field].length > 0
        && details[field].every((value) => typeof value === "string" && value.trim())));
  } catch {
    return false;
  }
}

export function validCorrectionDetails(details, ordinal) {
  return details && Object.keys(details).length === 3 && details.ordinal === ordinal
    && typeof details.checkCallId === "string" && details.checkCallId.length > 0
    && typeof details.reportSha256 === "string" && /^[a-f0-9]{64}$/u.test(details.reportSha256);
}

function checkResult(result, mode, binding) {
  const block = result?.content?.[0];
  if (result?.content?.length !== 1 || block?.type !== "text" || typeof block.text !== "string") return;
  try {
    if (eligibleCheck(JSON.parse(block.text), mode, true, binding)) return block.text;
  } catch { /* Untrusted or incomplete tool results cannot authorize a continuation. */ }
}

const assistant = (row, type) => row.type === type && row.message?.role === "assistant";

function completedChecks(rows, messageType, resultFor) {
  const calls = new Map();
  const completions = [];
  for (const [position, row] of rows.entries()) {
    if (assistant(row, messageType) && Array.isArray(row.message.content)) {
      for (const call of row.message.content) {
        if (call.type === "toolCall" && call.name === "verify_report"
            && call.arguments?.action === "check" && Object.keys(call.arguments).length === 1) {
          calls.set(call.id, calls.has(call.id) ? -1 : position);
        }
      }
    }
    const result = resultFor(row);
    if (result?.toolName === "verify_report" && calls.has(result.toolCallId)) {
      completions.push(result);
    }
  }
  return completions.map((result) => ({ result, callPosition: calls.get(result.toolCallId) }));
}

export function requestBeforeAssistant(rows, messageTypes, requestFor) {
  const next = rows.findIndex((row) => messageTypes.some((type) => assistant(row, type)));
  if (next < 0) return;
  const requests = rows.slice(0, next).map(requestFor)
    .filter((row) => row?.type === "custom" && row.customType === "pi-writer-request");
  if (requests.length === 1 && requests[0].data?.matches === true
      && typeof requests[0].id === "string" && requests[0].id) return requests[0];
}

export function correctionEvidence(transcript, events, mode, reviewEnabled = false, reminderEnabled = false, inputs) {
  const allowed = (type) => type === correctionType && mode !== undefined || type === draftReviewType && reviewEnabled
    || type === draftReviewReminderType && reviewEnabled && reminderEnabled;
  const custom = transcript.filter((row) => row.type === "custom_message");
  const customEvents = events.filter((row) => row.type === "entry_appended" && row.entry?.type === "custom_message");
  if (custom.some((row) => !allowed(row.customType)) || customEvents.some((row) => !allowed(row.entry.customType))) {
    return { verified: false, count: 0 };
  }
  const nudges = custom.filter((row) => row.customType === correctionType);
  const delivered = customEvents.filter((row) => row.entry.customType === correctionType);
  const settled = events.filter((row) => row.type === "agent_settled");
  const used = new Set();
  const prompt = correctionPrompt(mode);
  const verified = mode === undefined
    ? !nudges.some((row) => row.customType === correctionType) && !delivered.some((row) => row.entry.customType === correctionType)
    : prompt !== undefined && nudges.length <= correctionLimit && delivered.length === nudges.length
    && transcript.filter((row) => row.type === "message" && row.message?.role === "user").length === 1
    && events.filter((row) => row.type === "message_end" && row.message?.role === "user").length === 1
    && settled.length === 1 && settled[0].aborted === false
    && events.filter((row) => assistant(row, "message_end")).every((row) => ["stop", "toolUse"].includes(row.message.stopReason))
    && nudges.every((nudge, index) => {
      const message = delivered[index].entry;
      const details = nudge.details;
      if (nudge.customType !== correctionType || nudge.content !== prompt || nudge.display !== false
          || message.customType !== correctionType || message.content !== prompt || message.display !== false
          || typeof nudge.id !== "string" || !nudge.id || nudge.id !== message.id
          || !validCorrectionDetails(details, index + 1) || !validCorrectionDetails(message.details, index + 1)
          || message.details.checkCallId !== details.checkCallId || message.details.reportSha256 !== details.reportSha256
          || used.has(details.checkCallId)) return false;
      const id = details.checkCallId;
      used.add(id);
      const sessionStart = index === 0 ? 0 : transcript.indexOf(nudges[index - 1]) + 1;
      const eventStart = index === 0 ? 0 : events.indexOf(delivered[index - 1]) + 1;
      const sessionBefore = transcript.slice(0, transcript.indexOf(nudge));
      const eventsBefore = events.slice(0, events.indexOf(delivered[index]));
      const sessionAfter = transcript.slice(transcript.indexOf(nudge) + 1,
        nudges[index + 1] ? transcript.indexOf(nudges[index + 1]) : transcript.length);
      const eventsAfter = events.slice(events.indexOf(delivered[index]) + 1, events.indexOf(delivered[index + 1] ?? settled[0]));
      const saved = completedChecks(sessionBefore, "message",
        (row) => row.type === "message" && row.message?.role === "toolResult" ? row.message : undefined);
      const finished = completedChecks(eventsBefore, "message_end",
        (row) => row.type === "tool_execution_end" ? row : undefined);
      const savedCheck = saved.at(-1);
      const finishedCheck = finished.at(-1);
      const result = savedCheck?.result;
      const end = finishedCheck?.result;
      const sessionRequest = requestBeforeAssistant(sessionAfter, ["message"], (row) => row);
      const eventRequest = requestBeforeAssistant(eventsAfter, ["message_start", "message_end"],
        (row) => row.type === "entry_appended" ? row.entry : undefined);
      const firstAssistantEvent = eventsAfter.find((row) => assistant(row, "message_start") || assistant(row, "message_end"));
      const binding = { inputs, reportSha256: details.reportSha256 };
      const checked = checkResult(result, mode, binding);
      return result?.toolCallId === id && end?.toolCallId === id
        && savedCheck.callPosition >= sessionStart && finishedCheck.callPosition >= eventStart
        && saved.filter(({ result }) => result.toolCallId === id).length === 1
        && finished.filter(({ result }) => result.toolCallId === id).length === 1
        && result.isError === false && end.isError === false
        && sessionBefore.findLast((row) => assistant(row, "message"))?.message.stopReason === "stop"
        && eventsBefore.findLast((row) => assistant(row, "message_end"))?.message.stopReason === "stop"
        && checked !== undefined && checked === checkResult(end.result, mode, binding)
        && sessionRequest !== undefined && sessionRequest.id === eventRequest?.id
        && isDeepStrictEqual(sessionRequest.data, eventRequest.data)
        && firstAssistantEvent?.type === "message_start"
        && eventsAfter.some((row) => assistant(row, "message_end"));
    });
  return { verified, count: verified ? used.size : 0 };
}
