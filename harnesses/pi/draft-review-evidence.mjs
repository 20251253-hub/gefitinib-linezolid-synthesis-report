import { isDeepStrictEqual } from "node:util";
import { correctionType, requestBeforeAssistant } from "./correction.mjs";
import { draftReviewEditBatchError, draftReviewEvidenceReminderText, draftReviewReadBatchError, draftReviewReminderText,
  draftReviewReminderType, draftReviewType,
  passedDraftCheck, pendingReviewEvidence, validDraftReviewPaging } from "./draft-review.mjs";
import { sha256 } from "./files.mjs";
import { maxReadLines, textPage } from "./pagination.mjs";

const digest = (value) => typeof value === "string" && /^[a-f0-9]{64}$/u.test(value);
const reviewRecord = (entry) => entry?.type === "custom_message" && entry.customType === draftReviewType;
const reminderRecord = (entry) => entry?.type === "custom_message" && entry.customType === draftReviewReminderType;
const asEntry = (event) => event.type === "entry_appended" ? event.entry : undefined;
const assistant = (row, kind) => row.type === kind && row.message?.role === "assistant";
const sourcePosition = (args) => [args.offset ?? 0, args.column ?? 0];
const mutation = (name) => name === "job_write" || name === "job_edit";

export class DraftReviewReplayError extends Error {}

function requireReview(condition, message) {
  if (!condition) throw new DraftReviewReplayError(message);
}

function reviewTools(rows, kind, resultFor, evidence) {
  const calls = new Map();
  const records = new Map();
  for (const [index, row] of rows.entries()) {
    if (assistant(row, kind)) {
      for (const call of row.message.content ?? []) {
        if (call?.type !== "toolCall" || !(mutation(call.name) || call.name === "job_read"
            && (call.arguments?.path === "report.md" || evidence?.has(call.arguments?.path))
            || call.name === "verify_report" && call.arguments?.action === "check")) continue;
        requireReview(typeof call.id === "string" && call.id && !calls.has(call.id), "Duplicate draft review tool call");
        calls.set(call.id, { index, name: call.name, args: call.arguments });
      }
    }
    const result = resultFor(row);
    const call = calls.get(result?.toolCallId);
    if (!call) continue;
    requireReview(call.index < index && call.name === result.toolName && typeof result.isError === "boolean"
      && !records.has(result.toolCallId), "Draft review tool results do not correlate");
    records.set(result.toolCallId, { ...call, position: index, result });
  }
  return records;
}

function resultText(result) {
  const block = result.content?.[0];
  if (result.content?.length === 1 && block?.type === "text" && typeof block.text === "string") return block.text;
}

function checkPassed(record, hash, manifestSha256) {
  if (!record || record.result.isError || !hash || Object.keys(record.args).length !== 1) return false;
  try {
    return passedDraftCheck(JSON.parse(resultText(record.result)), hash, manifestSha256);
  } catch {
    return false;
  }
}

function continuationRequestMatches(session, events) {
  const request = requestBeforeAssistant(session, ["message"], (row) => row);
  const eventRequest = requestBeforeAssistant(events, ["message_start", "message_end"], asEntry);
  return request && request.id === eventRequest?.id && isDeepStrictEqual(request.data, eventRequest.data)
    && events.find((row) => assistant(row, "message_start") || assistant(row, "message_end"))?.type === "message_start";
}

export function prepareDraftReviewReplay(session, events, expected, pageBytes, pinnedEvidence) {
  requireReview(validDraftReviewPaging(expected), "Invalid reviewed draft paging mode");
  const saved = session.filter(reviewRecord);
  const emitted = events.filter((event) => reviewRecord(asEntry(event)));
  const savedReminders = session.filter(reminderRecord);
  const emittedReminders = events.filter((event) => reminderRecord(asEntry(event)));
  if (!saved.length && !emitted.length && !savedReminders.length && !emittedReminders.length && expected === undefined) return;
  const marker = emitted[0];
  const review = saved[0];
  const details = review?.details;
  const evidence = pinnedEvidence?.files;
  const evidenceSha256 = pinnedEvidence?.sha256;
  requireReview(saved.length === 1 && emitted.length === 1 && typeof review.id === "string" && review.id
    && review.display === false && typeof review.content === "string" && review.content.trim()
    && review.id === marker.entry.id && marker.entry.display === false && marker.entry.content === review.content
    && isDeepStrictEqual(marker.entry.details, details) && details
    && Object.keys(details).length === (evidence ? 5 : 4) && details.evidenceSha256 === evidenceSha256
    && typeof details.checkCallId === "string" && details.checkCallId && digest(details.reportSha256)
    && digest(details.manifestSha256) && details.promptSha256 === sha256(review.content)
    && (expected === undefined || details.promptSha256 === expected.sha256
      && details.manifestSha256 === expected.manifestSha256), "Invalid draft review continuation record");

  const sessionAt = session.indexOf(review);
  const streamAt = events.indexOf(marker);
  const sessionAfter = session.slice(sessionAt + 1);
  const streamAfter = events.slice(streamAt + 1);
  const settled = events.filter((row) => row.type === "agent_settled");
  requireReview(settled.length === 1 && settled[0].aborted === false && streamAfter.includes(settled[0])
    && session.filter((row) => row.type === "message" && row.message?.role === "user").length === 1
    && events.filter((row) => row.type === "message_end" && row.message?.role === "user").length === 1
    && sessionAfter.every((row) => row.customType !== correctionType)
    && streamAfter.every((row) => asEntry(row)?.customType !== correctionType)
    && session.slice(0, sessionAt).findLast((row) => assistant(row, "message"))?.message.stopReason === "stop"
    && events.slice(0, streamAt).findLast((row) => assistant(row, "message_end"))?.message.stopReason === "stop"
    && streamAfter.findLast((row) => assistant(row, "message_end"))?.message.stopReason === "stop"
    && events.filter((row) => assistant(row, "message_end"))
      .every((row) => ["stop", "toolUse"].includes(row.message.stopReason)),
  "Draft review continuation did not settle normally");
  requireReview(continuationRequestMatches(sessionAfter, streamAfter), "Draft review continuation request differs between records");

  let reminderSessionAt, reminderStreamAt, reminder;
  if (savedReminders.length || emittedReminders.length) {
    reminder = savedReminders[0];
    const reminderEvent = emittedReminders[0];
    const record = asEntry(reminderEvent ?? {});
    const state = reminder?.details;
    reminderSessionAt = session.indexOf(reminder);
    reminderStreamAt = events.indexOf(reminderEvent);
    const content = evidence ? draftReviewEvidenceReminderText + "\n" + JSON.stringify(state?.pendingEvidence)
      : draftReviewReminderText;
    requireReview(expected?.reminder === true && savedReminders.length === 1 && emittedReminders.length === 1
      && reminderSessionAt > sessionAt && reminderStreamAt > streamAt && reminderStreamAt < events.indexOf(settled[0])
      && typeof reminder.id === "string" && reminder.id && reminder.id !== review.id && reminder.id === record.id
      && reminder.display === false && record.display === false
      && reminder.content === content && record.content === reminder.content
      && state && Object.keys(state).length === (evidence ? 4 : 3) && Object.hasOwn(state, "next")
      && (!evidence || Array.isArray(state.pendingEvidence))
      && state.reviewCheckCallId === details.checkCallId && digest(state.reportSha256)
      && isDeepStrictEqual(state, record.details)
      && session.slice(sessionAt + 1, reminderSessionAt).findLast((row) => assistant(row, "message"))?.message.stopReason === "stop"
      && events.slice(streamAt + 1, reminderStreamAt).findLast((row) => assistant(row, "message_end"))?.message.stopReason === "stop",
    "Invalid draft review reminder record");
    requireReview(continuationRequestMatches(session.slice(reminderSessionAt + 1), events.slice(reminderStreamAt + 1)),
      "Draft review reminder request differs between records");
  }

  const savedTools = reviewTools(session, "message", (row) =>
    row.type === "message" && row.message?.role === "toolResult" ? row.message : undefined, evidence);
  const emittedTools = reviewTools(events, "message_end", (row) => row.type === "tool_execution_end"
    ? { toolCallId: row.toolCallId, toolName: row.toolName, isError: row.isError, content: row.result?.content }
    : undefined, evidence);
  requireReview(savedTools.size === emittedTools.size && [...savedTools].every(([id, saved]) => {
    const event = emittedTools.get(id);
    return event && saved.name === event.name && isDeepStrictEqual(saved.args, event.args)
      && saved.result.isError === event.result.isError && isDeepStrictEqual(saved.result.content, event.result.content)
      && (saved.position < sessionAt) === (event.position < streamAt)
      && (saved.index < sessionAt) === (event.index < streamAt);
  }), "Draft review tool evidence differs between records");
  requireReview(isDeepStrictEqual([...savedTools.keys()], [...emittedTools.keys()]),
    "Draft review tool completion order differs between records");
  if (reminder) {
    requireReview([...savedTools].every(([id, saved]) => {
      const event = emittedTools.get(id);
      const before = saved.position < reminderSessionAt;
      return before === (event.position < reminderStreamAt)
        && before === (saved.index < reminderSessionAt) && before === (event.index < reminderStreamAt);
    }), "Draft review reminder does not match the tool completion order");
  }
  const lastCheck = (records, position) => [...records.entries()].filter(([, record]) =>
    record.name === "verify_report" && record.position < position).at(-1)?.[0];
  requireReview(lastCheck(savedTools, sessionAt) === details.checkCallId && lastCheck(emittedTools, streamAt) === details.checkCallId,
    "Draft review did not follow its latest completed check");

  const settledAt = events.indexOf(settled[0]);
  const starts = new Map();
  for (const [index, event] of events.entries()) {
    if (event.type !== "tool_execution_start") continue;
    starts.set(event.toolCallId, starts.has(event.toolCallId) ? null : { index, event });
  }
  const executionStarted = (event, endAt, record) => {
    const start = starts.get(event.toolCallId);
    requireReview(start && start.event.toolName === event.toolName && start.index < endAt && endAt < settledAt
      && record && record.index < start.index && isDeepStrictEqual(record.args, start.event.args),
    "Draft review tool execution order differs from the records");
    return start.index;
  };
  let started = false;
  let triggeringCheck = false;
  let lastMutationAt = -1;
  let readCompleteAt;
  let readCompleteCallAt;
  let next = { offset: 0, column: 0 };
  const evidenceCursors = new Map(evidence ? [...evidence.keys()].map((path) => [path, { offset: 0, column: 0 }]) : []);
  const pending = () => pendingReviewEvidence(evidenceCursors);
  const incomplete = () => next || pending().length > 0;
  let evidenceCompleteAt = -1;
  let finalSha256;
  let finalCheckId;
  const failedChecks = new Set();
  const decode = new TextDecoder("utf-8", { fatal: true });
  return {
    observe(event, report, index) {
      if (event === marker) {
        requireReview(triggeringCheck && report && sha256(report) === details.reportSha256, "Draft review starting hash differs from replay");
        started = true;
      }
      if (reminder && index === reminderStreamAt) {
        const hash = report && sha256(report);
        requireReview(started && hash === reminder.details.reportSha256 && isDeepStrictEqual(next, reminder.details.next)
          && (!evidence || isDeepStrictEqual(pending(), reminder.details.pendingEvidence))
          && finalSha256 !== hash && !failedChecks.has(hash), "Draft review reminder pending state differs from replay");
      }
      if (event.type !== "tool_execution_end") return;
      const record = emittedTools.get(event.toolCallId);
      const successfulMutation = mutation(event.toolName) && event.isError === false;
      const mutationStart = successfulMutation ? executionStarted(event, index, record) : undefined;
      if (!started) {
        if (successfulMutation) {
          triggeringCheck = false;
          lastMutationAt = index;
        }
        if (event.toolCallId === details.checkCallId) {
          triggeringCheck = report && sha256(report) === details.reportSha256
            && checkPassed(record, details.reportSha256, details.manifestSha256)
            && executionStarted(event, index, record) > lastMutationAt;
        }
        return;
      }
      if (successfulMutation) {
        requireReview(!incomplete() && mutationStart > Math.max(readCompleteAt, evidenceCompleteAt),
          "Draft review edited before completing the required reads");
        lastMutationAt = index;
        finalSha256 = undefined;
      }
      if (record?.name === "verify_report") {
        const hash = report && sha256(report);
        if (checkPassed(record, hash, details.manifestSha256)) {
          const start = executionStarted(event, index, record);
          requireReview(!incomplete() && start > Math.max(readCompleteAt, evidenceCompleteAt, lastMutationAt)
            && (!reminder || index < reminderStreamAt || start > reminderStreamAt),
            "Draft review rechecked before completing the read or the final edit");
          finalSha256 = hash;
        } else {
          // A denied batch never reached the verifier and can still receive the completion reminder.
          const error = record.result.isError && resultText(record.result);
          const blockedBy = error === draftReviewReadBatchError ? "job_read"
            : error === draftReviewEditBatchError ? "job_edit" : undefined;
          const batchDenial = blockedBy && [...emittedTools.values()].some((other) =>
            other.index === record.index && other.name === blockedBy);
          if (batchDenial) executionStarted(event, index, record);
          if (!batchDenial && (!record.result.isError || !incomplete())) failedChecks.add(hash);
          finalSha256 = undefined;
        }
        finalCheckId = finalSha256 ? event.toolCallId : undefined;
      }
      if (record?.name === "job_read" && !record.result.isError) {
        const path = record.args.path;
        const draftPage = path === "report.md";
        const cursor = draftPage ? next : !next && evidenceCursors.get(path);
        if (!cursor) return;
        const [offset, column] = sourcePosition(record.args);
        if (offset !== cursor.offset || column !== cursor.column) return;
        const start = executionStarted(event, index, record);
        // Early section reads are allowed, but never advance review cursors.
        if (!draftPage && (start <= readCompleteAt || record.index <= readCompleteCallAt)) return;
        requireReview(Object.keys(record.args).every((key) => ["path", "offset", "column", "limit"].includes(key))
          && (record.args.limit === undefined || Number.isInteger(record.args.limit) && record.args.limit >= 1
            && record.args.limit <= maxReadLines)
          && start > streamAt
          && report && sha256(report) === details.reportSha256, "Invalid draft review page request");
        const page = textPage(decode.decode(draftPage ? report : evidence.get(path)), record.args, pageBytes,
          draftPage ? expected?.paging : undefined);
        requireReview(resultText(record.result) === page, "Draft review page differs from replayed text");
        const following = JSON.parse(page).next;
        if (draftPage) {
          next = following;
          if (!next) {
            readCompleteAt = index;
            readCompleteCallAt = record.index;
          }
        } else {
          evidenceCursors.set(path, following);
          if (!following) evidenceCompleteAt = index;
        }
      }
    },
    finish(report) {
      requireReview(started && !incomplete() && finalSha256 === sha256(report) && finalCheckId,
        "Draft review did not complete required reads and recheck the final report");
      return { verified: true, count: 1, promptSha256: details.promptSha256, startingReportSha256: details.reportSha256,
        triggeringCheckCallId: details.checkCallId, finalCheckCallId: finalCheckId, finalReportSha256: finalSha256,
        ...(expected?.reminder === true ? { reminderCount: reminder ? 1 : 0 } : {}),
        ...(evidence ? { evidenceSha256, evidenceFilesRead: evidence.size } : {}) };
    },
  };
}
