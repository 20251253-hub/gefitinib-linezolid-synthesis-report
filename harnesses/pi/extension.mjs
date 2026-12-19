import { writeFileSync } from "node:fs";
import { join } from "node:path";
import { readChecked, samePath, sha256 } from "./files.mjs";
import { JobReadRelativePathError, limits, makePolicy, MissingReportError, ReportMutationHintError, RequiredReadingError, tools } from "./policy.mjs";
import { redactValue } from "./redaction.mjs";
import { requestMatches, requestProjection, solarRequestProfile } from "./request.mjs";
import { correctionLimit, correctionMode, correctionPrompt, correctionType, correctableCheck } from "./correction.mjs";
import { checkInputs } from "./prepare.mjs";
import { systemMessageDigest, writerSystemFlag, writerSystemLimit } from "./writer-system.mjs";
import { draftReviewEditBatchError, draftReviewEvidenceReminderText, draftReviewReadBatchError, draftReviewReminderText, draftReviewReminderType,
  draftReviewType, passedDraftCheck, readDraftReview } from "./draft-review.mjs";

const descriptions = {
  job_read: "Read a UTF-8 manifest file or root report.md. Use a path relative to the job root with forward slashes. Request zero-based offset and optional line limit. Follow next.offset and next.column to continue.",
  job_glob: "Find declared filenames using *, ?, and **.",
  job_grep: "Find a literal query in manifest files selected by a glob.",
  job_write: "Create root report.md once, after successful input verification and complete reads of required research sections and indexes.",
  job_edit: "Replace one unique literal occurrence in root report.md.",
  verify_report: "Run the fixed verify or check action for root report.md.",
};
const verifierGuideline = 'Use verify_report with action "verify" in place of python -B verify_inputs.py, and action "check" in place of python -B check_report.py.';
const pageLimitCode = "pdf_page_limit_exceeded";
const reportPageLimit = 20;
const pageLimitRevisionRequired = "Revise the over-limit report.md before checking it again.";

// Undefined leaves unrelated results to their existing classifiers.
function pageLimitFailure(summary, reportSha256, manifestSha256) {
  let record;
  try { record = JSON.parse(summary.output); }
  catch { return undefined; }
  if (record?.checker_code !== pageLimitCode) return undefined;
  const { pdf_pages: pages, max_pdf_pages: limit } = record;
  const digest = /^[a-f0-9]{64}$/u;
  return Object.keys(summary).every((field) => ["ok", "exitCode", "output", "readingCoverage"].includes(field))
    && summary.ok === false && summary.exitCode === 1
    && Object.keys(record).length === 9 && record.status === "fail"
    && Number.isSafeInteger(pages) && pages > reportPageLimit && limit === reportPageLimit
    && record.error === `PDF has ${pages} pages. The limit is ${reportPageLimit}.`
    && Boolean(reportSha256 && manifestSha256)
    && record.report_sha256 === reportSha256 && record.job_manifest_sha256 === manifestSha256
    && typeof record.docx_sha256 === "string" && digest.test(record.docx_sha256)
    && typeof record.pdf_sha256 === "string" && digest.test(record.pdf_sha256);
}

function missingRequiredPlacements(summary, inputs) {
  if (summary.ok !== false || summary.exitCode !== 1 || typeof summary.output !== "string") return false;
  try {
    const failure = JSON.parse(summary.output);
    const details = failure?.checker_details;
    const paths = details?.missing_required_images;
    return failure?.status === "fail"
      && failure.error === "Required images are missing. Duplicate placements do not replace them."
      && Object.keys(details ?? {}).length === 1
      && Array.isArray(paths) && paths.length > 0 && paths.length <= 8
      && new Set(paths).size === paths.length
      && paths.every((path) => typeof path === "string" && /\.(?:png|jpe?g)$/iu.test(path)
        && inputs.some((input) => input.path === path));
  } catch {
    return false;
  }
}

export default function writerPolicy(pi) {
  registerWriterPolicy(pi, process.env);
}

export function registerWriterPolicy(pi, env) {
  const phase = env.PI_WRITER_PHASE;
  const key = env.UPSTAGE_API_KEY;
  if (phase !== "probe" && phase !== "report" || phase === "probe" && key || phase === "report" && !key
      || !/^[a-f0-9]{64}$/u.test(env.PI_WRITER_CONFIG_SHA256 ?? "")) {
    throw new Error("Writer policy environment missing");
  }
  const config = JSON.parse(readChecked(env.PI_WRITER_CONFIG, 4 * 1024 * 1024,
    env.PI_WRITER_CONFIG_SHA256).toString("utf8"));
  const policy = makePolicy(config, { env });
  const nudgeText = correctionPrompt(config.correction);
  const correctionEnabled = phase === "report" && nudgeText !== undefined;
  const draftReview = phase === "report" ? config.draftReview : undefined;
  const trackChecks = correctionEnabled || Boolean(draftReview);
  let lastCheck;
  let lastPassingCheck;
  let reviewStarted = false;
  let reviewBatch;
  let reviewStartCheck;
  let reviewReportHash;
  let reminderUsed = false;
  const failedReviewChecks = new Set();
  let stopped;
  let unsafe = false;
  const overflowedReports = new Set();
  let correctionBlocked = false;
  let corrections = 0;
  function reportHash() {
    try { return sha256(readChecked(join(config.root, "report.md"), limits.report)); }
    catch { return undefined; }
  }
  for (const name of tools) {
    pi.registerTool({ name, label: name, description: descriptions[name], parameters: policy.parameters(name),
      ...(name === "verify_report" ? { promptGuidelines: [verifierGuideline] } : {}),
      async execute(_id, args) {
        const check = trackChecks && name === "verify_report" && args?.action === "check";
        const before = check ? reportHash() : undefined;
        if (check) {
          lastCheck = undefined;
          lastPassingCheck = undefined;
        }
        try {
          if (check && overflowedReports.has(before)) throw new RequiredReadingError(pageLimitRevisionRequired);
          if (reviewBatch?.requiredRead && (check || name === "job_edit")) {
            throw new RequiredReadingError(draftReviewReadBatchError);
          }
          if (check && reviewBatch?.edit) throw new RequiredReadingError(draftReviewEditBatchError);
          const text = policy.execute(name, args, { creditReviewEvidence: !reviewBatch?.draftPending });
          if (draftReview && (name === "job_write" || name === "job_edit")) {
            lastPassingCheck = undefined;
            if (draftReview.reminder && reviewStarted) reviewReportHash = reportHash();
          }
          if (trackChecks && name === "verify_report") {
            const summary = JSON.parse(text);
            const currentCheck = check && before && before === reportHash();
            const passed = draftReview && currentCheck && passedDraftCheck(summary, before, draftReview.manifestSha256);
            if (passed) {
              lastPassingCheck = { checkCallId: _id, reportSha256: before };
            }
            if (draftReview?.reminder && reviewStarted && check && !passed) {
              if (before) failedReviewChecks.add(before);
              if (!currentCheck || summary.ok) unsafe = true;
            }
            const overflow = pageLimitFailure(summary, currentCheck ? before : undefined, draftReview?.manifestSha256);
            if (overflow !== undefined) {
              if (overflow && draftReview) {
                overflowedReports.add(before);
                if (!reviewStarted) correctionBlocked = true;
              } else {
                unsafe = true;
              }
            } else if (currentCheck && correctableCheck(summary, config.correction ?? correctionMode,
              { inputs: config.inputs, reportSha256: before })) {
              if (correctionEnabled && !reviewStarted) lastCheck = { checkCallId: _id, reportSha256: before };
            } else if (!summary.ok) {
              if (draftReview && !reviewStarted && currentCheck && missingRequiredPlacements(summary, config.inputs)) {
                // Only review can recover through a later passing check on the current draft.
                correctionBlocked = true;
              } else {
                unsafe = true;
              }
            }
          }
          return { content: [{ type: "text", text }], details: {} };
        } catch (error) {
          if (trackChecks && name === "verify_report"
              && !(error instanceof RequiredReadingError || error instanceof MissingReportError)) unsafe = true;
          if (error instanceof RequiredReadingError || error instanceof MissingReportError
              || error instanceof JobReadRelativePathError || error instanceof ReportMutationHintError) {
            throw new Error(redactValue(error.message, key));
          }
          throw new Error("Job tool rejected the call or encountered an invalid file");
        }
      },
    });
  }
  pi.on("tool_call", (event) => {
    try { policy.validate(event.toolName, event.input); }
    catch (error) { return { block: true, reason: error instanceof MissingReportError || error instanceof JobReadRelativePathError
      ? redactValue(error.message, key) : "Outside the declared job scope" }; }
  });
  if (key) {
    pi.on("message_end", (event) => {
      if (trackChecks && event.message?.role === "assistant") {
        stopped = event.message.stopReason;
        unsafe ||= !["stop", "toolUse"].includes(stopped);
        if (reviewStarted) {
          const progress = policy.draftReviewProgress();
          const pendingPaths = new Set(progress.next ? ["report.md"] : progress.pendingEvidence?.map(({ path }) => path));
          const calls = event.message.content.filter((block) => block.type === "toolCall");
          reviewBatch = { draftPending: Boolean(progress.next),
            requiredRead: calls.some((call) => call.name === "job_read" && pendingPaths.has(call.arguments?.path)),
            edit: calls.some((call) => call.name === "job_edit" && call.arguments?.path === "report.md") };
        }
      }
      return { message: redactValue(event.message, key) };
    });
    pi.on("tool_result", (event) => ({
      content: redactValue(event.content, key), details: redactValue(event.details, key),
    }));
  }

  let startup;
  let promptReady = false;
  let writerSystem;
  pi.on("session_start", (event, ctx) => {
    startup = undefined;
    promptReady = false;
    writerSystem = undefined;
    const active = [...pi.getActiveTools()].sort();
    const expected = [...tools].sort();
    const observed = { startup: event.reason === "startup", phase, correctCwd: samePath(ctx.cwd, config.root),
      exactTools: JSON.stringify(active) === JSON.stringify(expected), activeTools: active,
      intendedModel: ctx.model?.provider === config.identity.provider && ctx.model?.id === config.identity.model
        && ctx.model?.api === config.identity.api && ctx.model?.baseUrl === config.identity.baseUrl
        && ctx.model?.contextWindow === config.request.contextWindow && ctx.model?.maxTokens === config.request.maxTokens,
      thinking: pi.getThinkingLevel() };
    writeFileSync(join(config.runtime.evidence, phase + "-policy.json"), JSON.stringify(observed), { flag: "wx", mode: 0o600 });
    if (phase === "report") pi.appendEntry("pi-writer-policy", observed);
    startup = observed;
  });
  pi.on("before_agent_start", (event, ctx) => {
    promptReady = false;
    writerSystem = undefined;
    try {
      const expanded = typeof event.prompt === "string" && sha256(event.prompt) === config.expandedPromptSha256;
      const context = event.systemPromptOptions?.contextFiles;
      const startupReady = Boolean(startup?.startup && startup.correctCwd && startup.exactTools
        && startup.intendedModel && startup.thinking === config.thinking);
      const emptyContext = Array.isArray(context) && context.length === 0;
      if (phase === "report" && config.writerSystem) {
        const pin = config.writerSystem;
        const file = readChecked(pin.file, writerSystemLimit, pin.sha256);
        const expected = new TextDecoder("utf-8", { fatal: true }).decode(file);
        const options = event.systemPromptOptions;
        const selected = Array.isArray(options?.selectedTools) && [...options.selectedTools].sort();
        const skills = options?.skills;
        if (sha256(expected) === pin.customPromptSha256 && options?.customPrompt === expected
            && options.forceSystemPrompt === undefined && options.appendSystemPrompt === ""
            && Array.isArray(options.hiddenTools) && options.hiddenTools.length === 0
            && JSON.stringify(selected) === JSON.stringify([...tools].sort())
            && Array.isArray(skills) && skills.length === 1 && skills[0]?.name === pin.skillName
            && typeof event.systemPrompt === "string" && event.systemPrompt.startsWith(expected)
            && sha256(event.systemPrompt) === pin.effectivePromptSha256
            && !event.systemPrompt.includes(key)) {
          writerSystem = { option: writerSystemFlag, sha256: pin.sha256, customPromptSha256: pin.customPromptSha256,
            effectivePromptSha256: sha256(event.systemPrompt) };
        }
      }
      const approved = phase === "report" && startupReady && expanded && emptyContext
        && (!config.writerSystem || Boolean(writerSystem));
      const audit = { expanded, startupReady, emptyContext, approved,
        ...(config.writerSystem ? { writerSystem: writerSystem ?? null } : {}) };
      if (phase !== "report") return;
      if (approved) {
        writeFileSync(join(config.runtime.evidence, "report-prompt.json"), JSON.stringify(audit),
          { flag: "wx", mode: 0o600 });
      }
      pi.appendEntry("pi-writer-prompt", audit);
      promptReady = approved;
    } finally {
      if (!promptReady) {
        unsafe = true;
        ctx.abort();
      }
    }
  });
  pi.on("before_provider_request", (event, ctx) => {
    let allowed = false;
    try {
      const payload = event.payload;
      // Pi's adapter takes a default limit from the catalogue. The OpenCode
      // baseline keeps the same catalogue metadata and leaves the wire unset.
      const { max_tokens: initialLimit, ...wire } = payload ?? {};
      if (config.request.temperature !== undefined) wire.temperature = config.request.temperature;
      const projection = requestProjection(wire);
      const systemPromptSha256 = config.writerSystem ? systemMessageDigest(wire) : undefined;
      const matches = promptReady && Number.isSafeInteger(initialLimit)
        && initialLimit >= 1 && initialLimit <= config.request.maxTokens
        && requestMatches(projection, config.request)
        && (!config.writerSystem || Boolean(writerSystem) && systemPromptSha256 === writerSystem.effectivePromptSha256);
      pi.appendEntry("pi-writer-request", { matches, profile: solarRequestProfile, projection,
        ...(config.writerSystem ? { systemPromptSha256 } : {}) });
      allowed = matches;
      if (allowed) return wire;
    } finally {
      if (!allowed) {
        unsafe = true;
        ctx.abort();
      }
    }
  });
  if (trackChecks) {
    pi.on("agent_before_settle", (event) => {
      if (!promptReady || unsafe || stopped !== "stop" || event.outcome !== "completed"
          || event.continue || event.entries.length) return;
      const current = reportHash();
      if (reviewStarted) {
        if (!draftReview.reminder || reminderUsed || !current || current !== reviewReportHash
            || failedReviewChecks.has(current) || lastPassingCheck?.reportSha256 === current) return;
        const progress = policy.draftReviewProgress();
        if (!progress) return;
        const content = draftReview.evidence === undefined ? draftReviewReminderText
          : draftReviewEvidenceReminderText + "\n" + JSON.stringify(progress.pendingEvidence);
        try { checkInputs({ config, runtime: config.runtime }); }
        catch { unsafe = true; return; }
        if (reportHash() !== current || redactValue(content, key) !== content) return;
        reminderUsed = true;
        return { entries: [{ type: "custom_message", customType: draftReviewReminderType,
          content, display: false,
          details: { reviewCheckCallId: reviewStartCheck, reportSha256: current, ...progress } }], continue: true };
      }
      const reviewReady = draftReview && lastPassingCheck && current === lastPassingCheck.reportSha256;
      const correctionReady = correctionEnabled && !correctionBlocked && corrections < correctionLimit && lastCheck
        && current === lastCheck.reportSha256;
      if (!reviewReady && !correctionReady) return;
      try { checkInputs({ config, runtime: config.runtime }); }
      catch { unsafe = true; return; }
      if (reviewReady) {
        try {
          const content = readDraftReview(config.root, draftReview);
          if (redactValue(content, key) !== content) throw new Error("Draft review instruction contains a credential");
          if (reportHash() !== current) return;
          const evidenceSha256 = policy.beginDraftReview(current);
          reviewStarted = true;
          const details = { ...lastPassingCheck, promptSha256: draftReview.sha256,
            manifestSha256: draftReview.manifestSha256,
            ...(evidenceSha256 === undefined ? {} : { evidenceSha256 }) };
          if (draftReview.reminder) {
            reviewStartCheck = details.checkCallId;
            reviewReportHash = current;
            lastPassingCheck = undefined;
          }
          return { entries: [{ type: "custom_message", customType: draftReviewType, content, display: false, details }],
            continue: true };
        } catch {
          unsafe = true;
          return;
        }
      }
      const details = { ordinal: ++corrections, ...lastCheck };
      lastCheck = undefined;
      return { entries: [...event.entries, { type: "custom_message", customType: correctionType,
        content: nudgeText, display: false, details }], continue: true };
    });
  }
  let last;
  pi.on("provider_stream_event", (event) => {
    for (const field of ["model", "id"]) {
      if (typeof event.data?.[field] !== "string" || !event.data[field] || event.data[field].length > 256) return;
    }
    const fields = redactValue({ responseId: event.data.id, responseModel: event.data.model }, key);
    const signature = JSON.stringify(fields);
    if (signature === last) return;
    last = signature;
    pi.appendEntry("pi-writer-provider", fields);
  });
}
