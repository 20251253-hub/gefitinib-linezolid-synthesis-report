import { spawnSync } from "node:child_process";
import { constants, existsSync, ftruncateSync, readdirSync, writeFileSync } from "node:fs";
import { join } from "node:path";
import { collectEvidence, jsonLines } from "./evidence.mjs";
import { plainDirectory, readChecked, sha256, withCheckedFile } from "./files.mjs";
import { piGeneration } from "./generation.mjs";
import { limits, makePolicy, runVerifier, tools, verifierEnvironment } from "./policy.mjs";
import { checkFreshReportSession, checkInputs, piArgs, piEnvironment, stageJob, verifyPiBinary } from "./prepare.mjs";
import { redactText, redactValue } from "./redaction.mjs";
import { verifyReportReplay } from "./verify-report-replay.mjs";
import { writerSystemLimit } from "./writer-system.mjs";

function runPi(plan, probe, key) {
  const args = piArgs(plan, probe);
  if (key && args.some((arg) => arg.includes(key))) throw new Error("Credential found in Pi arguments");
  const env = piEnvironment(plan, probe);
  if (key) env.UPSTAGE_API_KEY = key;
  return spawnSync(plan.piExecutable, args, { cwd: plan.runtime.job, env, shell: false, windowsHide: true,
    stdio: ["ignore", "pipe", "pipe"], encoding: "utf8", timeout: probe ? 60_000 : 1_800_000,
    maxBuffer: probe ? 1024 * 1024 : 24 * 1024 * 1024 });
}

function checkedStatus(file, limit) {
  return JSON.parse(readChecked(file, limit).toString("utf8"));
}

export function verifyStagedInputs(plan) {
  checkInputs(plan);
  const policy = makePolicy(plan.config, { env: verifierEnvironment(plan.runtime) });
  const result = JSON.parse(policy.execute("verify_report", { action: "verify" }));
  writeFileSync(join(plan.runtime.evidence, "input-verification.json"), JSON.stringify(result, null, 2),
    { flag: "wx", mode: 0o600 });
  if (result.ok !== true) throw new Error("Frozen input verification failed");
  checkInputs(plan);
  return result.ok;
}

// RPC startup with closed stdin and an empty agent and session. No prompt is sent.
export function probeNative(plan) {
  verifyPiBinary(plan.piExecutable);
  checkInputs(plan);
  const result = runPi(plan, true);
  const marker = join(plan.runtime.evidence, "probe-policy.json");
  const policy = existsSync(marker) ? checkedStatus(marker, 32_768) : {};
  const sameTools = JSON.stringify(policy.activeTools) === JSON.stringify([...tools].sort());
  const success = result.status === 0 && policy.startup === true && policy.correctCwd === true
    && policy.phase === "probe" && policy.exactTools === true && sameTools
    && policy.intendedModel === true && policy.thinking === plan.config.thinking;
  const proof = { success, exitCode: result.status, sameTools, policy };
  writeFileSync(join(plan.runtime.evidence, "probe.json"), JSON.stringify(proof, null, 2), { flag: "wx", mode: 0o600 });
  if (!success) {
    writeFileSync(join(plan.runtime.evidence, "probe.stderr"), result.stderr ?? "", { flag: "wx", mode: 0o600 });
    throw new Error("Native Pi tool isolation probe failed");
  }
  return proof;
}

// Only the reviewed bridge calls this. The caller owns the key and gets status only.
function runNativeReport(plan, key) {
  if (typeof key !== "string" || key.length < 12 || key.length > 1024 || /[^\x21-\x7e]/u.test(key)
      || key.startsWith("pi-synthetic-only-")) throw new Error("Write run credential rejected");
  verifyPiBinary(plan.piExecutable);
  checkInputs(plan);
  checkFreshReportSession(plan);
  plainDirectory(plan.runtime.job);
  if (existsSync(join(plan.runtime.job, "report.md"))) throw new Error("Report already exists");
  if (redactText(JSON.stringify(plan.config), key) !== JSON.stringify(plan.config)
      || plan.expandedPrompt.includes(key) || plan.config.writerSystem
      && readChecked(plan.config.writerSystem.file, writerSystemLimit, plan.config.writerSystem.sha256).includes(key)) {
    throw new Error("Credential found in staged job configuration");
  }
  const result = runPi(plan, false, key);
  return finalizeNativeEvidence(plan, key, result);
}

const evidenceErrors = {
  "evidence-write": "EVIDENCE_WRITE_FAILED",
  "input-recheck": "INPUT_RECHECK_FAILED",
  session: "SESSION_EVIDENCE_FAILED",
  "report-check": "REPORT_CHECK_FAILED",
  "report-read": "REPORT_READ_FAILED",
  "report-replay": "REPORT_REPLAY_FAILED",
  provenance: "REPORT_PROVENANCE_FAILED",
  generation: "GENERATION_EVIDENCE_FAILED",
};

// Finalizes a completed process result. It never launches Pi or resolves a credential.
export function finalizeNativeEvidence(plan, key, result) {
  const evidenceFile = (name, text) =>
    writeFileSync(join(plan.runtime.evidence, name), text, { flag: "wx", mode: 0o600 });
  const failure = (phase) => ({ success: false, phase, errorCode: evidenceErrors[phase] });
  let phase = "evidence-write";
  let proof;
  try {
    const stdout = redactText(result.stdout ?? "", key);
    const stderr = redactText(result.stderr ?? "", key);
    evidenceFile("events.jsonl", stdout);
    evidenceFile("stderr.txt", stderr);
    phase = "input-recheck";
    checkInputs(plan);
    phase = "session";
    const files = readdirSync(plan.runtime.sessions);
    if (files.length !== 1 || !files[0].endsWith(".jsonl")) throw new Error("Expected a single fresh session");
    const session = join(plan.runtime.sessions, files[0]);
    const sessionBytes = readChecked(session, 32 * 1024 * 1024);
    const raw = sessionBytes.toString("utf8");
    const safeSession = redactText(raw, key);
    if (safeSession !== raw) {
      // Failure containment for an unexpected record outside the message hook.
      withCheckedFile(session, constants.O_WRONLY, 32 * 1024 * 1024, (fd) => {
        ftruncateSync(fd, 0);
        writeFileSync(fd, safeSession, "utf8");
      });
      throw new Error("Credential was present in an unexpected session record");
    }
    phase = "report-check";
    const checked = runVerifier(plan.config, "check", { env: { SystemRoot: process.env.SystemRoot,
      UPSTAGE_API_KEY: key } });
    phase = "input-recheck";
    checkInputs(plan);
    phase = "report-read";
    const report = readChecked(join(plan.runtime.job, "report.md"), limits.report);
    if (report.includes(key)) throw new Error("Unexpected credential in report");
    phase = "evidence-write";
    evidenceFile("report-check.json", JSON.stringify(checked, null, 2));
    phase = "report-replay";
    const replay = verifyReportReplay(sessionBytes, Buffer.from(stdout, "utf8"), report,
      { draftReview: plan.config.draftReview, inputRoot: plan.config.root, inputs: plan.config.inputs });
    phase = "evidence-write";
    evidenceFile("report-replay.json", JSON.stringify(replay, null, 2));
    phase = "report-check";
    const checkedReport = checked.ok === true ? JSON.parse(checked.output) : null;
    const checkMatches = checkedReport?.report_sha256 === replay.reportSha256;
    phase = "provenance";
    proof = { ...collectEvidence({ transcript: jsonLines(safeSession), events: jsonLines(stdout),
      expectedExpandedPrompt: plan.expandedPrompt, thinking: plan.config.thinking, request: plan.config.request, exitCode: result.status,
      checked: checkMatches && !result.error, correction: plan.config.correction,
      writerSystem: plan.config.writerSystem, draftReview: plan.config.draftReview, draftReviewReplay: replay.draftReview,
      inputs: plan.config.inputs }), reportReplay: replay };
    if (proof.success) {
      phase = "generation";
      const generation = piGeneration({ proof, replay, checked: checkedReport,
        inputs: plan.config.inputs, sessionFile: files[0] });
      writeFileSync(join(plan.run, "generation.json"), JSON.stringify(generation, null, 2), { flag: "wx", mode: 0o600 });
    } else {
      Object.assign(proof, failure(checkMatches ? "provenance" : "report-check"));
    }
  } catch {
    proof = { ...failure(phase), exitCode: result.status, evidenceComplete: false };
  }
  try {
    evidenceFile("result.json", JSON.stringify(redactValue(proof, key), null, 2));
  } catch {
    return failure("evidence-write");
  }
  return proof.success ? { success: true, phase: "report" } : failure(proof.phase);
}

// Importing this module is inert. A reviewed OpenCode plugin must invoke this
// entry point with a frozen plan approved for a real read-only resolution.
export async function runReviewedBridge(ctx, spec, approval) {
  const frozenSpec = JSON.stringify(spec);
  if (approval?.mode !== "approved-real-readonly" || typeof frozenSpec !== "string"
      || approval.reviewedSpecSha256 !== sha256(frozenSpec) || ctx?.app?.version !== "2.0.18") {
    throw new Error("Reviewed real bridge activation required");
  }
  let plan;
  let phase = "stage";
  const errors = {
    stage: "STAGE_FAILED", arguments: "ARGUMENTS_FAILED", verify: "INPUT_VERIFY_FAILED",
    probe: "PI_PROBE_FAILED", resolve: "KEY_RESOLUTION_FAILED", report: "PI_REPORT_FAILED",
  };
  try {
    plan = stageJob(JSON.parse(frozenSpec));
    phase = "arguments";
    piArgs(plan);
    phase = "verify";
    verifyStagedInputs(plan);
    phase = "probe";
    probeNative(plan);
    phase = "resolve";
    const connections = ctx.integration.connection;
    const connection = await connections.active("upstage");
    if (connection?.type !== "credential" || connection.method !== "key") {
      return { success: false, phase, errorCode: "SAVED_KEY_UNAVAILABLE", run: plan.run };
    }
    const credential = await connections.resolve(connection);
    if (credential?.type !== "key") return { success: false, phase, errorCode: "SAVED_KEY_UNAVAILABLE", run: plan.run };
    phase = "report";
    return { ...runNativeReport(plan, credential.key), run: plan.run };
  } catch {
    return { success: false, phase, errorCode: errors[phase], ...(plan ? { run: plan.run } : {}) };
  }
}
