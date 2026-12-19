import { constants, existsSync, ftruncateSync, readFileSync, writeFileSync, writeSync } from "node:fs";
import { join, win32 } from "node:path";
import { spawnSync } from "node:child_process";
import { fileURLToPath } from "node:url";
import { checkPinnedExecutable, inputName, plainDirectory, plainFile, readChecked, scopedFile, sha256, withCheckedFile } from "./files.mjs";
import { boundText, maxReadLines, textPage } from "./pagination.mjs";
import { redactText } from "./redaction.mjs";
import { pendingReviewEvidence, reviewEvidencePins, validDraftReviewPaging } from "./draft-review.mjs";

export const tools = Object.freeze(["job_read", "job_glob", "job_grep", "job_write", "job_edit", "verify_report"]);
export const limits = Object.freeze({ input: 64 * 1024 * 1024, manifestFiles: 512, manifestBytes: 128 * 1024 * 1024,
  report: 512 * 1024, output: 24 * 1024, verifierMs: 120_000 });
export const verifierEntry = fileURLToPath(new URL("./verifier-entry.py", import.meta.url));
const verifierEntrySha256 = "c9604b96774650854279ce9b9fed91aead439258c97b8680048706362baa1ef5";
const bounded = (text) => boundText(text, limits.output);
const asText = (bytes) => new TextDecoder("utf-8", { fatal: true }).decode(bytes);
export class RequiredReadingError extends Error {}
export class MissingReportError extends Error {}
export class JobReadRelativePathError extends Error {}
export class ReportMutationHintError extends Error {}
const missingReportMessage = 'report.md does not exist. A rejected job_write creates no file. Complete required reads, then call job_write with the full report. Only after "Created report.md" may you edit or check it.';
const pagination = {
  offset: { type: "integer", minimum: 0, maximum: limits.input },
  limit: { type: "integer", minimum: 1, maximum: maxReadLines },
  column: { type: "integer", minimum: 0, maximum: limits.input },
};

function pendingDraftReadHint({ offset, column }) {
  const args = JSON.stringify({ path: "report.md", offset, column });
  return `Call job_read(${args}) next. Only a read starting at the pending cursor advances it. `
    + "Restarting can reach the end without advancing the pending cursor. Follow each returned next cursor until it is null.";
}

function globMatcher(pattern = "**") {
  if (typeof pattern !== "string" || !pattern || pattern.length > 180
      || pattern.split("/").some((part) => !part || part === "." || part === ".." || /[\\:\x00-\x1f]/u.test(part))) {
    throw new Error("Invalid manifest glob");
  }
  const parts = pattern.split("/");
  function matches(tokens, chars, star, canMatch) {
    let previous = [true, ...Array(chars.length).fill(false)];
    for (const token of tokens) {
      const next = [token === star && previous[0]];
      for (let j = 1; j <= chars.length; j++) {
        next[j] = token === star ? previous[j] || next[j - 1] : previous[j - 1] && canMatch(token, chars[j - 1]);
      }
      previous = next;
    }
    return previous[chars.length];
  }
  return (name) => matches(parts, name.split("/"), "**", (part, segment) =>
    matches([...part], [...segment], "*", (char, candidate) => char === "?" || char === candidate));
}

export function verifierEnvironment(runtime, env = process.env) {
  const root = env.SystemRoot ?? env.SYSTEMROOT;
  const system = root && join(root, "System32");
  return {
    ...(root ? { SystemRoot: root, WINDIR: root,
      Path: [system, join(system, "WindowsPowerShell", "v1.0")].join(";") } : {}),
    HOME: runtime.home, USERPROFILE: runtime.home, APPDATA: runtime.appdata,
    LOCALAPPDATA: runtime.localappdata, TMP: runtime.temp, TEMP: runtime.temp,
    NO_COLOR: "1",
  };
}

// Independent verifier has no writer-session read history. It still pins every
// executable/dependency and uses only the fixed verifier actions.
export function runVerifier(config, action, { env = process.env, spawn = spawnSync } = {}) {
  if (!["verify", "check"].includes(action)) throw new Error("Verifier action denied");
  const root = plainDirectory(config.root);
  if (action === "check") {
    if (!existsSync(join(root, "report.md"))) throw new MissingReportError(missingReportMessage);
    plainFile(join(root, "report.md"));
  }
  const v = config.verifier;
  readChecked(v.helper, 4 * 1024 * 1024, v.helperSha256);
  for (const dependency of v.dependencies ?? []) {
    readChecked(dependency.file, 4 * 1024 * 1024, dependency.sha256);
  }
  readChecked(verifierEntry, 16 * 1024, verifierEntrySha256);
  checkPinnedExecutable(v.python, 16 * 1024 * 1024, v.pythonSha256);
  const result = spawn(v.python, ["-I", "-B", "-X", "utf8", verifierEntry, v.helper, ...v.args[action]], {
    cwd: root, env: verifierEnvironment(config.runtime, env), shell: false, windowsHide: true,
    stdio: ["ignore", "pipe", "pipe"], encoding: "utf8", timeout: limits.verifierMs, maxBuffer: 24 * 1024,
  });
  return { ok: result.status === 0 && !result.error, exitCode: result.status,
    output: bounded(redactText([result.stdout, result.stderr].filter(Boolean).join("\n"), env.UPSTAGE_API_KEY)) };
}

export function makePolicy(config, { env = process.env, spawn = spawnSync } = {}) {
  const root = plainDirectory(config.root);
  const report = join(root, "report.md");
  const manifest = new Map(config.inputs.map(({ path, sha256 }) => [inputName(path), sha256]));
  const key = env.UPSTAGE_API_KEY;
  const file = (name) => {
    const digest = manifest.get(inputName(name));
    if (!digest) throw new Error("File outside manifest");
    return { path: scopedFile(root, name), digest };
  };
  const load = (name) => {
    const selected = file(name);
    return readChecked(selected.path, limits.input, selected.digest);
  };
  const reading = new Map();
  let inputsVerified = false;
  let reviewPins;
  if (!validDraftReviewPaging(config.draftReview)) throw new Error("Invalid reviewed draft paging mode");
  if (manifest.has("job-manifest.json")) {
    const job = JSON.parse(asText(load("job-manifest.json")));
    reviewPins = reviewEvidencePins(config.draftReview?.evidence, job, config.inputs);
    if (job.research_sections !== undefined || job.literature_table_source !== undefined) {
      if (!Array.isArray(job.research_sections) || !job.research_sections.length
          || job.research_sections.length > limits.manifestFiles) throw new Error("Invalid research sections");
      if (job.reading_contract !== undefined && job.reading_contract !== "research-sections-v2") {
        throw new Error("Unsupported reading contract");
      }
      const duplicated = job.reading_contract === "research-sections-v2"
        ? [] : ["job-manifest.json", ...Object.values(job.writer_indexes ?? {})];
      const required = [...duplicated, ...job.research_sections,
        ...["task.md", "report-facts/structure-features.json"].filter((name) => manifest.has(name))];
      if (job.literature_table_source !== undefined) {
        if (job.literature_table_source !== "report-facts/literature-table-source.md"
            || !job.research_sections.includes("report-facts/research-sections/literature_crosswalk.json")) {
          throw new Error("Invalid literature table source or missing structured crosswalk");
        }
        required.push(job.literature_table_source);
      }
      for (const name of required) {
        file(name);
        reading.set(name, { offset: 0, column: 0 });
      }
    }
  }
  if (config.draftReview?.evidence !== undefined
      && (!reviewPins || config.draftReview.manifestSha256 !== manifest.get("job-manifest.json"))) {
    throw new Error("Missing reviewed evidence manifest pin");
  }
  const requireReading = () => {
    if (!reading.size) return;
    if (!inputsVerified) throw new RequiredReadingError('Run verify_report with action "verify" successfully before writing.');
    const pending = [...reading].filter(([, next]) => next !== null);
    if (pending.length) throw new RequiredReadingError("Required evidence reading incomplete. Use job_read at each next cursor: "
      + JSON.stringify(pending.slice(0, 5).map(([path, next]) => ({ path, ...next })))
      + ` (${pending.length} files remaining). This call made no changes. If job_write was rejected, retry job_write after completing all reads; no report was created. Reading confirms delivery, not scientific correctness.`);
  };
  const validReport = () => {
    plainDirectory(root);
    if (!existsSync(report)) throw new MissingReportError(missingReportMessage);
    plainFile(report);
    return report;
  };
  let review;
  const requireReviewRead = () => {
    if (review?.next) {
      throw new RequiredReadingError("Read the complete current report with job_read before editing or rechecking. "
        + pendingDraftReadHint(review.next));
    }
    if (review?.evidence) {
      const pending = pendingReviewEvidence(review.evidence);
      if (pending.length) throw new RequiredReadingError("Complete the review evidence rereads with job_read before editing or rechecking. "
        + "Pending paths and next cursors: " + JSON.stringify(pending) + ".");
    }
  };
  const actions = {
    job_read: { required: { path: "string" }, optional: pagination, call: (args, { creditReviewEvidence }) => {
      if (review?.evidence?.has(args.path) && (review.next || !creditReviewEvidence)) {
        throw new RequiredReadingError(review.next
          ? "Read the complete current report.md with job_read before reading required review sections. "
            + pendingDraftReadHint(review.next)
          : "The report.md next cursor is null. Retry the required section read in the next assistant turn.");
      }
      const bytes = args.path === "report.md" ? readChecked(validReport(), limits.report) : load(args.path);
      const sourceText = asText(bytes);
      const safeText = redactText(sourceText, key);
      const draftPaging = args.path === "report.md" && review?.next ? config.draftReview?.paging : undefined;
      const result = textPage(safeText, args, limits.output, draftPaging);
      const atCursor = (cursor) => cursor && cursor.offset === (args.offset ?? 0) && cursor.column === (args.column ?? 0);
      if (args.path === "report.md" && review?.next) {
        if (sha256(bytes) !== review.reportSha256) throw new Error("The starting draft changed during review reading");
        if (atCursor(review.next)) review.next = JSON.parse(result).next;
      }
      if (atCursor(reading.get(args.path))) reading.set(args.path, JSON.parse(result).next);
      if (creditReviewEvidence && review?.next === null && atCursor(review.evidence?.get(args.path))) {
        const pin = reviewPins.find(({ path }) => path === args.path);
        if (bytes.length !== pin.bytes || sourceText !== safeText || redactText(result, key) !== result) {
          throw new Error("Review evidence page differs from its pinned input");
        }
        review.evidence.set(args.path, JSON.parse(result).next);
      }
      return result;
    } },
    job_glob: { required: { glob: "string" }, call: ({ glob }) =>
      bounded([...manifest.keys()].filter(globMatcher(glob)).join("\n")) },
    job_grep: { required: { query: "string", glob: "string" }, call: ({ query, glob }) => {
      const hits = [];
      for (const name of [...manifest.keys()].filter(globMatcher(glob))) {
        const bytes = load(name);
        if (bytes.includes(0)) continue;
        let text;
        try { text = asText(bytes); }
        catch (error) {
          if (!(error instanceof TypeError)) throw error;
          continue;
        }
        const lines = text.split(/\r?\n/u);
        for (let index = 0; index < lines.length; index++) {
          const column = lines[index].indexOf(query);
          if (column < 0) continue;
          hits.push(name + ":" + (index + 1) + ":" + (column + 1) + " " + lines[index].slice(Math.max(0, column - 80), column + 240));
          if (hits.length >= 80) return bounded(hits.join("\n") + "\n[match limit]");
        }
      }
      return bounded(hits.join("\n"));
    } },
    job_write: { required: { path: "string", content: "string" }, call: ({ content }) => {
      requireReading();
      plainDirectory(root);
      try {
        writeFileSync(report, content, { flag: "wx", mode: 0o600, encoding: "utf8" });
      } catch (error) {
        if (error.code !== "EEXIST") throw error;
        plainDirectory(root);
        withCheckedFile(report, constants.O_RDONLY, limits.report, () => {});
        throw new ReportMutationHintError("report.md already exists. Use job_edit to revise the current report.");
      }
      return "Created report.md";
    } },
    job_edit: { required: { path: "string", oldText: "string", newText: "string" }, call: ({ oldText, newText }) => {
      withCheckedFile(validReport(), constants.O_RDWR, limits.report, (fd) => {
        requireReviewRead();
        const original = asText(readFileSync(fd));
        const index = original.indexOf(oldText);
        if (index < 0) {
          throw new ReportMutationHintError(
            "oldText did not match. Re-read the current passage with job_read, then use a shorter exact span from it as oldText.");
        }
        if (original.indexOf(oldText, index + 1) >= 0) {
          throw new ReportMutationHintError(
            "oldText matched more than once. Add adjacent text to oldText so it identifies one exact occurrence.");
        }
        if (oldText === newText) {
          throw new ReportMutationHintError(
            "oldText and newText are identical. Use different replacement text to revise the report, or run verify_report with action check if the draft is ready.");
        }
        const next = Buffer.from(original.slice(0, index) + newText + original.slice(index + oldText.length));
        if (next.length > limits.report || key && next.includes(key)) throw new Error("Invalid report content");
        let done = 0;
        while (done < next.length) done += writeSync(fd, next, done, next.length - done, done);
        ftruncateSync(fd, next.length);
      });
      return "Updated report.md";
    } },
    verify_report: { required: { action: "string" }, call: ({ action }) => {
      if (action === "check") {
        requireReading();
        requireReviewRead();
      }
      const summary = runVerifier(config, action, { env, spawn });
      if (action === "verify") inputsVerified = summary.ok;
      if (reading.size) summary.readingCoverage = { required: reading.size,
        complete: [...reading.values()].filter((next) => next === null).length,
        pending: [...reading].filter(([, next]) => next !== null).slice(0, 5)
          .map(([path, next]) => ({ path, ...next })),
        scope: "contiguous job_read output delivery, not comprehension" };
      return JSON.stringify(summary);
    } },
  };

  function validate(name, args) {
    if (!tools.includes(name) || !args || typeof args !== "object" || Array.isArray(args)) throw new Error("Tool denied");
    const expected = Object.keys(actions[name].required);
    const optional = actions[name].optional ?? {};
    for (const field of Object.keys(args)) {
      if (expected.includes(field)) continue;
      const rule = Object.hasOwn(optional, field) ? optional[field] : undefined;
      const value = args[field];
      if (!rule || !Number.isSafeInteger(value) || value < rule.minimum || value > rule.maximum) {
        throw new Error("Unexpected input");
      }
    }
    for (const field of expected) {
      const value = args[field];
      if (!Object.hasOwn(args, field) || typeof value !== "string" || Buffer.byteLength(value) > limits.report
          || redactText(value, key) !== value) {
        throw new Error("Invalid tool input");
      }
    }
    if (name === "job_read") {
      if (win32.isAbsolute(args.path)) {
        throw new JobReadRelativePathError(
          "Use a path relative to the job root with forward slashes, such as task.md. Use job_glob to list declared paths.");
      }
      if (args.path === "report.md") validReport();
      else file(args.path);
    }
    if (name === "job_glob" || name === "job_grep") globMatcher(args.glob);
    if (name === "job_grep" && (!args.query || args.query.length > 200 || /[\r\n]/u.test(args.query))) throw new Error("Invalid literal query");
    if ((name === "job_write" || name === "job_edit") && args.path !== "report.md") throw new Error("Invalid output");
    if (name === "job_edit" && !args.oldText) throw new Error("Edit requires source text");
    if (name === "verify_report" && !["verify", "check"].includes(args.action)) throw new Error("Verifier action denied");
  }
  return {
    beginDraftReview(reportSha256) {
      if (review) throw new Error("Draft review already started");
      review = { reportSha256, next: { offset: 0, column: 0 },
        evidence: reviewPins && new Map(reviewPins.map(({ path }) => [path, { offset: 0, column: 0 }])) };
      return reviewPins && sha256(JSON.stringify(reviewPins));
    },
    draftReviewProgress() {
      return review && { next: review.next,
        ...(review.evidence ? { pendingEvidence: pendingReviewEvidence(review.evidence) } : {}) };
    },
    parameters(name) {
      const required = Object.fromEntries(Object.entries(actions[name].required).map(([field, type]) =>
        [field, { type, ...(field === "action" ? { enum: ["verify", "check"] } : {}) }]));
      return { type: "object", properties: { ...required, ...actions[name].optional },
        required: Object.keys(actions[name].required), additionalProperties: false };
    },
    validate,
    execute(name, args, { creditReviewEvidence = true } = {}) {
      validate(name, args);
      return redactText(actions[name].call(args, { creditReviewEvidence }), key);
    },
  };
}
