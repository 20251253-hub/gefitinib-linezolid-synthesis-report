import { dirname, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { parseArgs } from "node:util";
import { jsonLines } from "./evidence.mjs";
import { plainDirectory, readChecked, samePath, scopedFile, sha256 } from "./files.mjs";
import { limits } from "./policy.mjs";
import { correctionLimit, correctionType, validCorrectionDetails } from "./correction.mjs";
import { DraftReviewReplayError, prepareDraftReviewReplay } from "./draft-review-evidence.mjs";
import { draftReviewPath, reviewEvidencePins, validDraftReviewPaging } from "./draft-review.mjs";

const mutation = (name) => name === "job_write" || name === "job_edit";
const callId = (id) => typeof id === "string" && id.length > 0;

class ReplayError extends Error {}

function pinnedReviewEvidence(review, inputRoot, inputs) {
  if (review?.evidence === undefined) return;
  if (!inputRoot || !Array.isArray(inputs)) throw new ReplayError("Draft review evidence requires the pinned staged inputs");
  const root = plainDirectory(inputRoot);
  const manifest = readChecked(scopedFile(root, "job-manifest.json"), 2 * 1024 * 1024, review.manifestSha256);
  const pins = reviewEvidencePins(review.evidence, JSON.parse(manifest.toString("utf8")), inputs);
  const files = new Map(pins.map(({ path, sha256, bytes }) => {
    const source = readChecked(scopedFile(root, path), Math.min(bytes, limits.input), sha256);
    if (source.length !== bytes) throw new ReplayError("Draft review evidence byte count mismatch");
    return [path, source];
  }));
  return { files, sha256: sha256(JSON.stringify(pins)) };
}

export function verifyReportReplay(sessionBytes, eventBytes, expected, { draftReview, inputRoot, inputs } = {}) {
  const decode = (bytes) => new TextDecoder("utf-8", { fatal: true }).decode(bytes);
  const session = jsonLines(decode(sessionBytes));
  const events = jsonLines(decode(eventBytes));
  const headers = events.filter((item) => item?.type === "session");
  if (session[0]?.type !== "session" || !callId(session[0].id)
      || headers.length !== 1 || headers[0].id !== session[0].id) {
    throw new ReplayError("Pi replay session identities differ");
  }
  const review = prepareDraftReviewReplay(session, events, draftReview, limits.output,
    pinnedReviewEvidence(draftReview, inputRoot, inputs));

  const calls = new Map();
  for (const [position, row] of session.entries()) {
    if (row?.type !== "message" || row.message?.role !== "assistant") continue;
    if (!Array.isArray(row.message.content)) throw new ReplayError("Unsupported Pi assistant content");
    for (const call of row.message.content) {
      if (call?.type !== "toolCall" || !mutation(call.name)) continue;
      if (!callId(call.id) || calls.has(call.id)) throw new ReplayError("Invalid or duplicate Pi mutation call");
      calls.set(call.id, { call, position });
    }
  }
  const results = new Map();
  for (const [position, row] of session.entries()) {
    const result = row?.message;
    if (row?.type !== "message" || result?.role !== "toolResult"
        || !mutation(result.toolName) && !calls.has(result.toolCallId)) continue;
    const entry = calls.get(result.toolCallId);
    if (!entry || entry.position >= position || result.toolName !== entry.call.name
        || typeof result.isError !== "boolean" || results.has(result.toolCallId)) {
      throw new ReplayError("Pi mutation tool results do not correlate");
    }
    results.set(result.toolCallId, result);
  }
  const finished = events.filter((row) => row?.type === "tool_execution_end"
    && (mutation(row.toolName) || calls.has(row.toolCallId)));
  if (calls.size !== results.size || finished.length !== calls.size) {
    throw new ReplayError("Incomplete Pi mutation evidence");
  }
  const checkpoints = new Map();
  const nudges = new Map();
  for (const row of session) {
    if (row.type !== "custom_message" || row.customType !== correctionType) continue;
    const details = row.details;
    if (checkpoints.size >= correctionLimit || !validCorrectionDetails(details, checkpoints.size + 1)
        || checkpoints.has(details.checkCallId) || calls.has(details.checkCallId) || !callId(row.id) || nudges.has(row.id)) {
      throw new ReplayError("Invalid Pi correction replay checkpoint");
    }
    checkpoints.set(details.checkCallId, details.reportSha256);
    nudges.set(row.id, details);
  }
  let report;
  let writes = 0;
  let edits = 0;
  let failedAttempts = 0;
  const seen = new Set();
  for (const [index, end] of events.entries()) {
    review?.observe(end, report, index);
    if (end?.type === "entry_appended" && end.entry?.customType === correctionType) {
      const details = nudges.get(end.entry.id);
      if (end.entry.type !== "custom_message" || !details || checkpoints.has(details.checkCallId)
          || !validCorrectionDetails(end.entry.details, details.ordinal)
          || end.entry.details.checkCallId !== details.checkCallId || end.entry.details.reportSha256 !== details.reportSha256
          || report === undefined || sha256(report) !== details.reportSha256) {
        throw new ReplayError("Pi correction draft hash does not match the continuation event");
      }
      nudges.delete(end.entry.id);
      continue;
    }
    if (end?.type !== "tool_execution_end") continue;
    const id = end.toolCallId;
    if (checkpoints.has(id)) {
      if (end.toolName !== "verify_report" || end.isError !== false || report === undefined
          || sha256(report) !== checkpoints.get(id)) {
        throw new ReplayError("Pi correction draft hash does not match replay");
      }
      checkpoints.delete(id);
      continue;
    }
    if (!mutation(end.toolName) && !calls.has(id)) continue;
    const call = calls.get(id)?.call;
    const result = results.get(id);
    if (!call || !result || seen.has(id) || end.toolName !== call.name || end.isError !== result.isError) {
      throw new ReplayError("Pi mutation execution events do not correlate");
    }
    seen.add(id);
    if (end.isError) {
      failedAttempts++;
      continue;
    }
    const args = call.arguments;
    const fields = call.name === "job_write" ? ["path", "content"] : ["path", "oldText", "newText"];
    if (!args || typeof args !== "object" || Array.isArray(args) || Object.keys(args).length !== fields.length
        || fields.some((key) => typeof args[key] !== "string") || args.path !== "report.md") {
      throw new ReplayError("Unsupported successful Pi mutation arguments");
    }
    if (call.name === "job_write") {
      if (report !== undefined) throw new ReplayError("Pi reported multiple successful creations");
      report = Buffer.from(args.content, "utf8");
      writes++;
    } else {
      if (report === undefined || !args.oldText) throw new ReplayError("Pi edit requires a prior write and nonempty source");
      // The writer decodes the existing file before editing, including its UTF-8 BOM handling.
      const original = decode(report);
      const where = original.indexOf(args.oldText);
      if (where < 0 || original.indexOf(args.oldText, where + 1) >= 0) {
        throw new ReplayError("Pi edit does not match exactly once");
      }
      report = Buffer.from(original.slice(0, where) + args.newText + original.slice(where + args.oldText.length), "utf8");
      edits++;
    }
    if (report.length > limits.report) throw new ReplayError("Pi replay exceeds the report byte limit");
  }
  if (checkpoints.size || nudges.size) throw new ReplayError("Missing Pi correction replay checkpoint");
  if (report === undefined) throw new ReplayError("Missing successful Pi report creation");
  if (!report.equals(expected)) throw new ReplayError("Pi report replay differs from final Markdown bytes");
  return { byteExact: true, writes, edits, failedAttempts, bytes: report.length,
    ...(review ? { draftReview: review.finish(report) } : {}),
    reportSha256: sha256(report), sessionSha256: sha256(sessionBytes), eventsSha256: sha256(eventBytes) };
}

function reviewedDraftPin(specFile) {
  const spec = JSON.parse(readChecked(resolve(specFile), 4 * 1024 * 1024).toString("utf8"));
  const review = spec?.draftReview;
  const digest = (value) => typeof value === "string" && /^[a-f0-9]{64}$/u.test(value);
  if (!draftReviewPath(review?.path) || !digest(review.sha256) || !Array.isArray(spec.inputs)
      || (review.reminder !== undefined && review.reminder !== true)) {
    throw new ReplayError("Expected a reviewed spec with a pinned draft review");
  }
  if (!validDraftReviewPaging(review)) throw new ReplayError("Invalid reviewed draft paging mode");
  const manifest = spec.inputs.filter((item) => item?.path === "job-manifest.json");
  const references = spec.inputs.filter((item) => item?.path === review.path);
  if (manifest.length !== 1 || !digest(manifest[0].sha256)
      || references.length !== 1 || references[0].sha256 !== review.sha256) {
    throw new ReplayError("Reviewed draft or job manifest pin is missing or ambiguous");
  }
  return { inputs: spec.inputs, draftReview: { path: review.path, sha256: review.sha256, manifestSha256: manifest[0].sha256,
    ...(review.reminder === true ? { reminder: true } : {}),
    ...(review.evidence === undefined ? {} : { evidence: review.evidence }),
    ...(review.paging === undefined ? {} : { paging: review.paging }) } };
}

if (process.argv[1] && samePath(resolve(process.argv[1]), fileURLToPath(import.meta.url))) {
  const usage = "node harnesses/pi/verify-report-replay.mjs --session FILE --events FILE --report FILE [--reviewed-spec FILE]";
  try {
    const { values } = parseArgs({ options: { session: { type: "string" }, events: { type: "string" },
      report: { type: "string" }, "reviewed-spec": { type: "string" }, help: { type: "boolean" } } });
    if (values.help) console.log(usage);
    else {
      if (!values.session || !values.events || !values.report) throw new ReplayError(usage);
      const session = readChecked(resolve(values.session), 32 * 1024 * 1024);
      const events = readChecked(resolve(values.events), 32 * 1024 * 1024);
      const reportPath = resolve(values.report);
      const report = readChecked(reportPath, limits.report);
      const reviewed = values["reviewed-spec"] === undefined ? undefined : reviewedDraftPin(values["reviewed-spec"]);
      console.log(JSON.stringify(verifyReportReplay(session, events, report, { ...reviewed, inputRoot: dirname(reportPath) })));
    }
  } catch (error) {
    // JSON/parser and filesystem errors can contain supplied paths or evidence text.
    const validationError = error instanceof ReplayError || error instanceof DraftReviewReplayError;
    console.error(validationError ? error.message : "Could not read or parse the Pi replay inputs");
    process.exitCode = 1;
  }
}
