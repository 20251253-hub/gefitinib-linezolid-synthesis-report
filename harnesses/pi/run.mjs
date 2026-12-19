import { spawnSync } from "node:child_process";
import { constants, mkdirSync, readdirSync, readFileSync, writeFileSync } from "node:fs";
import { dirname, isAbsolute, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { parseArgs } from "node:util";
import { inputName, inside, plainDirectory, plainFile, readChecked, samePath, scopedFile, sha256,
  withCheckedFile } from "./files.mjs";
import { launchReviewedPrivate } from "./launch-private.mjs";
import { verifyStagedInputs } from "./native.mjs";
import { limits } from "./policy.mjs";
import { setPrivateWindowsDirectory, stageJob, verifyPiBinary } from "./prepare.mjs";
import { solarBaseUrl, solarContextWindow, solarOutputLimit, validTemperature } from "./request.mjs";
import { correctionMode } from "./correction.mjs";
import { writerSystemLimit, writerSystemPin } from "./writer-system.mjs";
import { draftReviewPath, ReviewEvidencePinError, reviewEvidencePins, reviewEvidenceVersion } from "./draft-review.mjs";
import { wholeReportLinePaging } from "./pagination.mjs";

const here = dirname(fileURLToPath(import.meta.url));
const scripts = resolve(here, "../../scripts");
const manifestName = "job-manifest.json";
const promptName = "comparison-prompt.txt";
const bundled = ["verify_job.py", "export_temporary_pdf.ps1", "word_window_pid.ps1", "public/__init__.py"];
const publicScripts = ["check_report.py", "export_report.py", "verify_solar_inputs.py", "prepare_solar_job.py",
  "prepare_combined_solar_job.py", "validate_evidence.py", "condition_display.py"];
const required = ["pi-exe", "opencode-exe", "python", "job", "prompt", "out"];
const usage = "node harnesses/pi/run.mjs --pi-exe FILE --opencode-exe FILE --python FILE --job DIR "
  + "--prompt FILE --out NEW_DIR [--opencode-db FILE] [--thinking high|off] [--temperature NUMBER (0–2)] "
  + "[--correct-markdown] [--writer-system] [--review-draft DECLARED_REFERENCE] [--review-reminder] [--review-evidence] [--run]";

class UsageError extends Error {}

export function parseCli(args) {
  const options = Object.fromEntries([...required, "opencode-db", "thinking", "temperature", "review-draft"]
    .map((name) => [name, { type: "string" }]));
  const { values, tokens } = parseArgs({ args, options: { ...options, run: { type: "boolean" }, "correct-markdown": { type: "boolean" },
    "writer-system": { type: "boolean" }, "review-reminder": { type: "boolean" }, "review-evidence": { type: "boolean" },
    help: { type: "boolean", short: "h" } }, tokens: true });
  if (values.help) return values;
  if (new Set(tokens.map((token) => token.name)).size !== tokens.length
      || required.some((name) => !values[name]) || values["opencode-db"] === ""
      || !["high", "off"].includes(values.thinking ?? "high")
      || values["review-draft"] !== undefined && !draftReviewPath(values["review-draft"])
      || (values["review-reminder"] || values["review-evidence"]) && !values["review-draft"]) throw new UsageError(usage);
  const { temperature, ...pathsAndFlags } = values;
  const parsed = { ...pathsAndFlags, thinking: values.thinking ?? "high", run: values.run === true };
  if (temperature !== undefined) {
    const number = Number(temperature);
    if (!/^[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:e[+-]?\d+)?$/iu.test(temperature) || !validTemperature(number)) {
      throw new UsageError("--temperature must be a finite decimal number from 0 to 2");
    }
    parsed.temperature = number;
  }
  return parsed;
}

export function databaseFromPaths(stdout) {
  const rows = stdout.split(/\r?\n/u).filter((line) => /^db(?:\s|$)/u.test(line));
  const path = rows[0]?.match(/^db[ \t]+(.+)$/u)?.[1];
  if (rows.length !== 1 || !path || !isAbsolute(path) || /[\x00-\x1f]/u.test(path)) {
    throw new UsageError("Could not identify one absolute database path in OpenCode debug paths");
  }
  return path;
}

function opencodeMetadata(executable, args) {
  const env = Object.fromEntries(Object.entries(process.env).filter(([name]) => !/upstage.*(?:key|token)/iu.test(name)));
  const result = spawnSync(executable, args, { env, encoding: "utf8", shell: false, timeout: 45_000,
    stdio: ["ignore", "pipe", "pipe"], maxBuffer: 64 * 1024, windowsHide: true });
  if (result.status !== 0 || result.error) throw new UsageError("OpenCode metadata command failed");
  return result.stdout;
}

export function snapshotInputs(job) {
  if (readdirSync(job).some((name) => name.toLowerCase() === "report.md")) {
    throw new UsageError("Use a prepared job with no existing report.md");
  }
  const manifest = readChecked(scopedFile(job, manifestName), 2 * 1024 * 1024);
  const parsed = JSON.parse(new TextDecoder("utf-8", { fatal: true }).decode(manifest));
  const inventory = parsed?.files;
  if (!["solar-report-job", "combined-solar-report-job"].includes(parsed?.format)
      || parsed.schema_version !== 1 || parsed.status !== "prepared"
      || !inventory || typeof inventory !== "object" || Array.isArray(inventory)
      || !Object.hasOwn(inventory, parsed.skill)) throw new UsageError("Expected a prepared version 1 Solar job");
  const entries = Object.entries(inventory);
  if (!entries.length || entries.length >= limits.manifestFiles) throw new UsageError("Input file count exceeds Pi limits");
  const prefixes = new Map();
  let total = manifest.length;
  const files = entries.map(([path, expected]) => {
    const parts = inputName(path).split("/");
    for (let length = 1; length <= parts.length; length++) {
      const prefix = parts.slice(0, length).join("/");
      const key = prefix.toLowerCase();
      if ([manifestName, promptName].includes(key) || prefixes.has(key) && prefixes.get(key) !== prefix) {
        throw new UsageError("Invalid or case-ambiguous input inventory");
      }
      prefixes.set(key, prefix);
    }
    if (!expected || !Number.isSafeInteger(expected.bytes) || expected.bytes < 0
        || typeof expected.sha256 !== "string" || !/^[a-f0-9]{64}$/iu.test(expected.sha256)) {
      throw new UsageError("Invalid input byte count or SHA-256");
    }
    total += expected.bytes;
    if (total > limits.manifestBytes) throw new UsageError("Input inventory exceeds Pi byte limit");
    const bytes = readChecked(scopedFile(job, path), limits.input, expected.sha256.toLowerCase());
    if (bytes.length !== expected.bytes) throw new UsageError("Input byte count does not match manifest");
    return { path, bytes, sha256: sha256(bytes) };
  });
  return { skill: parsed.skill, files: [{ path: manifestName, bytes: manifest, sha256: sha256(manifest) }, ...files] };
}

function freezeFile(root, path, bytes) {
  const target = join(root, path);
  mkdirSync(dirname(target), { recursive: true, mode: 0o700 });
  writeFileSync(target, bytes, { flag: "wx", mode: 0o400 });
  return { path, sha256: sha256(bytes) };
}

export async function runComparison(options) {
  if (process.platform !== "win32") throw new UsageError("This harness requires Windows x64");
  const job = plainDirectory(resolve(options.job));
  const out = resolve(options.out);
  plainDirectory(dirname(out));
  if (samePath(job, out) || inside(job, out)) throw new UsageError("Choose a new output directory outside the job");
  const piExe = resolve(options["pi-exe"]);
  const opencodeExe = resolve(options["opencode-exe"]);
  const python = resolve(options.python);
  verifyPiBinary(piExe);
  plainFile(opencodeExe, true);
  const pythonSha256 = withCheckedFile(python, constants.O_RDONLY, 16 * 1024 * 1024,
    (fd) => sha256(readFileSync(fd)), true);
  const profile = ["USERPROFILE", "APPDATA", "LOCALAPPDATA"].map((name) => {
    const path = process.env[name];
    if (!path) throw new UsageError("Current Windows profile directories are required");
    return plainDirectory(path);
  });
  if (opencodeMetadata(opencodeExe, ["--version"]).trim() !== "opencode v2.0.18") {
    throw new UsageError("Expected native OpenCode 2.0.18");
  }
  const database = options["opencode-db"] ? resolve(options["opencode-db"])
    : databaseFromPaths(opencodeMetadata(opencodeExe, ["debug", "paths"]));
  plainFile(database);
  const prompt = readChecked(resolve(options.prompt), 40_000);
  const writerSystem = options["writer-system"] === true
    ? writerSystemPin(readChecked(scopedFile(here, "scientific-writer-system.md"), writerSystemLimit)) : undefined;
  const { skill, files } = snapshotInputs(job);
  const reviewPath = options["review-draft"];
  const draftReview = reviewPath === undefined ? undefined : files.find(({ path }) => path === reviewPath);
  if (reviewPath !== undefined && !draftReview) throw new UsageError("Draft review reference is not declared");
  const reviewEvidence = options["review-evidence"] === true ? reviewEvidenceVersion : undefined;
  if (reviewEvidence !== undefined) {
    if (!draftReview) throw new UsageError("Review evidence requires draft review");
    reviewEvidencePins(reviewEvidence, JSON.parse(files[0].bytes.toString("utf8")), files);
  }

  mkdirSync(out, { mode: 0o700 });
  setPrivateWindowsDirectory(out);
  const sourceRoot = join(out, "inputs");
  const runRoot = join(out, "runs");
  const helperRoot = join(out, "verifier-source");
  mkdirSync(runRoot, { mode: 0o700 });
  const stagedPrompt = freezeFile(sourceRoot, promptName, prompt);
  const inputs = files.map(({ path, bytes }) => freezeFile(sourceRoot, path, bytes));
  const [helper, ...deps] = bundled.map((path) =>
    freezeFile(helperRoot, path, readChecked(scopedFile(join(here, "verifier"), path), 4 * 1024 * 1024)));
  for (const name of publicScripts) {
    deps.push(freezeFile(helperRoot, "public/" + name, readChecked(scopedFile(scripts, name), 4 * 1024 * 1024)));
  }
  const spec = { sourceRoot, runRoot, piExe, inputs, skill, prompt: stagedPrompt, thinking: options.thinking,
    ...(options["correct-markdown"] === true ? { correction: correctionMode } : {}),
    ...(writerSystem === undefined ? {} : { writerSystem }),
    ...(draftReview === undefined ? {} : { draftReview: { path: draftReview.path, sha256: draftReview.sha256,
      ...(options["review-reminder"] === true ? { reminder: true } : {}),
      ...(reviewEvidence === undefined ? {} : { evidence: reviewEvidence, paging: wholeReportLinePaging }) } }),
    request: { baseUrl: solarBaseUrl, contextWindow: solarContextWindow, maxTokens: solarOutputLimit,
      reasoningEffort: options.thinking === "high" ? "high" : null,
      ...(options.temperature === undefined ? {} : { temperature: options.temperature }) },
    verifier: { python, pythonSha256, helper: join(helperRoot, helper.path), helperSha256: helper.sha256,
      dependencies: deps, args: { verify: ["verify"], check: ["check", "--word-profile", ...profile] } } };
  const specBytes = JSON.stringify(spec);
  const specPath = join(out, "reviewed-spec.json");
  const specSha256 = sha256(specBytes);
  writeFileSync(specPath, specBytes, { flag: "wx", mode: 0o600 });
  if (options.run) return { mode: "live", specSha256, ...await launchReviewedPrivate(specPath, specSha256, database, opencodeExe) };
  const plan = stageJob(spec);
  verifyStagedInputs(plan);
  return { mode: "prepare-only", specSha256, success: true, run: plan.run, declaredFiles: files.length - 1 };
}

if (process.argv[1] && samePath(resolve(process.argv[1]), fileURLToPath(import.meta.url))) {
  try {
    const options = parseCli(process.argv.slice(2));
    if (options.help) console.log(usage);
    else {
      const result = await runComparison(options);
      console.log(JSON.stringify(result));
      process.exitCode = result.success ? 0 : 1;
    }
  } catch (error) {
    console.error(error instanceof UsageError || error instanceof ReviewEvidencePinError ? error.message
      : error.code === "EEXIST" ? "Output directory must be new"
      : error.code?.startsWith("ERR_PARSE_ARGS") || error.code === "ERR_INVALID_ARG_VALUE" ? usage
      : "Pi comparison failed. Check local prerequisites and any saved run evidence.");
    process.exitCode = 1;
  }
}
