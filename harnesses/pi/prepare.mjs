import { spawnSync } from "node:child_process";
import { chmodSync, mkdirSync, mkdtempSync, readdirSync, writeFileSync } from "node:fs";
import { basename, dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { checkPinnedExecutable, inputName, inside, plainDirectory, readChecked, relativeFile, plainFile, samePath, scopedFile, sha256 } from "./files.mjs";
import { limits, tools, verifierEnvironment } from "./policy.mjs";
import { solarBaseUrl, solarContextWindow, solarOutputLimit, validTemperature } from "./request.mjs";
import { correctionPrompt } from "./correction.mjs";
import { reviewedWriterSystem, writerSystemDigest, writerSystemFlag, writerSystemLimit } from "./writer-system.mjs";
import { draftReviewPath, draftReviewText, reviewEvidencePins, validDraftReviewPaging } from "./draft-review.mjs";

const here = plainDirectory(dirname(fileURLToPath(import.meta.url)));
export const identity = Object.freeze({ provider: "upstage-direct", model: "solar-pro4", api: "openai-completions" });
const thinkingLevels = ["off", "minimal", "low", "medium", "high", "xhigh", "max"];
const enabledEfforts = ["low", "medium", "high", "xhigh", "max"];
const compat = Object.freeze({ maxTokensField: "max_tokens", supportsStore: false, supportsUsageInStreaming: true,
  promptCacheKeyMode: "enabled", supportsReasoningEffort: true, thinkingFormat: "openai" });
export const piSha256 = "f7b0c9ed605d2f38b80c7282f63c8828e43c7c21fb5451050a3ff37288b7aae0";

function requireDigest(value) {
  if (typeof value !== "string" || !/^[a-f0-9]{64}$/u.test(value)) throw new Error("Expected a SHA-256 digest");
  return value;
}

function reviewedRequest(spec) {
  const request = spec.request;
  if (!thinkingLevels.includes(spec.thinking) || !request || request.baseUrl !== solarBaseUrl
      || request.contextWindow !== solarContextWindow || request.maxTokens !== solarOutputLimit
      || !(spec.thinking === "off" ? [null, "none", "minimal"] : enabledEfforts).includes(request.reasoningEffort)) {
    throw new Error("Expected reviewed endpoint, token limits, and provider reasoning effort");
  }
  if (request.temperature !== undefined && !validTemperature(request.temperature)) {
    throw new Error("Expected reviewed temperature from 0 to 2");
  }
  return { baseUrl: request.baseUrl, contextWindow: request.contextWindow,
    maxTokens: request.maxTokens, reasoningEffort: request.reasoningEffort,
    ...(request.temperature === undefined ? {} : { temperature: request.temperature }) };
}

function member(root, item, limit = limits.input) {
  const name = inputName(item.path);
  return readChecked(scopedFile(root, name), limit, requireDigest(item.sha256));
}

export function setPrivateWindowsDirectory(path) {
  if (process.platform !== "win32") return;
  const system = process.env.SystemRoot ?? process.env.SYSTEMROOT;
  if (!system) throw new Error("Windows system path unavailable");
  const systemDir = join(system, "System32");
  const options = { encoding: "utf8", windowsHide: true, timeout: 5000,
    env: { SystemRoot: system, WINDIR: system }, stdio: ["ignore", "pipe", "pipe"] };
  const owner = spawnSync(join(systemDir, "whoami.exe"), ["/user", "/fo", "csv", "/nh"], options);
  const sid = owner.stdout?.match(/"((?:S-\d+)(?:-\d+)+)"\s*$/u)?.[1];
  if (owner.status !== 0 || !sid) throw new Error("Unable to establish private run directory");
  const access = spawnSync(join(systemDir, "icacls.exe"), [path, "/inheritance:r", "/grant:r", "*" + sid + ":(OI)(CI)F"], options);
  if (access.status !== 0) throw new Error("Unable to set private run access");
}

export function verifyPiBinary(executable) {
  checkPinnedExecutable(executable, 150 * 1024 * 1024, piSha256);
}

export function stageJob(spec) {
  if (spec.correction !== undefined && correctionPrompt(spec.correction) === undefined) throw new Error("Invalid reviewed correction mode");
  const source = plainDirectory(spec.sourceRoot);
  const runs = plainDirectory(spec.runRoot);
  plainFile(spec.piExe, true);
  if (samePath(source, runs) || inside(runs, source)) throw new Error("Previous run directory cannot be a source");
  if (!Array.isArray(spec.inputs) || !spec.inputs.length || spec.inputs.length > limits.manifestFiles) {
    throw new Error("Invalid input manifest size");
  }
  const request = reviewedRequest(spec);
  const authorPrompt = spec.writerSystem === undefined ? undefined : reviewedWriterSystem(spec.writerSystem);

  const seen = new Set();
  let total = 0;
  const inputs = spec.inputs.map((item) => {
    const path = inputName(item.path);
    const canonicalSource = scopedFile(source, path);
    if (inside(runs, canonicalSource) || seen.has(path.toLowerCase())) throw new Error("Forbidden or duplicate input");
    seen.add(path.toLowerCase());
    const bytes = member(source, item);
    total += bytes.length;
    if (total > limits.manifestBytes) throw new Error("Input manifest exceeds byte budget");
    return { path, sha256: item.sha256, bytes };
  });
  let draftReview;
  if (spec.draftReview !== undefined) {
    const review = spec.draftReview;
    if (!draftReviewPath(review?.path)) throw new Error("Expected a declared draft review reference path");
    if (review.reminder !== undefined && review.reminder !== true) throw new Error("Invalid draft review reminder opt-in");
    if (!validDraftReviewPaging(review)) throw new Error("Invalid reviewed draft paging mode");
    const file = inputs.find(({ path }) => path === review.path && path !== "job-manifest.json");
    const manifest = inputs.find(({ path }) => path === "job-manifest.json");
    const job = manifest && JSON.parse(manifest.bytes.toString("utf8"));
    const declared = job?.files?.[review.path];
    if (!file || file.sha256 !== review.sha256 || declared?.sha256 !== file.sha256 || declared.bytes !== file.bytes.length) {
      throw new Error("Draft review reference differs from the reviewed job manifest");
    }
    draftReviewText(file.bytes);
    reviewEvidencePins(review.evidence, job, inputs);
    draftReview = { path: file.path, sha256: file.sha256, manifestSha256: manifest.sha256,
      ...(review.reminder === true ? { reminder: true } : {}),
      ...(review.evidence === undefined ? {} : { evidence: review.evidence }),
      ...(review.paging === undefined ? {} : { paging: review.paging }) };
  }

  const canonicalPrompt = scopedFile(source, inputName(spec.prompt.path));
  if (inside(runs, canonicalPrompt)) throw new Error("Previous run directory cannot supply the prompt");
  const prompt = new TextDecoder("utf-8", { fatal: true }).decode(member(source, spec.prompt, 40_000));
  const skill = inputs.find((entry) => entry.path === spec.skill);
  // Pi normalizes skill text before stripping frontmatter. Staging and argv
  // still use the original skill and prompt bytes.
  const skillText = skill?.bytes.toString("utf8").replace(/^\uFEFF/u, "").replace(/\r\n?/gu, "\n");
  const frontmatter = skillText?.match(/^---\n([\s\S]*?)\n---(?:\n|$)/u);
  const skillName = frontmatter?.[1].match(/^name:\s*["']?([a-zA-Z0-9_-]+)["']?\s*$/mu)?.[1];
  if (!skillName || !prompt.trim() || !skill.path.endsWith("/SKILL.md") && skill.path !== "SKILL.md") {
    throw new Error("Expected the declared canonical SKILL.md and prompt");
  }

  const v = spec.verifier;
  checkPinnedExecutable(v.python, 16 * 1024 * 1024, requireDigest(v.pythonSha256));
  if (!v.python.toLowerCase().endsWith("python.exe") || !v.helper.toLowerCase().endsWith(".py")
      || inside(runs, v.helper) || inside(runs, v.python)) throw new Error("Expected the reviewed Python helper");
  const helperName = relativeFile(basename(v.helper));
  const verifierSources = [{ path: helperName, sha256: v.helperSha256,
    bytes: readChecked(v.helper, 4 * 1024 * 1024, requireDigest(v.helperSha256)) }];
  const helperRoot = plainDirectory(dirname(v.helper));
  const dependencies = v.dependencies ?? [];
  if (!Array.isArray(dependencies) || dependencies.length > 32) throw new Error("Invalid verifier dependency inventory");
  const helperNames = new Set([helperName.toLowerCase()]);
  for (const dependency of dependencies) {
    const path = relativeFile(dependency.path);
    if (helperNames.has(path.toLowerCase())) throw new Error("Duplicate verifier dependency");
    helperNames.add(path.toLowerCase());
    const file = scopedFile(helperRoot, path);
    verifierSources.push({ path, sha256: dependency.sha256,
      bytes: readChecked(file, 4 * 1024 * 1024, requireDigest(dependency.sha256)) });
  }
  const args = {};
  for (const action of ["verify", "check"]) {
    if (!Array.isArray(v.args[action]) || v.args[action].length > 40 || v.args[action].some((value) =>
      typeof value !== "string" || value.length > 500 || /[\x00-\x1f]/u.test(value))) {
      throw new Error("Expected reviewed fixed verifier arguments");
    }
    args[action] = [...v.args[action]];
  }

  const run = mkdtempSync(join(runs, "job-"));
  setPrivateWindowsDirectory(run);
  const roots = ["agent", "sessions", "home", "temp", "appdata", "localappdata", "data", "config", "cache", "state"];
  const runtime = Object.fromEntries(["job", "evidence", "verifier", ...roots, ...roots.map((name) => "probe-" + name)]
    .map((name) => [name, join(run, name)]));
  for (const path of Object.values(runtime)) mkdirSync(path, { mode: 0o700 });
  let writerSystem;
  if (authorPrompt) {
    const file = join(runtime.evidence, "writer-system.md");
    writeFileSync(file, authorPrompt.bytes, { flag: "wx", mode: 0o444 });
    writerSystem = { file, sha256: spec.writerSystem.sha256, customPromptSha256: authorPrompt.customPromptSha256, skillName,
      effectivePromptSha256: writerSystemDigest(new TextDecoder("utf-8", { fatal: true }).decode(authorPrompt.bytes), runtime.job) };
  }
  for (const [targetRoot, sources] of [[runtime.job, inputs], [runtime.verifier, verifierSources]]) {
    for (const item of sources) {
      const target = join(targetRoot, item.path);
      mkdirSync(dirname(target), { recursive: true, mode: 0o700 });
      writeFileSync(target, item.bytes, { flag: "wx", mode: 0o444 });
      chmodSync(target, 0o444);
    }
  }
  const skillPath = scopedFile(runtime.job, skill.path);
  const skillBody = skillText.slice(frontmatter[0].length).trim();
  const expandedPrompt = '<skill name="' + skillName + '" location="' + skillPath + '">\nReferences are relative to '
    + dirname(skillPath) + ".\n\n" + skillBody + "\n</skill>\n\n" + prompt.trim();
  const config = { root: runtime.job, runtime,
    inputs: inputs.map(({ path, sha256 }) => ({ path, sha256 })),
    verifier: { python: v.python, pythonSha256: v.pythonSha256,
      helper: join(runtime.verifier, helperName), helperSha256: v.helperSha256,
      dependencies: verifierSources.slice(1).map(({ path, sha256 }) => ({ file: join(runtime.verifier, path), sha256 })), args },
    thinking: spec.thinking, expandedPromptSha256: sha256(expandedPrompt),
    ...(spec.correction === undefined ? {} : { correction: spec.correction }),
    ...(writerSystem === undefined ? {} : { writerSystem }),
    ...(draftReview === undefined ? {} : { draftReview }),
    identity: { ...identity, baseUrl: request.baseUrl }, request };
  const configPath = join(runtime.evidence, "policy.json");
  const settings = { compaction: { enabled: false }, retry: { enabled: false } };
  for (const agent of [runtime.agent, runtime["probe-agent"]]) {
    writeFileSync(join(agent, "settings.json"), JSON.stringify(settings), { flag: "wx" });
    writeFileSync(join(agent, "models.json"), JSON.stringify({ providers: { [identity.provider]: {
      baseUrl: request.baseUrl, api: identity.api, apiKey: "$UPSTAGE_API_KEY", models: [{
        id: identity.model, contextWindow: request.contextWindow, maxTokens: request.maxTokens, compat,
        reasoning: spec.thinking !== "off" || request.reasoningEffort !== null,
        thinkingLevelMap: { [spec.thinking]: request.reasoningEffort },
      }],
    } } }), { flag: "wx" });
  }
  const configBytes = JSON.stringify(config);
  writeFileSync(configPath, configBytes, { flag: "wx", mode: 0o600 });
  return { run, runtime, piExecutable: spec.piExe, config, configPath, configSha256: sha256(configBytes), skillPath, expandedPrompt,
    promptArg: "/skill:" + skillName + " " + prompt, specSha256: sha256(JSON.stringify(spec)) };
}

export function piEnvironment(plan, probe = false) {
  const roots = ["home", "temp", "appdata", "localappdata", "data", "config", "cache", "state", "agent"];
  const runtime = Object.fromEntries(roots.map((name) => [name, plan.runtime[(probe ? "probe-" : "") + name]]));
  return { ...verifierEnvironment(runtime), XDG_DATA_HOME: runtime.data, XDG_CONFIG_HOME: runtime.config,
    XDG_CACHE_HOME: runtime.cache, XDG_STATE_HOME: runtime.state, PI_OFFLINE: "1", CI: "1",
    PI_CODING_AGENT_DIR: runtime.agent,
    PI_WRITER_CONFIG: plan.configPath, PI_WRITER_CONFIG_SHA256: plan.configSha256,
    PI_WRITER_PHASE: probe ? "probe" : "report" };
}

export function piArgs(plan, probe = false) {
  const args = ["--agent-dir", probe ? plan.runtime["probe-agent"] : plan.runtime.agent,
    "--session-dir", probe ? plan.runtime["probe-sessions"] : plan.runtime.sessions,
    "--offline", "--no-approve", "--no-context-files", "--no-extensions", "--extension", join(here, "extension.mjs"),
    "--no-skills", "--skill", plan.skillPath, "--no-prompt-templates", "--no-themes", "--no-mcp",
    "--no-builtin-tools", "--tools", tools.join(","), "--provider", identity.provider,
    "--model", identity.model, "--thinking", plan.config.thinking, "--mode", probe ? "rpc" : "json"];
  if (!probe) {
    if (plan.config.writerSystem) {
      const file = scopedFile(plan.runtime.evidence, "writer-system.md");
      if (!samePath(file, plan.config.writerSystem.file)) throw new Error("Unexpected writer system prompt path");
      readChecked(file, writerSystemLimit, plan.config.writerSystem.sha256);
      args.push(writerSystemFlag, file);
    }
    args.push("--", plan.promptArg);
  }
  if (args.map((value) => JSON.stringify(value)).join(" ").length > 29_000) throw new Error("Windows argument budget exceeded");
  return args;
}

export function checkInputs(plan) {
  for (const { path, sha256 } of plan.config.inputs) {
    readChecked(scopedFile(plan.runtime.job, path), limits.input, sha256);
  }
}

export function checkFreshReportSession(plan) {
  if (readdirSync(plan.runtime.sessions).length !== 0) throw new Error("Report session directory is not empty");
}
