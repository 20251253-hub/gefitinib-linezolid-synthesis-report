import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import { chmodSync, existsSync, mkdirSync, mkdtempSync, readFileSync, readdirSync, rmdirSync, rmSync, statSync, truncateSync, utimesSync, writeFileSync, linkSync } from "node:fs";
import { tmpdir } from "node:os";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { test } from "node:test";
import { collectEvidence, jsonLines } from "./evidence.mjs";
import { registerWriterPolicy } from "./extension.mjs";
import { relativeFile, sha256 } from "./files.mjs";
import { limits, makePolicy, ReportMutationHintError, runVerifier, tools, verifierEntry } from "./policy.mjs";
import { redactText } from "./redaction.mjs";
import { requestMatches, requestProjection, solarRequestProfile } from "./request.mjs";
import { identity, piArgs, piEnvironment, stageJob, verifyPiBinary } from "./prepare.mjs";
import { finalizeNativeEvidence, probeNative, runReviewedBridge, verifyStagedInputs } from "./native.mjs";
import { correctionMode, correctionText, correctionType } from "./correction.mjs";
import { verifyReportReplay } from "./verify-report-replay.mjs";
import { draftReviewEvidenceReminderText, draftReviewType, reviewEvidencePins, reviewEvidenceVersion } from "./draft-review.mjs";
import { textPage, wholeReportLinePaging } from "./pagination.mjs";

const here = dirname(fileURLToPath(import.meta.url));
const synthetic = "pi-synthetic-only-unit-example";
const identicalEditHint = "oldText and newText are identical. Use different replacement text to revise the report, or run verify_report with action check if the draft is ready.";
const piExecutable = process.env.PI_WRITER_TEST_PI;
const usePython = process.env.PI_WRITER_TEST_PYTHON;
const defaultRequest = { baseUrl: "https://api.upstage.ai/v1", contextWindow: 524_288, maxTokens: 131_072, reasoningEffort: null };
const baselineProjection = {
  model: "solar-pro4", stream: true, includeUsage: true, storePresent: false, promptCacheKeyPresent: true,
  maxTokensPresent: false, maxCompletionTokensPresent: false, reasoningEffort: null, reasoningEffortPresent: false,
};

function fixture(t, { crlf = false, parent = here } = {}) {
  const root = mkdtempSync(join(parent, "test-"));
  t.after(() => rmSync(root, { force: true, recursive: true }));
  const write = (name, text) => {
    const path = join(root, name);
    mkdirSync(dirname(path), { recursive: true });
    writeFileSync(path, text);
    return { path: name, sha256: sha256(text) };
  };
  const input = write("inputs/text.txt", "hello world\nsearch me\n");
  const skill = write("skill/SKILL.md", crlf
    ? "---\r\nname: synthetic-report\r\ndescription: Fixture\r\n---\r\nWrite the fixture.\r\nKeep the second line.\r\n"
    : "---\nname: synthetic-report\ndescription: Fixture\n---\nWrite the fixture.\n");
  const prompt = write("prompt.txt", crlf ? "Create the synthetic report.\r\nKeep its prompt bytes.\r\n" : "Create the synthetic report.\n");
  write("prior/report.md", "older output");
  write("inputs/undeclared.txt", "never expose");
  const dependency = write("fixture_helper.py", "MARKER = 'verified'\n");
  const helper = write("verify.py", [
    "import os, pathlib, shutil, sys, tempfile",
    "import docx, pypdf",
    "from fixture_helper import MARKER",
    "assert 'UPSTAGE_API_KEY' not in os.environ",
    "assert sys.flags.isolated and sys.flags.utf8_mode",
    "assert os.environ['SystemRoot'] and os.environ['APPDATA'] and os.environ['LOCALAPPDATA']",
    "assert pathlib.Path(tempfile.gettempdir()) == pathlib.Path(os.environ['TEMP'])",
    "assert shutil.which('powershell.exe')",
    "assert sys.argv[1:] in (['verify', 'report.md'], ['check', 'report.md'])",
    "if sys.argv[1] == 'check':",
    "    assert pathlib.Path('report.md').read_text(encoding='utf8').strip() == 'done'",
    "print(MARKER)",
  ].join("\n"));
  const python = usePython || join(root, "python.exe");
  if (!usePython) write("python.exe", "mock");
  const config = { root, inputs: [input, skill], runtime: { home: root, temp: root, appdata: root, localappdata: root },
    verifier: { python, pythonSha256: sha256(readFileSync(python)), helper: join(root, helper.path),
      helperSha256: helper.sha256, args: { verify: ["verify", "report.md"], check: ["check", "report.md"] } } };
  const runRoot = join(root, "runs");
  mkdirSync(runRoot);
  const piExe = piExecutable ?? join(root, "pi.exe");
  if (!piExecutable) write("pi.exe", "mock");
  const spec = { sourceRoot: root, runRoot, piExe, inputs: config.inputs, skill: skill.path, prompt, thinking: "off", request: defaultRequest,
    verifier: { ...config.verifier, dependencies: [dependency] } };
  return { config, spec, write, root };
}

test("enriched writing requires verified inputs and contiguous complete reads", (t) => {
  const { config, write, root } = fixture(t);
  const section = "report-facts/research-sections/control.json";
  config.inputs.push(write(section, "first\nsecond\nlast"));
  config.inputs.push(write("job-manifest.json", JSON.stringify({ research_sections: [section] })));
  const policy = makePolicy(config, { spawn: () => ({ status: 0, stdout: "verified" }) });
  const create = () => policy.execute("job_write", { path: "report.md", content: "done" });
  assert.throws(create, /verify_report/);
  policy.execute("verify_report", { action: "verify" });
  policy.execute("job_read", { path: "job-manifest.json" });
  policy.execute("job_read", { path: section, offset: 2 });
  policy.execute("job_grep", { query: "first", glob: "**" });
  assert.throws(create, /Required evidence reading/);
  assert.equal(existsSync(join(root, "report.md")), false);
  policy.execute("job_read", { path: section, limit: 1 });
  const progress = JSON.parse(policy.execute("verify_report", { action: "verify" }));
  assert.deepEqual(progress.readingCoverage.pending, [{ path: section, offset: 1, column: 0 }]);
  assert.throws(create, /offset.*1/);
  policy.execute("job_read", { path: section, offset: 1 });
  assert.deepEqual(JSON.parse(policy.execute("verify_report", { action: "verify" })).readingCoverage.pending, []);
  create();
  assert.equal(readFileSync(join(root, "report.md"), "utf8"), "done");
});

test("v2 retains complete evidence reading without duplicate manifest and target index delivery", (t) => {
  const { config, write } = fixture(t);
  const section = "report-facts/research-sections/control.json";
  config.inputs.push(write(section, "first\nlast"));
  config.inputs.push(write("report-facts/target.json", "duplicate facts"));
  config.inputs.push(write("job-manifest.json", JSON.stringify({ reading_contract: "research-sections-v2",
    research_sections: [section], writer_indexes: { target: "report-facts/target.json" } })));
  const policy = makePolicy(config, { spawn: () => ({ status: 0, stdout: "verified" }) });
  const create = () => policy.execute("job_write", { path: "report.md", content: "done" });
  assert.throws(create, /verify_report/);
  policy.execute("verify_report", { action: "verify" });
  policy.execute("job_read", { path: section, limit: 1 });
  assert.throws(create, /Required evidence reading/);
  policy.execute("job_read", { path: section, offset: 1 });
  assert.equal(JSON.parse(policy.execute("verify_report", { action: "verify" })).readingCoverage.complete, 1);
  create();
  // Exempted duplicate material is still hash checked whenever requested.
  write("report-facts/target.json", "tampered");
  assert.throws(() => policy.execute("job_read", { path: "report-facts/target.json" }), /integrity/);
});

test("the literature table source and structured outcomes both gate first write", (t) => {
  const table = "report-facts/literature-table-source.md";
  const crosswalk = "report-facts/research-sections/literature_crosswalk.json";
  for (const first of [table, crosswalk]) {
    const { config, write, root } = fixture(t);
    config.inputs.push(write(table, "| Step | Source | Relation | Conditions | Outcome |\n"));
    config.inputs.push(write(crosswalk, '{"literature_crosswalk":[{"yield_percent":77}]}'));
    config.inputs.push(write("job-manifest.json", JSON.stringify({ reading_contract: "research-sections-v2",
      research_sections: [crosswalk], literature_table_source: table })));
    const policy = makePolicy(config, { spawn: () => ({ status: 0, stdout: "verified" }) });
    const create = () => policy.execute("job_write", { path: "report.md", content: "done" });
    policy.execute("verify_report", { action: "verify" });
    assert.equal(JSON.parse(policy.execute("job_read", { path: first })).next, null);
    const remaining = first === table ? crosswalk : table;
    assert.throws(create, (error) => error.message.includes(remaining));
    assert.equal(existsSync(join(root, "report.md")), false);
    assert.equal(JSON.parse(policy.execute("job_read", { path: remaining })).next, null);
    create();
    assert.equal(readFileSync(join(root, "report.md"), "utf8"), "done");
  }
});

test("a declared literature table requires both hash-listed inputs", (t) => {
  const { config, write } = fixture(t);
  const table = "report-facts/literature-table-source.md";
  const crosswalk = "report-facts/research-sections/literature_crosswalk.json";
  const manifest = (research_sections) => write("job-manifest.json", JSON.stringify({
    reading_contract: "research-sections-v2", literature_table_source: table, research_sections }));
  config.inputs.push(write(crosswalk, "{}"), manifest([crosswalk]));
  assert.throws(() => makePolicy(config), /File outside manifest/);
  config.inputs.pop();
  config.inputs.push(write(table, "table"), manifest(["inputs/text.txt"]));
  assert.throws(() => makePolicy(config), /Invalid literature table source/);
});

test("enriched coverage follows byte-truncated columns and cannot skip a tail", (t) => {
  const { config, write } = fixture(t);
  const section = "report-facts/research-sections/large.json";
  config.inputs.push(write(section, "x".repeat(limits.output * 2)));
  config.inputs.push(write("job-manifest.json", JSON.stringify({ research_sections: [section] })));
  const policy = makePolicy(config, { spawn: () => ({ status: 0, stdout: "verified" }) });
  policy.execute("verify_report", { action: "verify" });
  policy.execute("job_read", { path: "job-manifest.json" });
  let page = JSON.parse(policy.execute("job_read", { path: section }));
  assert.ok(page.next.column > 0);
  assert.throws(() => policy.execute("job_write", { path: "report.md", content: "done" }), /Required evidence reading/);
  while (page.next) page = JSON.parse(policy.execute("job_read", { path: section, ...page.next }));
  policy.execute("job_write", { path: "report.md", content: "done" });
});

test("independent post-run verification does not invent a fresh writer reading history", (t) => {
  const { config, write } = fixture(t);
  const section = "inputs/text.txt";
  config.inputs.push(write("job-manifest.json", JSON.stringify({ research_sections: [section] })));
  write("report.md", "done");
  const options = { spawn: () => ({ status: 0, stdout: "verified" }) };
  assert.throws(() => makePolicy(config, options).execute("verify_report", { action: "check" }), /verify_report/);
  const checked = runVerifier(config, "check", options);
  assert.equal(checked.ok, true);
  assert.equal(checked.readingCoverage, undefined);
  assert.throws(() => runVerifier(config, "other", options), /action denied/);
  write("verify.py", "tampered helper");
  assert.throws(() => runVerifier(config, "check", options), /integrity/);
});

test("draft review gates edits and rechecks on contiguous delivery of the starting draft", (t) => {
  const { config, write, root } = fixture(t);
  const draft = "first\nsecond\nlast";
  write("report.md", draft);
  const policy = makePolicy(config, { spawn: () => ({ status: 0, stdout: "verified" }) });
  policy.beginDraftReview(sha256(draft));
  const edit = () => policy.execute("job_edit", { path: "report.md", oldText: "last", newText: "revised" });
  const noOp = () => policy.execute("job_edit", { path: "report.md", oldText: "last", newText: "last" });
  const check = () => policy.execute("verify_report", { action: "check" });
  policy.execute("job_read", { path: "report.md", offset: 2 });
  assert.throws(edit, /complete current report/);
  assert.throws(check, /complete current report/);
  const page = JSON.parse(policy.execute("job_read", { path: "report.md", limit: 2 }));
  assert.throws(edit, /complete current report/);
  assert.throws(noOp, /complete current report/);
  assert.equal(readFileSync(join(root, "report.md"), "utf8"), draft);
  policy.execute("job_read", { path: "report.md", ...page.next });
  edit();
  assert.equal(readFileSync(join(root, "report.md"), "utf8"), "first\nsecond\nrevised");
});

test("draft review denial gives the exact continuation after a restart reaches EOF", (t) => {
  const { config, write, root } = fixture(t);
  const draft = Array.from({ length: 200 }, (_, index) => `line ${index}`).join("\n");
  write("report.md", draft);
  const policy = makePolicy(config, { spawn: () => ({ status: 0, stdout: "verified" }) });
  policy.beginDraftReview(sha256(draft));
  const read = (args) => JSON.parse(policy.execute("job_read", { path: "report.md", ...args }));
  const check = () => policy.execute("verify_report", { action: "check" });

  const first = read({ offset: 0, column: 0, limit: 5 });
  assert.deepEqual(first.next, { offset: 5, column: 0 });
  const restart = read({ offset: 0, column: 0, limit: 195 });
  assert.deepEqual(restart.next, { offset: 195, column: 0 });
  assert.equal(read(restart.next).next, null);
  assert.deepEqual(policy.draftReviewProgress().next, first.next);
  assert.throws(check, (error) => {
    assert.match(error.message, /job_read\(\{"path":"report\.md","offset":5,"column":0\}\)/);
    assert.match(error.message, /Restarting can reach the end without advancing the pending cursor/);
    return true;
  });
  assert.deepEqual(policy.draftReviewProgress().next, first.next);
  assert.equal(readFileSync(join(root, "report.md"), "utf8"), draft);

  assert.equal(read({ offset: 5, column: 0 }).next, null);
  assert.equal(policy.draftReviewProgress().next, null);
  assert.equal(JSON.parse(check()).ok, true);
});

test("draft review staging requires both the reviewed and manifest pins", (t) => {
  const { spec, write } = fixture(t);
  const text = "Review the current draft.";
  const pin = write("references/draft-review.md", text);
  const manifest = (sha) => write("job-manifest.json", JSON.stringify({ files: {
    [pin.path]: { bytes: Buffer.byteLength(text), sha256: sha },
  } }));
  assert.throws(() => stageJob({ ...spec, draftReview: pin }), /draft review reference/i);
  assert.throws(() => stageJob({ ...spec, draftReview: pin, inputs: [...spec.inputs, pin, manifest(sha256("mismatch"))] }),
    /draft review reference/i);
  const declared = manifest(pin.sha256);
  assert.throws(() => stageJob({ ...spec, draftReview: { ...pin, sha256: sha256("mismatch") },
    inputs: [...spec.inputs, pin, declared] }), /draft review reference/i);
  const plan = stageJob({ ...spec, draftReview: pin, inputs: [...spec.inputs, pin, declared] });
  assert.deepEqual(plan.config.draftReview, { ...pin, manifestSha256: declared.sha256 });
});

function reviewFixtureSections(write, long = "first\nlast") {
  return [["chemical_interpretation", long], ["interpretation_scope", "short"], ["other", "initial only"],
    ...["structure_class_facts", "required_model_results", "yield_input_distinction", "target_physical_properties",
      "physical_control", "required_method_sources", "harness_comparison", "approach_geometry", "supplementary_assessment"]
      .map((name) => [name, "short"])].map(([name, text]) => ({
    ...write(`report-facts/research-sections/${name}.json`, text), bytes: Buffer.byteLength(text),
  }));
}

test("opted-in draft review resets evidence cursors and gates editing and checks", (t) => {
  const { config, write, root } = fixture(t);
  const draft = "first\n" + "d".repeat(limits.output + 100) + "\nlast";
  const long = "x".repeat(limits.output + 100) + "\nlast evidence line";
  const sections = reviewFixtureSections(write, long);
  const [chemical, scope] = sections.map(({ path }) => path);
  const manifest = write("job-manifest.json", JSON.stringify({ reading_contract: "research-sections-v2",
    research_sections: sections.map(({ path }) => path), files: Object.fromEntries(sections.map(({ path, ...pin }) => [path, pin])) }));
  config.inputs.push(manifest, ...sections);
  config.draftReview = { evidence: "enriched-review-evidence-v1", manifestSha256: manifest.sha256,
    paging: wholeReportLinePaging };
  const policy = makePolicy(config, { spawn: () => ({ status: 0, stdout: "verified" }) });
  const read = (path, args = {}) => JSON.parse(policy.execute("job_read", { path, ...args }));
  const edit = () => policy.execute("job_edit", { path: "report.md", oldText: "last", newText: "revised" });
  const check = () => policy.execute("verify_report", { action: "check" });
  policy.execute("verify_report", { action: "verify" });
  for (const { path } of sections) {
    let page = read(path);
    while (page.next) page = read(path, page.next);
  }
  policy.execute("job_write", { path: "report.md", content: draft });
  check();
  policy.beginDraftReview(sha256(draft));
  const beforeDraft = policy.draftReviewProgress();
  assert.throws(() => read(scope), /report\.md.*"offset":0,"column":0/);
  assert.equal(read(sections[2].path).text, "initial only");
  assert.deepEqual(policy.draftReviewProgress(), beforeDraft);
  const draftPage = read("report.md", { limit: 1 });
  const partialDraft = policy.draftReviewProgress();
  assert.throws(() => read(chemical), /report\.md.*"offset":1,"column":0/);
  assert.deepEqual(policy.draftReviewProgress(), partialDraft);
  assert.throws(edit, /complete current report/);
  const splitDraft = read("report.md", { ...draftPage.next, limit: 1 });
  assert.equal(splitDraft.next.offset, 1);
  assert.ok(splitDraft.next.column > 0);
  const pendingDraft = policy.draftReviewProgress();
  assert.deepEqual(pendingDraft.next, splitDraft.next);
  assert.throws(() => read(chemical), (error) => {
    const args = JSON.stringify({ path: "report.md", ...splitDraft.next });
    assert.ok(error.message.includes(`job_read(${args})`), error.message);
    assert.match(error.message, /Restarting can reach the end without advancing the pending cursor/);
    return true;
  });
  assert.deepEqual(policy.draftReviewProgress(), pendingDraft);
  assert.equal(read("report.md", splitDraft.next).next, null);
  const afterDraft = policy.draftReviewProgress();
  assert.throws(() => policy.execute("job_read", { path: chemical }, { creditReviewEvidence: false }),
    /report\.md.*next.*null.*next assistant turn/i);
  assert.deepEqual(policy.draftReviewProgress(), afterDraft);
  assert.throws(check, /review evidence.*chemical_interpretation/i);
  read(chemical, { offset: 1 });
  const page = read(chemical);
  assert.ok(page.next.column > 0);
  assert.deepEqual(policy.draftReviewProgress().pendingEvidence.find(({ path }) => path === chemical),
    { path: chemical, ...page.next });
  assert.throws(edit, /review evidence/i);
  assert.equal(readFileSync(join(root, "report.md"), "utf8"), draft);
  read(chemical, page.next);
  for (const { path } of sections.slice(3)) read(path);
  assert.throws(check, /review evidence.*interpretation_scope/i);
  write(scope, "tampered");
  assert.throws(() => read(scope), /integrity/i);
  write(scope, "short");
  read(scope);
  edit();
  check();
});

test("opted-in evidence pins require the ten exact declared sections and their inventory", (t) => {
  const { write } = fixture(t);
  const pins = reviewFixtureSections(write);
  const sections = pins.filter(({ path }) => !path.endsWith("interpretation_scope.json"));
  const manifest = { reading_contract: "research-sections-v2", research_sections: sections.map(({ path }) => path),
    files: Object.fromEntries(sections.map(({ path, ...pin }) => [path, pin])) };
  assert.equal(reviewEvidencePins(reviewEvidenceVersion, manifest, sections).length, 10);
  assert.equal(reviewEvidencePins(undefined, {}, []), undefined);
  assert.throws(() => reviewEvidencePins(reviewEvidenceVersion, {}, sections), /enriched review evidence/);
  assert.throws(() => reviewEvidencePins("future", manifest, sections), /enriched review evidence/);
  const path = sections[0].path;
  for (const research_sections of [[...manifest.research_sections, path],
    ["other/chemical_interpretation.json", ...manifest.research_sections.slice(1)]]) {
    assert.throws(() => reviewEvidencePins(reviewEvidenceVersion, { ...manifest, research_sections }, sections),
      /review evidence pin.*chemical_interpretation/);
  }
  assert.throws(() => reviewEvidencePins(reviewEvidenceVersion, manifest, sections.slice(1)), /review evidence pin/);
  assert.throws(() => reviewEvidencePins(reviewEvidenceVersion, manifest,
    [{ ...sections[0], sha256: sha256("tampered") }, ...sections.slice(1)]), /review evidence pin/);
  assert.throws(() => reviewEvidencePins(reviewEvidenceVersion, { ...manifest,
    files: { ...manifest.files, [pins[1].path]: pins[1] } }, pins), /review evidence pin.*interpretation_scope/);
});

test("undeclared research coverage paths fail closed", (t) => {
  const { config, write } = fixture(t);
  config.inputs.push(write("job-manifest.json", JSON.stringify({ research_sections: ["inputs/undeclared.txt"] })));
  assert.throws(() => makePolicy(config), /File outside manifest/);
});

test("path and manifest reads reject undeclared, prior, alias and special paths", (t) => {
  const { config, root } = fixture(t);
  const policy = makePolicy(config);
  assert.match(JSON.parse(policy.execute("job_read", { path: "inputs/text.txt" })).text, /hello world/);
  for (const path of [join(root, "inputs", "text.txt"), join(root, "..", "outside.txt"),
    "C:/outside.txt", "C:\\outside.txt", "/outside.txt"]) {
    assert.throws(() => policy.execute("job_read", { path }), /relative to the job root/);
  }
  for (const path of ["../outside", "inputs/undeclared.txt", "prior/report.md", "inputs\\text.txt", "Inputs/text.txt",
    "inputs/text.txt:alternate", "inputs/../inputs/text.txt", "inputs/CON.txt", "inputs/text.txt."]) {
    assert.throws(() => policy.execute("job_read", { path }));
  }
  assert.throws(() => relativeFile("inputs/../text.txt"));
  assert.equal(policy.execute("job_glob", { glob: "**/*.txt" }), "inputs/text.txt");
  assert.equal(policy.execute("job_glob", { glob: "inputs/te?t.*" }), "inputs/text.txt");
  assert.match(policy.execute("job_grep", { query: "search", glob: "inputs/**" }), /inputs\/text.txt:2:1/);
  assert.equal(policy.execute("job_grep", { query: "never expose", glob: "**" }), "");
  assert.throws(() => policy.execute("job_glob", { glob: "../**" }));
  assert.throws(() => policy.execute("bash", { command: "echo test" }));
  writeFileSync(join(root, "inputs", "text.txt"), "changed");
  assert.throws(() => policy.execute("job_read", { path: "inputs/text.txt" }), /integrity/);
});

test("write/create and unique edit are restricted to root report and reject key text", (t) => {
  const { config, root } = fixture(t);
  const policy = makePolicy(config, { env: { UPSTAGE_API_KEY: synthetic } });
  for (const [name, args] of [["job_read", { path: "report.md" }],
    ["job_edit", { path: "report.md", oldText: "old", newText: "new" }],
    ["verify_report", { action: "check" }]]) {
    assert.throws(() => policy.execute(name, args), /report.md does not exist.*job_write/);
  }
  assert.equal(existsSync(join(root, "report.md")), false);
  for (const path of ["inputs/text.txt", "./report.md", "REPORT.md", "prior/report.md"]) {
    assert.throws(() => policy.execute("job_write", { path, content: "out" }));
  }
  assert.throws(() => policy.execute("job_write", { path: "report.md", content: synthetic }));
  policy.execute("job_write", { path: "report.md", content: "word word\nlong ending" });
  const report = join(root, "report.md");
  const past = new Date("2001-01-01T12:00:00Z");
  utimesSync(report, past, past);
  const mtime = statSync(report).mtimeMs;
  const snapshot = readFileSync(report);
  const rejected = [
    ["job_write", { path: "report.md", content: "private overwrite" },
      "report.md already exists. Use job_edit to revise the current report."],
    ["job_edit", { path: "report.md", oldText: "missing private source", newText: "missing private source" },
      "oldText did not match. Re-read the current passage with job_read, then use a shorter exact span from it as oldText."],
    ["job_edit", { path: "report.md", oldText: "word", newText: "word" },
      "oldText matched more than once. Add adjacent text to oldText so it identifies one exact occurrence."],
    ["job_edit", { path: "report.md", oldText: "long ending", newText: "long ending" }, identicalEditHint],
  ];
  for (const [tool, args, message] of rejected) {
    assert.throws(() => policy.execute(tool, args), (error) => error instanceof ReportMutationHintError && error.message === message);
    assert.deepEqual(readFileSync(report), snapshot);
    assert.equal(statSync(report).mtimeMs, mtime);
  }
  assert.equal(policy.execute("job_edit", { path: "report.md", oldText: "word word\nlong ending", newText: "done" }),
    "Updated report.md");
  assert.equal(readFileSync(report, "utf8"), "done");
  assert.equal(JSON.parse(policy.execute("job_read", { path: "report.md" })).text, "done");
});

test("read pages line ranges and long lines within the exact tool schema and byte budget", (t) => {
  const { config, write } = fixture(t);
  const long = ("수직🚀" + '"'.repeat(5)).repeat(6_000);
  config.inputs.push(write("inputs/large.txt", "first\n" + long + "\nlast"));
  const policy = makePolicy(config);
  const schema = policy.parameters("job_read");
  assert.equal(schema.additionalProperties, false);
  assert.deepEqual(schema.required, ["path"]);
  assert.deepEqual(Object.keys(schema.properties).sort(), ["column", "limit", "offset", "path"]);
  assert.equal(schema.properties.limit.type, "integer");
  assert.throws(() => policy.execute("job_read", { path: "inputs/large.txt", offset: -1 }));
  assert.throws(() => policy.execute("job_read", { path: "inputs/large.txt", limit: 1.5 }));
  assert.throws(() => policy.execute("job_read", { path: "inputs/large.txt", column: 99 }));
  assert.throws(() => policy.execute("job_read", { path: "inputs/large.txt", extra: true }));
  const first = JSON.parse(policy.execute("job_read", { path: "inputs/large.txt", offset: 0, limit: 1 }));
  assert.equal(first.text, "first");
  assert.deepEqual(first.next, { offset: 1, column: 0 });
  let cursor = first.next;
  let seen = "";
  while (cursor.offset === 1) {
    const result = policy.execute("job_read", { path: "inputs/large.txt", ...cursor, limit: 1 });
    assert.ok(Buffer.byteLength(result) <= limits.output);
    const page = JSON.parse(result);
    seen += page.text;
    assert.ok(page.next.offset > cursor.offset || page.next.column > cursor.column);
    cursor = page.next;
  }
  assert.equal(seen, long);
  assert.deepEqual(JSON.parse(policy.execute("job_read", { path: "inputs/large.txt", ...cursor })),
    { text: "last", offset: 2, column: 0, next: null });
});

test("whole-line draft pages preserve exact boundaries and the escaped UTF-8 budget", () => {
  const budget = limits.output - 512;
  const prefix = "x".repeat(budget - 80);
  const cases = [
    [prefix + "\n" + "a".repeat(453), { offset: 1, column: 0 }],
    [prefix + "\n" + '가🔬"\\'.repeat(67), { offset: 1, column: 0 }],
    ["x".repeat(budget - 2) + "\nlast", { offset: 1, column: 0 }],
    ["x".repeat(budget - 4) + "\nlast", { offset: 1, column: 0 }],
    ["\n" + "x".repeat(budget - 2) + "\n", { offset: 1, column: 0 }],
  ];
  for (const [source, firstNext] of cases) {
    const lines = [];
    let cursor = { offset: 0, column: 0 };
    while (cursor) {
      const serialized = textPage(source, cursor, limits.output, wholeReportLinePaging);
      assert.ok(Buffer.byteLength(serialized) <= limits.output);
      const page = JSON.parse(serialized);
      if (!lines.length) assert.deepEqual(page.next, firstNext);
      if (page.next) assert.ok(page.next.offset > cursor.offset && page.next.column === 0);
      lines.push(page.text);
      cursor = page.next;
    }
    assert.equal(lines.join("\n"), source);
  }
});

test("whole-line draft pages preserve safe mid-line continuation of oversized Unicode", () => {
  const oversized = '가🔬"\\'.repeat(5000);
  const pageAt = (cursor) => textPage(oversized, cursor, limits.output, wholeReportLinePaging);
  let cursor = { offset: 0, column: 0 };
  let read = "";
  while (cursor) {
    const serialized = pageAt(cursor);
    assert.ok(Buffer.byteLength(serialized) <= limits.output);
    assert.equal(serialized, textPage(oversized, cursor, limits.output));
    const page = JSON.parse(serialized);
    assert.ok(!/[\uD800-\uDBFF]$/u.test(page.text) && !/^[\uDC00-\uDFFF]/u.test(page.text));
    if (page.next) assert.ok(page.next.offset === 0 && page.next.column > cursor.column);
    read += page.text;
    cursor = page.next;
  }
  assert.equal(read, oversized);
});

test("wildcard grep skips binary decode failures and still rejects digest failures", (t) => {
  const { config, root, write } = fixture(t);
  config.inputs.unshift(write("inputs/image.png", Buffer.from([137, 80, 78, 71, 13, 10])));
  const policy = makePolicy(config);
  assert.match(policy.execute("job_grep", { query: "hello", glob: "**" }), /inputs\/text.txt:1:1/);
  assert.throws(() => policy.execute("job_read", { path: "inputs/image.png" }));
  writeFileSync(join(root, "inputs", "image.png"), "tampered");
  assert.throws(() => policy.execute("job_grep", { query: "hello", glob: "**" }), /integrity/);
});

test("verifier uses pinned executable, fixed arguments and clean environment", (t) => {
  const { config, root } = fixture(t);
  let calls = 0;
  const spawn = (executable, args, options) => {
    calls++;
    assert.equal(executable, config.verifier.python);
    assert.deepEqual(args, ["-I", "-B", "-X", "utf8", verifierEntry, config.verifier.helper,
      calls === 1 ? "verify" : "check", "report.md"]);
    assert.equal(options.cwd, root);
    assert.equal(options.shell, false);
    assert.equal(options.stdio[0], "ignore");
    assert.equal(options.timeout, 120_000);
    assert.equal(options.env.TEMP, root);
    assert.equal(options.env.APPDATA, root);
    assert.equal(options.env.LOCALAPPDATA, root);
    assert.equal(options.env.SystemRoot, process.env.SystemRoot);
    assert.match(options.env.Path, /WindowsPowerShell/);
    assert.equal(options.env.UPSTAGE_API_KEY, undefined);
    assert.equal(options.env.EXTRA, undefined);
    assert.equal(options.env.PI_SESSION_FILE, undefined);
    return { status: 0, stdout: synthetic };
  };
  const env = { SystemRoot: process.env.SystemRoot, UPSTAGE_API_KEY: synthetic, EXTRA: "private", PI_SESSION_FILE: "private" };
  const policy = makePolicy(config, { env, spawn });
  assert.throws(() => policy.execute("verify_report", { action: "sh" }));
  assert.throws(() => policy.execute("verify_report", { action: "check", flags: "-c" }));
  assert.throws(() => policy.execute("verify_report", { action: "check" }));
  assert.deepEqual(JSON.parse(policy.execute("verify_report", { action: "verify" })),
    { ok: true, exitCode: 0, output: "[redacted]" });
  const real = makePolicy(config, { env });
  if (usePython) assert.equal(JSON.parse(real.execute("verify_report", { action: "verify" })).ok, true);
  writeFileSync(join(root, "report.md"), "done");
  assert.deepEqual(JSON.parse(policy.execute("verify_report", { action: "check" })),
    { ok: true, exitCode: 0, output: "[redacted]" });
  assert.equal(calls, 2);
  if (usePython) assert.equal(JSON.parse(real.execute("verify_report", { action: "check" })).ok, true);
});

test("report edit and verifier reject a hardlink", (t) => {
  const { config, root } = fixture(t);
  try {
    linkSync(join(root, "prior", "report.md"), join(root, "report.md"));
  } catch (error) {
    if (!["EPERM", "EACCES", "ENOSYS", "ENOTSUP", "EISDIR"].includes(error.code)) throw error;
    t.skip("Workspace filesystem rejected hardlink creation");
    return;
  }
  const policy = makePolicy(config);
  assert.throws(() => policy.execute("job_write", { path: "report.md", content: "changed" }),
    (error) => !(error instanceof ReportMutationHintError));
  assert.throws(() => policy.execute("job_edit", { path: "report.md", oldText: "older", newText: "changed" }));
  assert.throws(() => policy.execute("job_read", { path: "report.md" }));
  assert.throws(() => policy.execute("verify_report", { action: "check" }));
  assert.equal(readFileSync(join(root, "prior", "report.md"), "utf8"), "older output");
});

test("reviewed bridge stays inert without affirmative exact approval", async () => {
  const ctx = { app: { version: "2.0.18" }, get integration() { throw new Error("Resolver called"); } };
  await assert.rejects(runReviewedBridge(ctx, {}, undefined), /activation required/);
  await assert.rejects(runReviewedBridge(ctx, {}, { mode: "synthetic", reviewedSpecSha256: sha256("{}") }), /activation required/);
  await assert.rejects(runReviewedBridge(ctx, {}, { mode: "approved-real-readonly", reviewedSpecSha256: sha256("different") }),
    /activation required/);
});

test("native evidence failures expose only fixed diagnostics and contain credentials", (t) => {
  const { spec, root } = fixture(t);
  const session = JSON.stringify({ type: "session", id: "fixture" }) + "\n";
  const status = { status: 0, stdout: session, stderr: `Synthetic failure at ${root} with ${synthetic}` };
  for (const [phase, errorCode, prepare] of [
    ["evidence-write", "EVIDENCE_WRITE_FAILED", ({ evidence }) =>
      writeFileSync(join(evidence, "events.jsonl"), "existing evidence")],
    ["session", "SESSION_EVIDENCE_FAILED", ({ sessions }) =>
      writeFileSync(join(sessions, "fixture.jsonl"), session + JSON.stringify({ credential: synthetic }) + "\n")],
    ["report-check", "REPORT_CHECK_FAILED", ({ sessions }) =>
      writeFileSync(join(sessions, "fixture.jsonl"), session)],
  ]) {
    const plan = stageJob(spec);
    prepare(plan.runtime);
    const expected = { success: false, phase, errorCode };
    assert.deepEqual(finalizeNativeEvidence(plan, synthetic, status), expected);
    assert.deepEqual(JSON.parse(readFileSync(join(plan.runtime.evidence, "result.json"), "utf8")),
      { ...expected, exitCode: 0, evidenceComplete: false });
    assert.equal(existsSync(join(plan.run, "generation.json")), false);
    if (phase === "session") {
      assert.ok(!readFileSync(join(plan.runtime.sessions, "fixture.jsonl"), "utf8").includes(synthetic));
      assert.ok(!readFileSync(join(plan.runtime.evidence, "stderr.txt"), "utf8").includes(synthetic));
    }
  }
});

test("native replay failure retains the successful checker evidence without generating provenance", (t) => {
  if (!usePython) { t.skip("Set PI_WRITER_TEST_PYTHON"); return; }
  const { spec, write, root } = fixture(t);
  const reviewText = "Review the current draft.";
  const review = write("references/draft-review.md", reviewText);
  const manifest = write("job-manifest.json", JSON.stringify({
    files: { [review.path]: { bytes: Buffer.byteLength(reviewText), sha256: review.sha256 } },
  }));
  const helper = write("offline-check.py", [
    "import hashlib, json, pathlib",
    "report = pathlib.Path('report.md').read_bytes()",
    "print(json.dumps({'report_sha256': hashlib.sha256(report).hexdigest()}))",
  ].join("\n"));
  const plan = stageJob({ ...spec, inputs: [...spec.inputs, review, manifest], draftReview: review,
    verifier: { ...spec.verifier, helper: join(root, helper.path), helperSha256: helper.sha256 } });
  const session = JSON.stringify({ type: "session", id: "fixture" }) + "\n";
  const report = Buffer.from("# Synthetic report\n");
  writeFileSync(join(plan.runtime.sessions, "fixture.jsonl"), session);
  writeFileSync(join(plan.runtime.job, "report.md"), report);
  assert.throws(() => verifyReportReplay(Buffer.from(session), Buffer.from(session), report,
    { draftReview: plan.config.draftReview }), /Invalid draft review continuation record/u);

  const expected = { success: false, phase: "report-replay", errorCode: "REPORT_REPLAY_FAILED" };
  assert.deepEqual(finalizeNativeEvidence(plan, synthetic,
    { status: 0, stdout: session, stderr: synthetic }), expected);
  const evidence = (name) => JSON.parse(readFileSync(join(plan.runtime.evidence, name), "utf8"));
  const checked = evidence("report-check.json");
  assert.equal(checked.ok, true);
  assert.equal(JSON.parse(checked.output).report_sha256, sha256(report));
  assert.deepEqual(evidence("result.json"), { ...expected, exitCode: 0, evidenceComplete: false });
  assert.equal(existsSync(join(plan.runtime.evidence, "report-replay.json")), false);
  assert.equal(existsSync(join(plan.run, "generation.json")), false);
});

test("reviewed bridge reports fixed pre-run failure codes without resolving a credential", async (t) => {
  const ctx = { app: { version: "2.0.18" }, get integration() { throw new Error("Resolver called"); } };
  const call = (spec) => runReviewedBridge(ctx, spec, {
    mode: "approved-real-readonly", reviewedSpecSha256: sha256(JSON.stringify(spec)),
  });
  assert.deepEqual(await call({}), { success: false, phase: "stage", errorCode: "STAGE_FAILED" });
  if (!usePython) return;
  const { spec, root, write } = fixture(t);
  const failing = write("fails.py", "raise SystemExit(9)\n");
  spec.verifier = { ...spec.verifier, helper: join(root, failing.path), helperSha256: failing.sha256 };
  const result = await call(spec);
  assert.ok(result.run);
  t.after(() => rmSync(result.run, { force: true, recursive: true }));
  assert.deepEqual(result, { success: false, phase: "verify", errorCode: "INPUT_VERIFY_FAILED", run: result.run });
});

test("extension hooks abort unapproved prompts and redact before message persistence", async (t) => {
  const { root, config } = fixture(t);
  const handlers = new Map();
  const registered = new Map();
  const entries = [];
  const pi = {
    registerTool: (tool) => registered.set(tool.name, tool),
    on: (name, fn) => handlers.set(name, fn),
    getActiveTools: () => [...registered.keys()],
    getThinkingLevel: () => "off",
    appendEntry: (name, data) => entries.push([name, data]),
  };
  let aborts = 0;
  const model = { ...identity, ...defaultRequest, id: identity.model };
  const ctx = { cwd: root, model, abort: () => aborts++ };
  const expandedPrompt = "<skill>reviewed</skill>\n\nFrozen prompt";
  const policyBytes = JSON.stringify({ ...config, runtime: { ...config.runtime, evidence: root },
    identity: model, request: defaultRequest, thinking: "off", expandedPromptSha256: sha256(expandedPrompt) });
  const policyFile = join(root, "policy.json");
  writeFileSync(policyFile, policyBytes);
  const env = { PI_WRITER_PHASE: "report", PI_WRITER_CONFIG_SHA256: sha256(policyBytes), PI_WRITER_CONFIG: policyFile };
  assert.throws(() => registerWriterPolicy(pi, env), /environment missing/);
  assert.throws(() => registerWriterPolicy(pi, { ...env, PI_WRITER_PHASE: "probe", UPSTAGE_API_KEY: synthetic }),
    /environment missing/);
  registerWriterPolicy(pi, { ...env, UPSTAGE_API_KEY: synthetic });
  assert.deepEqual(registered.get("verify_report").promptGuidelines, [
    'Use verify_report with action "verify" in place of python -B verify_inputs.py, and action "check" in place of python -B check_report.py.',
  ]);
  handlers.get("session_start")({ reason: "startup" }, ctx);
  const before = handlers.get("before_agent_start");
  before({ prompt: expandedPrompt, systemPromptOptions: { contextFiles: [] } }, ctx);
  assert.equal(aborts, 0);
  assert.deepEqual(entries.at(-1), ["pi-writer-prompt", { expanded: true, startupReady: true, emptyContext: true, approved: true }]);
  const rewritten = handlers.get("before_provider_request")({ payload: {
    model: identity.model, stream: true, stream_options: { include_usage: true },
    prompt_cache_key: "fixture-session", max_tokens: 4096, messages: ["private prompt"],
  } }, ctx);
  assert.equal(Object.hasOwn(rewritten, "max_tokens"), false);
  assert.equal(Object.hasOwn(rewritten, "temperature"), false);
  assert.deepEqual(entries.at(-1), ["pi-writer-request", {
    matches: true, profile: solarRequestProfile, projection: baselineProjection,
  }]);
  assert.equal(aborts, 0);
  before({ prompt: expandedPrompt, systemPromptOptions: { contextFiles: ["unapproved"] } }, ctx);
  before({ prompt: undefined, systemPromptOptions: { contextFiles: [] } }, ctx);
  before({ prompt: expandedPrompt }, ctx);
  assert.equal(aborts, 3);
  assert.deepEqual(entries.at(-1), ["pi-writer-prompt", { expanded: true, startupReady: true, emptyContext: false, approved: false }]);
  const read = registered.get("job_read");
  const toolCall = (path) => handlers.get("tool_call")({ toolName: read.name, input: { path } });
  const hint = "Use a path relative to the job root with forward slashes, such as task.md. Use job_glob to list declared paths.";
  assert.match(read.description, /relative to the job root/);
  for (const path of [join(root, "inputs", "text.txt"), join(root, "..", "outside.txt")]) {
    assert.deepEqual(toolCall(path), { block: true, reason: hint });
    await assert.rejects(read.execute("test", { path }), { message: hint });
  }
  assert.equal(toolCall("inputs/text.txt"), undefined);
  const result = await read.execute("test", { path: "inputs/text.txt" });
  assert.match(JSON.parse(result.content[0].text).text, /hello world/);
  assert.deepEqual(toolCall("../outside.txt"), { block: true, reason: "Outside the declared job scope" });
  const denied = { toolName: "job_read", input: { path: "inputs/undeclared.txt" } };
  assert.deepEqual(handlers.get("tool_call")(denied), { block: true, reason: "Outside the declared job scope" });
  await assert.rejects(registered.get(denied.toolName).execute("test", denied.input), /rejected/);
  const raw = { role: "assistant", content: [{ type: "text", text: synthetic }] };
  assert.equal(handlers.get("message_end")({ message: raw }).message.content[0].text, "[redacted]");

  const path = "report.md";
  const write = registered.get("job_write");
  const edit = registered.get("job_edit");
  mkdirSync(join(root, path));
  await assert.rejects(write.execute("invalid", { path, content: "private overwrite" }),
    { message: "Job tool rejected the call or encountered an invalid file" });
  rmdirSync(join(root, path));
  await write.execute("created", { path, content: "private text; private text." });
  const original = readFileSync(join(root, path));
  await assert.rejects(write.execute("wrong-path", { path: "./report.md", content: "private overwrite" }),
    { message: "Job tool rejected the call or encountered an invalid file" });
  await assert.rejects(write.execute("duplicate", { path, content: "private overwrite" }),
    { message: "report.md already exists. Use job_edit to revise the current report." });
  await assert.rejects(edit.execute("missing", { path, oldText: "private missing", newText: "private replacement" }),
    { message: "oldText did not match. Re-read the current passage with job_read, then use a shorter exact span from it as oldText." });
  await assert.rejects(edit.execute("ambiguous", { path, oldText: "private text", newText: "private replacement" }),
    { message: "oldText matched more than once. Add adjacent text to oldText so it identifies one exact occurrence." });
  await assert.rejects(edit.execute("identical", { path, oldText: "private text.", newText: "private text." }),
    { message: identicalEditHint });
  assert.deepEqual(readFileSync(join(root, path)), original);
  await edit.execute("unique", { path, oldText: "private text.", newText: "revised." });
  assert.equal(readFileSync(join(root, path), "utf8"), "private text; revised.");
});

test("request matching distinguishes omitted, exact, and invalid wire temperatures", () => {
  const wire = { model: identity.model, stream: true, stream_options: { include_usage: true },
    prompt_cache_key: "fixture-session" };
  assert.deepEqual(requestProjection(wire), baselineProjection);
  assert.equal(requestMatches(baselineProjection, defaultRequest), true);
  for (const temperature of [0, 0.2, 2]) {
    const projection = requestProjection({ ...wire, temperature });
    assert.deepEqual(projection, { ...baselineProjection, temperaturePresent: true, temperature });
    assert.equal(requestMatches(projection, { ...defaultRequest, temperature }), true);
    assert.equal(requestMatches(projection, defaultRequest), false);
    assert.equal(requestMatches(baselineProjection, { ...defaultRequest, temperature }), false);
  }
  for (const temperature of [null, "0.2", NaN, undefined, -1, 3]) {
    const projection = requestProjection({ ...wire, temperature });
    assert.equal(projection.temperaturePresent, true);
    assert.equal(requestMatches(projection, { ...defaultRequest, temperature: 0.2 }), false);
    assert.equal(requestMatches(projection, defaultRequest), false);
  }
});

test("reviewed requests reject invalid temperature values before staging", (t) => {
  const { spec } = fixture(t);
  for (const temperature of [null, "0.2", NaN, Infinity, -0.01, 2.01]) {
    assert.throws(() => stageJob({ ...spec, request: { ...defaultRequest, temperature } }), /reviewed temperature/);
  }
  assert.deepEqual(readdirSync(spec.runRoot), []);
});

test("captured key redaction and session/model evidence are independently checked", () => {
  const quotedKey = 'unit-"value"-sample';
  assert.equal(redactText(JSON.stringify({ error: quotedKey }), quotedKey), '{"error":"[redacted]"}');
  const header = { type: "session", id: "fixture" };
  const user = { role: "user", content: [{ type: "text", text: "<skill>expanded</skill>\n\nPrompt" }] };
  const assistant = { role: "assistant", provider: identity.provider, api: identity.api, model: identity.model,
    stopReason: "stop", responseId: "example-id", thinkingLevel: "off" };
  const trial = {
    transcript: [header, { type: "model_change", provider: identity.provider, modelId: identity.model },
      { type: "message", message: user }, { type: "message", message: assistant },
      { type: "custom", customType: "pi-writer-policy", data: { startup: true, exactTools: true, correctCwd: true,
        intendedModel: true, thinking: "off" } },
      { type: "custom", customType: "pi-writer-prompt", data: { approved: true, expanded: true } },
      { type: "custom", customType: "pi-writer-request", data: {
        matches: true, profile: solarRequestProfile, projection: baselineProjection,
      } },
      { type: "custom", customType: "pi-writer-provider", data: { responseId: "example-id", responseModel: "solar-pro-4-260806" } }],
    events: [header, { type: "message_end", message: user }, { type: "message_end", message: assistant },
      { type: "agent_settled", aborted: false }],
    expectedExpandedPrompt: user.content[0].text, thinking: "off", request: defaultRequest, exitCode: 0, checked: true,
  };
  assert.equal(collectEvidence(trial).success, true);
  assert.equal(collectEvidence(trial).snapshotIdentityVerified, true);
  assert.equal(collectEvidence({ ...trial, expectedExpandedPrompt: "unexpanded" }).success, false);
  assert.equal(collectEvidence({ ...trial, checked: false }).success, false);
  assert.equal(collectEvidence({ ...trial, events: [{ ...header, id: "different" }, ...trial.events.slice(1)] }).success, false);
  const wrongModel = { type: "message_end", message: { ...assistant, model: "different" } };
  assert.equal(collectEvidence({ ...trial, events: [header, trial.events[1], wrongModel, trial.events.at(-1)] }).success, false);
  assert.equal(collectEvidence({ ...trial, events: trial.events.slice(0, -1) }).success, false);
  assert.equal(collectEvidence({ ...trial, transcript: trial.transcript.slice(0, -1) }).snapshotIdentityVerified, false);
  const alias = { type: "custom", customType: "pi-writer-provider", data: { responseId: "example-id", responseModel: "solar-pro-4" } };
  assert.equal(collectEvidence({ ...trial, transcript: [...trial.transcript.slice(0, -1), alias] }).snapshotIdentityVerified, false);
  const later = { ...assistant, responseId: "not-observed" };
  const partial = collectEvidence({ ...trial,
    transcript: [...trial.transcript, { type: "message", message: later }, trial.transcript.at(-2)],
    events: [...trial.events.slice(0, -1), { type: "message_end", message: later }, trial.events.at(-1)] });
  assert.equal(partial.success, true);
  assert.equal(partial.snapshotTurns, 1);
  assert.equal(partial.snapshotIdentityVerified, false);
});

test("native report gate and request shape with in-process synthetic transport", (t) => {
  if (!piExecutable) { t.skip("Set PI_WRITER_TEST_PI for the synthetic native request"); return; }
  const { spec } = fixture(t, { crlf: true });
  const run = (options) => {
    const temperature = options.temperature === undefined ? {} : { temperature: options.temperature };
    const request = { ...spec.request, reasoningEffort: options.reasoningEffort, ...temperature };
    const plan = stageJob({ ...spec, thinking: options.thinking, request });
    t.after(() => rmSync(plan.run, { force: true, recursive: true }));
    assert.equal(sha256(readFileSync(plan.skillPath)), spec.inputs.find((input) => input.path === spec.skill).sha256);
    assert.ok(plan.expandedPrompt.includes("Write the fixture.\nKeep the second line."));
    assert.ok(plan.expandedPrompt.endsWith("Create the synthetic report.\r\nKeep its prompt bytes."));
    assert.equal(sha256(Buffer.from(plan.promptArg.slice("/skill:synthetic-report ".length))), spec.prompt.sha256);
    // This fixture can only target an inert loopback port. The extra extension
    // replaces fetch without a network fallback and is never part of live argv.
    const loopback = "http://127.0.0.1:1/v1";
    const config = { ...plan.config, identity: { ...plan.config.identity, baseUrl: loopback } };
    const bytes = JSON.stringify(config);
    writeFileSync(plan.configPath, bytes);
    plan.configSha256 = sha256(bytes);
    const modelsFile = join(plan.runtime.agent, "models.json");
    const models = JSON.parse(readFileSync(modelsFile, "utf8"));
    models.providers[identity.provider].baseUrl = loopback;
    if (options.badWire) models.providers[identity.provider].models[0].compat.maxTokensField = "max_completion_tokens";
    if (options.badStore) models.providers[identity.provider].models[0].compat.supportsStore = true;
    writeFileSync(modelsFile, JSON.stringify(models));
    if (options.blockMarker) writeFileSync(join(plan.runtime.evidence, options.blockMarker), "occupied");
    const requestFile = join(plan.runtime.evidence, "fixture-request.json");
    const args = piArgs(plan);
    args.splice(-2, 0, "--extension", join(here, "offline-fixture-extension.mjs"));
    const result = spawnSync(piExecutable, args, { cwd: plan.runtime.job, windowsHide: true,
      env: { ...piEnvironment(plan), UPSTAGE_API_KEY: synthetic, PI_WRITER_OFFLINE_FIXTURE: "yes",
        PI_WRITER_OFFLINE_REQUEST: requestFile },
      stdio: ["ignore", "pipe", "pipe"], timeout: 60_000, encoding: "utf8", maxBuffer: 1024 * 1024 });
    assert.equal(result.error?.code, undefined, "Native fixture could not complete");
    const captured = existsSync(requestFile) ? JSON.parse(readFileSync(requestFile, "utf8")) : null;
    if (options.blockMarker || options.badWire || options.badStore) {
      assert.equal(captured, null);
      if (options.badWire || options.badStore) assert.equal(existsSync(join(plan.runtime.evidence, "report-prompt.json")), true);
      return;
    }
    assert.ok(captured, redactText(result.stderr ?? "", synthetic) + " " + redactText(result.stdout ?? "", synthetic).slice(-2200));
    assert.equal(result.status, 0, redactText(result.stderr ?? "", synthetic));
    assert.deepEqual(captured, { pathname: "/v1/chat/completions", method: "POST", ...baselineProjection,
      reasoningEffort: request.reasoningEffort, reasoningEffortPresent: request.reasoningEffort !== null,
      ...(options.temperature === undefined ? {} : { temperaturePresent: true, ...temperature }) });
    const [session] = readdirSync(plan.runtime.sessions);
    const transcript = readFileSync(join(plan.runtime.sessions, session), "utf8");
    assert.equal(transcript.includes(synthetic), false);
    assert.equal(transcript.includes("[redacted]"), true);
    const events = redactText(result.stdout, synthetic);
    assert.equal(events.includes(synthetic), false);
    const trial = { transcript: jsonLines(transcript),
      events: jsonLines(events), expectedExpandedPrompt: plan.expandedPrompt, thinking: options.thinking,
      request, exitCode: result.status, checked: true };
    const proof = collectEvidence(trial);
    assert.ok(proof.success, JSON.stringify(proof));
    assert.equal(proof.snapshotIdentityVerified, true);
    if (options.temperature !== undefined) {
      assert.equal(proof.request.temperature, options.temperature);
      assert.deepEqual(proof.requestProjections, [Object.fromEntries(Object.entries(captured)
        .filter(([key]) => key !== "pathname" && key !== "method"))]);
      const mismatch = collectEvidence({ ...trial, request: { ...request, temperature: 1 } });
      assert.equal(mismatch.requestMatched, false);
      assert.equal(mismatch.success, false);
    }
  };
  run({ thinking: "off", reasoningEffort: null });
  run({ thinking: "high", reasoningEffort: "high" });
  run({ thinking: "xhigh", reasoningEffort: "xhigh" });
  for (const temperature of [0, 0.2, 2]) run({ thinking: "high", reasoningEffort: "high", temperature });
  run({ thinking: "off", reasoningEffort: null, blockMarker: "report-policy.json" });
  run({ thinking: "off", reasoningEffort: null, blockMarker: "report-prompt.json" });
  run({ thinking: "off", reasoningEffort: null, badWire: true });
  run({ thinking: "high", reasoningEffort: "high", badStore: true });
});

test("writer system staging binds pinned bytes to its absolute CLI file", (t) => {
  const { spec } = fixture(t);
  const text = "\uFEFFWrite the offline scientific fixture.\r\n";
  const writerSystem = { text, sha256: sha256(text) };
  assert.throws(() => stageJob({ ...spec, writerSystem: { ...writerSystem, sha256: sha256("unreviewed") } }),
    /Writer system prompt/);
  const plan = stageJob({ ...spec, writerSystem });
  const args = piArgs(plan);
  const flag = args.indexOf("--system-prompt");
  assert.ok(flag >= 0);
  assert.equal(readFileSync(args[flag + 1], "utf8"), text);
  assert.equal(plan.config.writerSystem.sha256, writerSystem.sha256);
  assert.equal(plan.config.writerSystem.customPromptSha256, sha256(text.slice(1)));
  chmodSync(args[flag + 1], 0o600);
  writeFileSync(args[flag + 1], "substitute");
  assert.throws(() => piArgs(plan), /integrity/);
});

test("native writer system attests the effective preamble and rejects omission", (t) => {
  if (!piExecutable) { t.skip("Set PI_WRITER_TEST_PI"); return; }
  verifyPiBinary(piExecutable);
  const { spec } = fixture(t, { crlf: true });
  const text = "\uFEFFWrite the offline scientific fixture.\r\n";
  const writerSystem = { text, sha256: sha256(text) };
  for (const mode of ["match", "omit", "change-payload"]) {
    const plan = stageJob({ ...spec, writerSystem });
    const config = { ...plan.config, identity: { ...plan.config.identity, baseUrl: "http://127.0.0.1:1/v1" } };
    const bytes = JSON.stringify(config);
    writeFileSync(plan.configPath, bytes);
    plan.configSha256 = sha256(bytes);
    const modelsPath = join(plan.runtime.agent, "models.json");
    const models = JSON.parse(readFileSync(modelsPath, "utf8"));
    models.providers[identity.provider].baseUrl = config.identity.baseUrl;
    writeFileSync(modelsPath, JSON.stringify(models));
    const args = piArgs(plan);
    const fixtureExtension = join(here, "offline-fixture-extension.mjs");
    if (mode === "omit") args.splice(args.indexOf("--system-prompt"), 2);
    if (mode === "change-payload") args.splice(args.indexOf("--extension"), 0, "--extension", fixtureExtension);
    else args.splice(-2, 0, "--extension", fixtureExtension);
    const requestFile = join(plan.runtime.evidence, "fixture-request.json");
    const result = spawnSync(piExecutable, args, { cwd: plan.runtime.job, windowsHide: true,
      env: { ...piEnvironment(plan), UPSTAGE_API_KEY: synthetic, PI_WRITER_OFFLINE_FIXTURE: "yes",
        PI_WRITER_OFFLINE_REQUEST: requestFile, PI_WRITER_OFFLINE_SYSTEM: mode },
      stdio: ["ignore", "pipe", "pipe"], timeout: 60_000, encoding: "utf8", maxBuffer: 1024 * 1024 });
    assert.equal(result.error?.code, undefined, mode);
    if (mode !== "match") {
      assert.equal(existsSync(requestFile), false, mode);
      const recorded = jsonLines(redactText(result.stdout ?? "", synthetic));
      const prompt = recorded.find((entry) => entry.entry?.customType === "pi-writer-prompt")?.entry.data;
      assert.equal(prompt?.approved, mode !== "omit", mode);
      if (mode === "change-payload") {
        const request = recorded.find((entry) => entry.entry?.customType === "pi-writer-request")?.entry.data;
        assert.equal(request?.matches, false);
        assert.equal(request?.systemPromptSha256, sha256("Substituted fixture preamble."));
      }
      continue;
    }
    assert.equal(result.status, 0, redactText(result.stderr ?? "", synthetic));
    assert.ok(existsSync(requestFile), redactText(result.stdout ?? "", synthetic).slice(-3000));
    const captured = JSON.parse(readFileSync(requestFile, "utf8"));
    const [session] = readdirSync(plan.runtime.sessions);
    const transcript = jsonLines(readFileSync(join(plan.runtime.sessions, session), "utf8"));
    const events = jsonLines(redactText(result.stdout, synthetic));
    const trial = { transcript, events, writerSystem: config.writerSystem, expectedExpandedPrompt: plan.expandedPrompt,
      thinking: "off", request: spec.request, exitCode: result.status, checked: true };
    const proof = collectEvidence(trial);
    assert.equal(proof.success, true, JSON.stringify(proof));
    assert.equal(proof.writerSystem.effectivePromptSha256, captured.systemPromptSha256);
    assert.deepEqual(captured.toolNames, [...tools].sort());
    assert.equal(captured.systemPrefix, true);
    assert.equal(proof.expandedSkillAndPrompt, true);
    const row = events.find((entry) => entry.entry?.customType === "pi-writer-prompt");
    assert.ok(row);
    assert.equal(collectEvidence({ ...trial, events: events.filter((entry) => entry !== row) }).success, false);
    const reordered = events.filter((entry) => entry !== row);
    reordered.push(row);
    assert.equal(collectEvidence({ ...trial, events: reordered }).success, false);
    const system = transcript.find((entry) => entry.type === "message" && entry.message?.role === "system");
    assert.equal(system?.message.sections?.preamble, text.slice(1));
    const changed = transcript.map((entry) => entry === system
      ? { ...entry, message: { ...entry.message, sections: { ...entry.message.sections, preamble: "Changed." } } }
      : entry);
    assert.equal(collectEvidence({ ...trial, transcript: changed }).success, false);
  }
});

test("fresh fixture launches native RPC with only six approved tools and no prompt", (t) => {
  const { spec } = fixture(t);
  if (!usePython || !piExecutable) { t.skip("Set PI_WRITER_TEST_PYTHON and PI_WRITER_TEST_PI for native staging"); return; }
  const plan = stageJob(spec);
  t.after(() => rmSync(plan.run, { force: true, recursive: true }));
  assert.deepEqual(readdirSync(plan.runtime.job).sort(), ["inputs", "skill"]);
  assert.deepEqual(readdirSync(plan.runtime.sessions), []);
  assert.equal(verifyStagedInputs(plan), true);
  const liveArgs = piArgs(plan);
  assert.equal(liveArgs.at(-2), "--");
  assert.equal(liveArgs.at(-1), "/skill:synthetic-report Create the synthetic report.\n");
  assert.equal(liveArgs[liveArgs.indexOf("--tools") + 1], tools.join(","));
  assert.equal(piEnvironment(plan).UPSTAGE_API_KEY, undefined);
  assert.notEqual(piEnvironment(plan, true).HOME, piEnvironment(plan).HOME);
  assert.ok(piArgs(plan, true).includes("rpc"));
  assert.ok(!piArgs(plan, true).includes(plan.promptArg));
  const proof = probeNative(plan);
  assert.ok(proof.success);
  assert.equal(proof.sameTools, true);
  assert.equal(proof.policy.intendedModel, true);
  assert.equal(proof.policy.thinking, "off");
  assert.deepEqual(proof.policy.activeTools, [...tools].sort());
  t.diagnostic(JSON.stringify(proof));
  assert.deepEqual(readdirSync(plan.runtime.sessions), []);
  assert.throws(() => stageJob({ ...spec, inputs: [{ path: "prior/report.md", sha256: sha256("older output") }] }));
});

test("pinned native Pi corrects only a current format failure and retains exact same-session replay", (t) => {
  if (!usePython || !piExecutable) { t.skip("Set PI_WRITER_TEST_PYTHON and PI_WRITER_TEST_PI"); return; }
  verifyPiBinary(piExecutable);
  const { spec, write, root } = fixture(t);
  const helper = write("correction-verifier.py", [
    "import hashlib, json, os, pathlib, sys",
    "assert 'UPSTAGE_API_KEY' not in os.environ",
    "assert sys.argv[1:] in (['verify', 'report.md'], ['check', 'report.md'])",
    "if sys.argv[1] == 'verify':",
    "    print(json.dumps({'status':'pass'}))",
    "    sys.exit(0)",
    "report = pathlib.Path('report.md').read_bytes()",
    "if report == b'done':",
    "    print(json.dumps({'status':'pass','report_sha256':hashlib.sha256(report).hexdigest()}))",
    "    sys.exit(0)",
    "if report == b'word':",
    "    print(json.dumps({'status':'retryable','error':'Word busy'}))",
    "    sys.exit(75)",
    "if report in (b'indentation', b'untyped-indentation'):",
    "    result = {'status':'fail','error':'line 293: unsupported indentation or Markdown hard line break','checker_details':{}}",
    "    if report == b'indentation':",
    "        result['checker_code'] = 'markdown_indentation_or_hard_line_break'",
    "    print(json.dumps(result))",
    "    sys.exit(1)",
    "if report in (b'literature', b'conditions'):",
    "    field, error = ('literature_crosswalk_issues', 'Required literature crosswalk rows differ from declared facts.') if report == b'literature' else ('condition_row_issues', 'Required rank-one condition rows differ from declared facts.')",
    "    print(json.dumps({'status':'fail','error':error, 'checker_details':{field:['Correct a declared row.']}}))",
    "    sys.exit(1)",
    "print(json.dumps({'status':'fail','error':\"line 1: unsupported inline Markdown near '*'. New hint.\", 'checker_details':{}}))",
    "sys.exit(1)",
  ].join("\n"));
  const verifier = { ...spec.verifier, helper: join(root, helper.path), helperSha256: helper.sha256 };
  const tool = (name, args) => ({ tool: name, args });
  const writeReport = (content) => tool("job_write", { path: "report.md", content });
  const editReport = (oldText, newText) => tool("job_edit", { path: "report.md", oldText, newText });
  const check = tool("verify_report", { action: "check" });
  const begin = (content = "draft") => [writeReport(content), check];
  const stop = {};
  const scenarios = [
    ["pass", [...begin("done"), stop], 0, true],
    ["legacy", [...begin(), stop], 0, false],
    ["markdown-only-literature", [...begin("literature"), stop], 0, false],
    ["one", [...begin(), stop, { ...editReport("draft", "done"), expectCorrections: 1 }, check, stop], 1, true],
    ["writer-system", [...begin(), stop, { ...editReport("draft", "done"), expectCorrections: 1 }, check, stop], 1, true],
    ["literature", [...begin("literature"), stop, { ...editReport("literature", "done"), expectCorrections: 1 }, check, stop], 1, true],
    ["indentation-then-literature", [...begin("indentation"), editReport("indentation", "literature"), check, stop,
      { ...editReport("literature", "done"), expectCorrections: 1 }, check, stop], 1, true],
    ["untyped-indentation-then-literature", [...begin("untyped-indentation"),
      editReport("untyped-indentation", "literature"), check, stop], 0, false],
    ["conditions", [...begin("conditions"), stop, { ...editReport("conditions", "done"), expectCorrections: 1 }, check, stop], 1, true],
    ["cap", [...begin(), stop, { ...check, expectCorrections: 1 }, stop, { ...check, expectCorrections: 2 }, stop], 2, false],
    ["stale", [...begin(), editReport("draft", "later"), stop], 0, false],
    ["missing-check", [writeReport("draft"), stop], 0, false],
    ["word", [...begin("word"), stop], 0, false],
    ["provider", [...begin(), { providerError: true }], 0, false],
    ["length", [...begin(), { length: true }], 0, false],
    ["abort", [...begin(), { abort: true }], 0, false],
    ["input", [...begin(), { tamperInput: true }], 0, false],
    ["timeout", [...begin(), { stall: true }], 0, false],
  ];
  for (const [label, steps, count, pass] of scenarios) {
    const mode = label === "markdown-only-literature" ? "bounded-markdown-v1" : correctionMode;
    const authorText = label === "writer-system" ? readFileSync(join(here, "scientific-writer-system.md"), "utf8") : undefined;
    const plan = stageJob({ ...spec, verifier, ...(label === "legacy" ? {} : { correction: mode }),
      ...(authorText === undefined ? {} : { writerSystem: { text: authorText, sha256: sha256(authorText) } }) });
    const loopback = "http://127.0.0.1:1/v1";
    const config = { ...plan.config, identity: { ...plan.config.identity, baseUrl: loopback } };
    const bytes = JSON.stringify(config);
    writeFileSync(plan.configPath, bytes);
    plan.configSha256 = sha256(bytes);
    const modelsFile = join(plan.runtime.agent, "models.json");
    const models = JSON.parse(readFileSync(modelsFile, "utf8"));
    models.providers[identity.provider].baseUrl = loopback;
    writeFileSync(modelsFile, JSON.stringify(models));
    const fixtureFile = join(plan.runtime.evidence, "correction-fixture.json");
    writeFileSync(fixtureFile, JSON.stringify(steps));
    const args = piArgs(plan);
    args.splice(-2, 0, "--extension", join(here, "offline-fixture-extension.mjs"));
    const native = spawnSync(piExecutable, args, { cwd: plan.runtime.job, windowsHide: true,
      env: { ...piEnvironment(plan), UPSTAGE_API_KEY: synthetic, PI_WRITER_OFFLINE_FIXTURE: "yes",
        PI_WRITER_OFFLINE_CORRECTION: fixtureFile },
      stdio: ["ignore", "pipe", "pipe"], timeout: label === "timeout" ? 8_000 : 60_000,
      encoding: "utf8", maxBuffer: 4 * 1024 * 1024 });
    assert.equal(native.error?.code, label === "timeout" ? "ETIMEDOUT" : undefined, label);
    const [session] = readdirSync(plan.runtime.sessions);
    const sessionBytes = readFileSync(join(plan.runtime.sessions, session));
    const transcript = jsonLines(sessionBytes.toString("utf8"));
    const stream = Buffer.from(redactText(native.stdout, synthetic));
    const events = jsonLines(stream.toString("utf8"));
    const settled = events.findLast((row) => row.type === "agent_settled");
    if (label === "abort") assert.equal(settled?.aborted, true);
    if (label === "provider" || label === "length") {
      const latest = events.findLast((row) => row.type === "message_end" && row.message?.role === "assistant");
      assert.equal(latest?.message.stopReason, label === "provider" ? "error" : "length", label);
    }
    const nudges = transcript.filter((row) => row.type === "custom_message");
    assert.equal(nudges.length, count, label + " " + redactText(native.stdout, synthetic).slice(-3000));
    assert.ok(nudges.every((row) => row.customType === correctionType && row.content === correctionText), label);
    const report = readFileSync(join(plan.runtime.job, "report.md"));
    assert.equal(verifyReportReplay(sessionBytes, stream, report).byteExact, true, label);
    const checked = runVerifier(plan.config, "check", { env: piEnvironment(plan) });
    const independent = checked.ok && JSON.parse(checked.output).report_sha256 === sha256(report);
    const trial = { transcript, events, expectedExpandedPrompt: plan.expandedPrompt, thinking: "off",
      request: spec.request, exitCode: native.status, checked: independent, correction: plan.config.correction,
      writerSystem: plan.config.writerSystem };
    const proof = collectEvidence(trial);
    assert.equal(proof.success, pass, label + " " + JSON.stringify(proof));
    if (["pass", "one", "writer-system", "cap", "literature", "conditions", "indentation-then-literature"].includes(label)) {
      assert.deepEqual(proof.correction, { verified: true, count }, label);
    }
    if (label === "writer-system") assert.equal(proof.writerSystem?.verified, true);
    if (label === "one") {
      const withoutNudge = events.filter((row) => row.entry?.customType !== correctionType);
      assert.equal(collectEvidence({ ...trial, events: withoutNudge }).success, false);
      const nudge = nudges[0];
      const nudgeEvent = events.find((row) => row.entry?.customType === correctionType);
      const sent = transcript.slice(transcript.indexOf(nudge) + 1).find((row) => row.customType === "pi-writer-request");
      const sentEvent = events.find((row) => row.entry?.id === sent.id);
      const moveBefore = (rows, subject, boundary) => rows.filter((row) => row !== subject)
        .flatMap((row) => row === boundary ? [subject, row] : [row]);
      const reordered = collectEvidence({ ...trial, transcript: moveBefore(transcript, sent, nudge),
        events: moveBefore(events, sentEvent, nudgeEvent) });
      assert.equal(reordered.requestMatched, true);
      assert.equal(reordered.success, false);
      const corrupt = transcript.map((row) => row.customType === correctionType
        ? { ...row, details: { ...row.details, reportSha256: sha256("altered") } } : row);
      assert.throws(() => verifyReportReplay(Buffer.from(corrupt.map(JSON.stringify).join("\n")), stream, report), /draft hash/);
      const misplaced = events.filter((row) => row !== nudgeEvent);
      const afterEdit = misplaced.findIndex((row) => row.type === "tool_execution_end" && row.toolName === "job_edit");
      misplaced.splice(afterEdit + 1, 0, nudgeEvent);
      assert.throws(() => verifyReportReplay(sessionBytes, Buffer.from(misplaced.map(JSON.stringify).join("\n")), report), /draft hash/);
    }
  }
});

function nativeDraftReview(t, evidenceOnly, turnBoundaryOnly = false, orderProbeOnly = false, pageLimitOnly = false) {
  if (!usePython || !piExecutable) { t.skip("Set PI_WRITER_TEST_PYTHON and PI_WRITER_TEST_PI"); return; }
  verifyPiBinary(piExecutable);
  const { spec, write, root } = fixture(t, { parent: tmpdir() });
  const prompt = readFileSync(join(here, "../../references/draft-review.md"), "utf8");
  const draftReview = write("references/draft-review.md", prompt);
  const figures = ["figures/one.png", "figures/two.png"].map((name) => write(name, "synthetic image bytes"));
  const sdfFiles = ["targets/gefitinib/figures/target.sdf", "targets/linezolid/figures/target.sdf"]
    .map((name) => write(name, "synthetic structure bytes"));
  const evidenceSections = reviewFixtureSections(write);
  const legacyManifest = write("legacy/job-manifest.json", JSON.stringify({ files: Object.fromEntries(
    [draftReview, ...figures].map(({ path, sha256 }) => [path, {
      sha256, bytes: statSync(join(root, path)).size,
    }]),
  ) }));
  const evidenceManifest = write("enriched/job-manifest.json", JSON.stringify({ reading_contract: "research-sections-v2",
    research_sections: evidenceSections.map(({ path }) => path), files: Object.fromEntries(
      [draftReview, ...figures, ...sdfFiles, ...evidenceSections].map(({ path, sha256 }) => [path, {
        sha256, bytes: statSync(join(root, path)).size,
      }])) }));
  const helper = write("draft-review-verifier.py", [
    "import hashlib, json, pathlib, sys",
    "digest = lambda name: hashlib.sha256(pathlib.Path(name).read_bytes()).hexdigest()",
    "if sys.argv[1] == 'verify':",
    "    print('{}')",
    "    sys.exit(0)",
    "draft = pathlib.Path('report.md').read_text(encoding='utf-8')",
    "if 'targets/gefitinib/figures/target.sdf' in draft:",
    `    paths = ${JSON.stringify(sdfFiles.map(({ path }) => path))}`,
    "    report_hash = digest('report.md') if 'forged' not in draft else '0' * 64",
    "    print(json.dumps({'status':'fail','error':'Declared SDF files are structure inputs, not images. Use the declared PNG or JPEG images.',",
    "                      'checker_code':'declared_sdf_as_markdown_image','checker_details':{'declared_sdf_image_paths':paths},",
    "                      'checker_details_truncated_count':0,'report_sha256':report_hash,",
    "                      'job_manifest_sha256':digest('job-manifest.json')}))",
    "    sys.exit(1)",
    "if draft == 'needs-format':",
    "    print(json.dumps({'status':'fail','error':\"line 1: unsupported inline Markdown near '*'.\", 'checker_details':{}}))",
    "    sys.exit(1)",
    "if draft in ('malformed-table', 'forged-malformed-table'):",
    "    details = {} if draft == 'malformed-table' else {'coded_link_lines':[2]}",
    "    print(json.dumps({'status':'fail','error':'line 292: malformed table row or missing blank line after table',",
    "                      'checker_code':'markdown_malformed_table_row','checker_details':details,",
    "                      'checker_details_truncated_count':0}))",
    "    sys.exit(1)",
    "if draft in ('missing-placements', 'undeclared-placement'):",
    "    paths = ['figures/one.png', 'figures/two.png'] if draft == 'missing-placements' else ['figures/unpinned.png']",
    "    print(json.dumps({'status':'fail','error':'Required images are missing. Duplicate placements do not replace them.',",
    "                      'checker_details':{'missing_required_images':paths}}))",
    "    sys.exit(1)",
    "if draft == 'word-failure':",
    "    print(json.dumps({'status':'retryable','error':'Word COM export timed out'}))",
    "    sys.exit(75)",
    "if draft == 'input-failure':",
    "    print(json.dumps({'status':'fail','error':'Declared input SHA-256 mismatch'}))",
    "    sys.exit(1)",
    "if draft.startswith('page-overflow'):",
    "    record = {'status':'fail','error':'PDF has 21 pages. The limit is 20.',",
    "              'checker_code':'pdf_page_limit_exceeded','pdf_pages':21,'max_pdf_pages':20,",
    "              'report_sha256':digest('report.md'),'job_manifest_sha256':digest('job-manifest.json'),",
    "              'docx_sha256':'a'*64,'pdf_sha256':'b'*64}",
    "    variant = draft.removeprefix('page-overflow')",
    "    if variant == '-mixed': record['checker_details'] = {'coded_link_lines':[1]}",
    "    if variant == '-report': record['report_sha256'] = '0'*64",
    "    if variant == '-manifest': record['job_manifest_sha256'] = '0'*64",
    "    if variant == '-artifact': record['pdf_sha256'] = 'not-a-digest'",
    "    if variant == '-limit': record.update(max_pdf_pages=19, error='PDF has 21 pages. The limit is 19.')",
    "    if variant == '-zero': record.update(pdf_pages=0, error='PDF has 0 pages. The limit is 20.')",
    "    print(json.dumps(record))",
    "    sys.exit(1)",
    "if draft in ('measured-property', 'tampered-measured-property'):",
    "    measurement = 'MP' if draft == 'measured-property' else 'untrusted label'",
    "    message = 'Use each declared measured target property row once in the measured property table. '",
    "    message += 'Copy the first two cells (target and measurement) exactly from the declared display, without translating them. '",
    "    message += \"Use expected_identity when listed. Preserve each row's value, form, method, conditions and source.\"",
    "    issue = {'code':'missing_row','row':1,'expected_identity':{'target':'alpha','measurement':measurement}}",
    "    print(json.dumps({'status':'fail','error':message,'checker_details':{'measured_property_row_issues':[issue]}}))",
    "    sys.exit(1)",
    "if draft in ('yield-order-probe', 'mixed-yield-order-probe'):",
    "    message = 'Copy each declared yield order-probe row exactly once from yield_input_distinction.order_probe_display. '",
    "    message += 'Keep original and reversed percentages in their own columns.'",
    "    details = {'order_probe_row_issues':[{'code':'missing_row','row':1}]}",
    "    if draft.startswith('mixed-'):",
    "        details['coded_link_lines'] = [2]",
    "    print(json.dumps({'status':'fail','error':message,'checker_details':details}))",
    "    sys.exit(1)",
    "print(json.dumps({'status':'pass','report_sha256':digest('report.md'),'job_manifest_sha256':digest('job-manifest.json')}))",
  ].join("\n"));
  const verifier = { ...spec.verifier, helper: join(root, helper.path), helperSha256: helper.sha256 };
  const starting = "first\nsecond\nlast";
  const writing = { tool: "job_write", args: { path: "report.md", content: starting } };
  const edit = (newText = "revised") => ({ tool: "job_edit", args: { path: "report.md", oldText: "last", newText } });
  const check = { tool: "verify_report", args: { action: "check" } };
  const read = (offset = 0) => ({ tool: "job_read", args: { path: "report.md", offset, limit: 2 } });
  const sectionRead = ({ path }, options = {}) => ({ tool: "job_read", args: { path, ...options } });
  const stop = {};
  const start = [writing, check, stop];
  const review = (step) => ({ ...step, expectReviews: 1, reviewPrompt: prompt });
  const reminderText = "If the report.md read is incomplete, continue from the next cursor returned by job_read on report.md until its next is null. "
    + "If no report page has been read, start at the first page. If the report read is complete, skip rereading it. "
    + "Finish the remaining original review instructions, then run verify_report with action check, even if you made no edits. "
    + "Finish after that fresh check passes.";
  const remind = (step) => ({ ...step, expectReminders: 1, reminderPrompt: reminderText });
  const restored = "first\nsecond\n![One](figures/one.png)\n![Two](figures/two.png)";
  const initialDefect = (content) => [{ ...writing, args: { ...writing.args, content } }, check];
  const restore = (oldText, newText = restored) => ({ tool: "job_edit", args: { path: "report.md", oldText, newText } });
  const scenarios = [
    ["reminder after partial draft read", [...start, review(read()), stop, remind(read(2)), check, stop], 1, true, starting, 1],
    ["reminder after complete draft read", [...start, review(read()), read(2), stop, remind(check), stop], 1, true, starting, 1],
    ["reminder after stale passing check", [...start, review(read()), read(2), check, edit(), stop,
      remind(check), stop], 1, true, "first\nsecond\nrevised", 1],
    ["reminder repeated stop", [...start, review(read()), stop, remind(stop)], 1, false, starting, 1],
    ["reminder excludes provider failure", [...start, review(read()), { providerError: true }], 1, false, starting, 0],
    ["reminder excludes abort", [...start, review(read()), { abort: true }], 1, false, starting, 0],
    ["reminder excludes changed inputs", [...start, review(read()), { tamperInput: true }], 1, false, starting, 0],
    ["reminder excludes Word failure", [...start, review(read()), read(2),
      restore(starting, "word-failure"), check, stop], 1, false, "word-failure", 0],
    ["reminder excludes known format failure", [...start, review(read()), read(2),
      restore(starting, "needs-format"), check, stop], 1, false, "needs-format", 0],
    ["reminder excludes already complete review", [...start, review(read()), read(2), check, stop], 1, true, starting, 0],
    ["review after restoring missing placements", [
      ...initialDefect("missing-placements"), restore("missing-placements"), check, stop,
      review(read()), read(2), check, stop,
    ], 1, true, restored],
    ["unresolved missing placements", [...initialDefect("missing-placements"), stop], 0, false, "missing-placements"],
    ["missing placements do not enable correction", [
      ...initialDefect("missing-placements"), restore("missing-placements", "needs-format"), check, stop,
    ], 0, false, "needs-format"],
    ["restored placement check became stale", [
      ...initialDefect("missing-placements"), restore("missing-placements"), check,
      restore("second", "changed"), stop,
    ], 0, false, restored.replace("second", "changed")],
    ...["word-failure", "input-failure", "undeclared-placement"].map((defect) => [
      `persistent ${defect}`, [...initialDefect(defect), restore(defect), check, stop], 0, false, restored,
    ]),
    ["review only", [...start, review(read()), read(2), check, stop], 1, true, starting],
    ["revised", [...start, review(read()), read(2), edit("last"), edit(), check, stop], 1, true, "first\nsecond\nrevised"],
    ["review after format correction", [
      { ...writing, args: { ...writing.args, content: "needs-format" } }, check, stop,
      { tool: "job_edit", args: { path: "report.md", oldText: "needs-format", newText: starting }, expectCorrections: 1 },
      check, stop, review(read()), read(2), check, stop,
    ], 1, true, starting],
    ["review after fixing measured property rows before stopping", [
      ...initialDefect("measured-property"), restore("measured-property", starting), check, stop,
      review(read()), read(2), check, stop,
    ], 1, true, starting],
    ["tampered measured property failure remains unsafe after passing check", [
      ...initialDefect("tampered-measured-property"), restore("tampered-measured-property", starting), check, stop,
    ], 0, false, starting],
    ["review after fixing a typed malformed table before stopping", [
      ...initialDefect("malformed-table"), restore("malformed-table", starting), check, stop,
      review(read()), read(2), check, stop,
    ], 1, true, starting],
    ["mixed malformed table diagnostic remains unsafe after passing check", [
      ...initialDefect("forged-malformed-table"), restore("forged-malformed-table", starting), check, stop,
    ], 0, false, starting],
    ["blocked early edit", [...start, review(edit()), read(), read(2), check, stop], 1, true, starting],
    ["partial read", [...start, review(read()), check, stop], 1, false, starting],
    ["empty stop", [...start, review(stop)], 1, false, starting],
    ["absent final recheck", [...start, review(read()), read(2), edit(), stop], 1, false, "first\nsecond\nrevised"],
    ["no automatic correction after review", [...start, review(read()), read(2),
      { tool: "job_edit", args: { path: "report.md", oldText: starting, newText: "needs-format" } }, check, stop],
    1, false, "needs-format"],
    ["stale initial check", [writing, check, edit(), stop], 0, false, "first\nsecond\nrevised"],
    ["missing initial check", [writing, stop], 0, false, starting],
    ["provider failure", [writing, check, { providerError: true }], 0, false, starting],
    ["aborted stop", [writing, check, { abort: true }], 0, false, starting],
    ["changed input", [writing, check, { tamperInput: true }], 0, false, starting],
  ];
  const [chemical, scope, , ...otherReviewSections] = evidenceSections;
  const readAll = (sections) => sections.map((section) => sectionRead(section));
  const enrichedStart = [{ tool: "verify_report", args: { action: "verify" } }, ...readAll(evidenceSections), ...start];
  const otherRereads = readAll([scope, ...otherReviewSections]);
  const waiting = JSON.stringify([{ path: chemical.path, offset: 1, column: 0 }]);
  const sdfDraft = sdfFiles.map(({ path }) => `![Structure](${path})`).join("\n");
  const initialRead = enrichedStart.slice(0, -(start.length));
  const wholeLineDraft = "x".repeat(limits.output - 592) + "\n" + '가🔬"\\'.repeat(67) + "\nlast";
  const readDraftPage = (cursor) => ({ tool: "job_read", args: { path: "report.md", ...cursor } });
  scenarios.push(
    ["legacy review turn boundary", [...start, review({ batch: [read(), read(2), check] }), check, stop],
      1, true, starting],
    ["evidence gate review turn boundary", [...enrichedStart,
      review({ batch: [read(), read(2), sectionRead(chemical), check] }), ...otherRereads,
      { batch: [sectionRead(chemical), check] }, { batch: [edit(), check] }, stop,
      { ...check, expectReminders: 1, reminderPrompt: draftReviewEvidenceReminderText + "\n[]" }, stop],
      1, true, "first\nsecond\nrevised", 1],
    ["evidence gate review turn boundary with whole-line paging", [
      ...initialRead, { ...writing, args: { ...writing.args, content: wholeLineDraft } }, check, stop,
      review(readDraftPage({})), readDraftPage({ offset: 1, column: 1 }), check,
      readDraftPage({ offset: 1, column: 0 }), sectionRead(chemical), ...otherRereads, check, stop,
    ], 1, true, wholeLineDraft],
    ["evidence gate and reminder", [...enrichedStart, review(sectionRead(chemical)), read(), read(2), edit(), check,
      ...otherRereads, sectionRead(chemical, { limit: 1 }), check, stop,
      { ...sectionRead(chemical, { offset: 1 }), expectReminders: 1,
        reminderPrompt: draftReviewEvidenceReminderText + "\n" + waiting }, edit(), check, stop],
    1, true, "first\nsecond\nrevised", 1],
    ["evidence gate cannot settle with early or skipped pages", [...enrichedStart, review(sectionRead(chemical)),
      read(), read(2), ...otherRereads, sectionRead(chemical, { offset: 1 }), check, stop], 1, false, starting],
    ["evidence gate after correcting a declared SDF image", [...initialRead, ...initialDefect(sdfDraft), stop,
      { ...restore(sdfDraft, starting), expectCorrections: 1 }, check, stop, review(read()), read(2),
      sectionRead(chemical), ...otherRereads, check, stop], 1, true, starting],
    ["evidence gate keeps an unbound SDF image failure unsafe", [...initialRead,
      ...initialDefect(sdfDraft + "\nforged"), restore(sdfDraft + "\nforged", starting), check, stop], 0, false, starting],
  );
  const overflow = "page-overflow";
  const completeReviewReads = [review(read()), read(2), sectionRead(chemical), ...otherRereads];
  const pageLimitScenarios = [
    ["evidence gate recovers a typed page overflow before review", [
      ...initialRead, ...initialDefect(overflow), restore(overflow, starting), check, stop,
      ...completeReviewReads, check, stop,
    ], 1, true, starting, 0],
    ["evidence gate does not settle on pre-review overflow", [...initialRead, ...initialDefect(overflow), stop],
      0, false, overflow, 0],
    ["evidence gate retains prior unsafe input failure across layout recovery", [
      ...initialRead, ...initialDefect("input-failure"), restore("input-failure", overflow), check,
      restore(overflow, starting), check, stop,
    ], 0, false, starting, 0],
    ["evidence gate recovers page overflow during full review", [
      ...enrichedStart, ...completeReviewReads, restore(starting, overflow), check, check,
      restore(overflow, starting), check, stop,
    ], 1, true, starting, 0],
    ["evidence gate rejects stopping on overflow during review", [
      ...enrichedStart, ...completeReviewReads, check, restore(starting, overflow), check, check, stop,
    ], 1, false, overflow, 0],
    ["evidence gate rejects stale pass after layout recovery", [
      ...enrichedStart, ...completeReviewReads, restore(starting, overflow), check,
      restore(overflow, starting), check, edit(), stop,
      { ...stop, expectReminders: 1, reminderPrompt: draftReviewEvidenceReminderText + "\n[]" },
    ], 1, false, "first\nsecond\nrevised", 1],
    ...["mixed", "report", "manifest", "artifact", "limit", "zero"].map((variant) => {
      const defect = `${overflow}-${variant}`;
      return [`evidence gate rejects ${variant} page overflow attestation`, [
        ...initialRead, ...initialDefect(defect), restore(defect, starting), check, stop,
      ], 0, false, starting, 0];
    }),
  ];
  const selected = pageLimitOnly ? pageLimitScenarios : orderProbeOnly ? [
    ["evidence gate after correcting yield order-probe rows", [...initialRead, ...initialDefect("yield-order-probe"), stop,
      { ...restore("yield-order-probe", starting), expectCorrections: 1 }, check, stop,
      review(sectionRead(chemical)), read(), read(2), check, sectionRead(chemical), ...otherRereads, check, stop],
    1, true, starting],
    ["evidence gate keeps mixed yield order-probe failure unsafe", [...initialRead,
      ...initialDefect("mixed-yield-order-probe"), restore("mixed-yield-order-probe", starting), check, stop],
    0, false, starting],
  ] : scenarios;
  for (const [label, steps, reviewCount, success, reportText, reminderCount] of selected) {
    const enforceEvidence = label.startsWith("evidence gate");
    const wholeLineCase = label.endsWith("with whole-line paging");
    if (label.includes("review turn boundary") !== turnBoundaryOnly || !turnBoundaryOnly && enforceEvidence !== evidenceOnly) continue;
    const manifest = enforceEvidence ? write("job-manifest.json", readFileSync(join(root, evidenceManifest.path)))
      : write("job-manifest.json", readFileSync(join(root, legacyManifest.path)));
    const correction = label === "review only" ? undefined : correctionMode;
    const authorText = label === "revised" ? readFileSync(join(here, "scientific-writer-system.md"), "utf8") : undefined;
    const reviewSpec = { ...spec, verifier, inputs: [...spec.inputs, draftReview, manifest, ...figures,
      ...(enforceEvidence ? [...evidenceSections, ...sdfFiles] : [])],
      ...(correction === undefined ? {} : { correction }),
      draftReview: { ...draftReview, ...(reminderCount === undefined ? {} : { reminder: true }),
        ...(enforceEvidence ? { evidence: reviewEvidenceVersion } : {}),
        ...(wholeLineCase ? { paging: wholeReportLinePaging } : {}) },
      ...(authorText === undefined ? {} : { writerSystem: { text: authorText, sha256: sha256(authorText) } }) };
    const plan = stageJob(reviewSpec);
    if (wholeLineCase) assert.equal(plan.config.draftReview.paging, wholeReportLinePaging);
    if (label === "review only") assert.equal(Object.hasOwn(plan.config, "correction"), false);
    const config = { ...plan.config, identity: { ...plan.config.identity, baseUrl: "http://127.0.0.1:1/v1" } };
    const policyBytes = JSON.stringify(config);
    writeFileSync(plan.configPath, policyBytes);
    plan.configSha256 = sha256(policyBytes);
    const modelsPath = join(plan.runtime.agent, "models.json");
    const models = JSON.parse(readFileSync(modelsPath, "utf8"));
    models.providers[identity.provider].baseUrl = config.identity.baseUrl;
    writeFileSync(modelsPath, JSON.stringify(models));
    const script = join(plan.runtime.evidence, "draft-review-fixture.json");
    writeFileSync(script, JSON.stringify(steps));
    const args = piArgs(plan);
    args.splice(-2, 0, "--extension", join(here, "offline-fixture-extension.mjs"));
    const native = spawnSync(piExecutable, args, { cwd: plan.runtime.job, windowsHide: true,
      env: { ...piEnvironment(plan), UPSTAGE_API_KEY: synthetic, PI_WRITER_OFFLINE_FIXTURE: "yes",
        PI_WRITER_OFFLINE_CORRECTION: script },
      stdio: ["ignore", "pipe", "pipe"], timeout: 60_000, encoding: "utf8", maxBuffer: 4 * 1024 * 1024 });
    assert.equal(native.error?.code, undefined, label);
    const [session] = readdirSync(plan.runtime.sessions);
    const sessionBytes = readFileSync(join(plan.runtime.sessions, session));
    const transcript = jsonLines(sessionBytes.toString("utf8"));
    const stream = Buffer.from(redactText(native.stdout, synthetic));
    const events = jsonLines(stream.toString("utf8"));
    const custom = transcript.filter((row) => row.type === "custom_message");
    const correctionCount = ["review after format correction", "evidence gate after correcting a declared SDF image",
      "evidence gate after correcting yield order-probe rows"].includes(label) ? 1 : 0;
    assert.deepEqual(custom.map((row) => row.customType),
      [...Array(correctionCount).fill(correctionType), ...Array(reviewCount).fill(draftReviewType),
        ...Array(reminderCount ?? 0).fill("pi-writer-draft-review-reminder")], label);
    if (["evidence gate recovers page overflow during full review",
      "evidence gate rejects stopping on overflow during review"].includes(label)) {
      assert.ok(transcript.some(({ message }) => message?.toolName === "verify_report" && message.isError
        && message.content[0].text === "Revise the over-limit report.md before checking it again."), label);
    }
    const report = readFileSync(join(plan.runtime.job, "report.md"));
    assert.equal(report.toString("utf8"), reportText, label);
    const verifyReplay = (session = sessionBytes, eventStream = stream) => verifyReportReplay(session, eventStream, report,
      { draftReview: config.draftReview, inputRoot: config.root, inputs: config.inputs });
    if (!success) {
      assert.throws(() => verifyReplay(), /draft review/i, label);
      continue;
    }
    const replay = verifyReplay();
    if (wholeLineCase) {
      const reviewAt = transcript.indexOf(custom.find((row) => row.customType === draftReviewType));
      const resultMessages = transcript.slice(reviewAt + 1).map((row) => row.message)
        .filter((message) => message?.role === "toolResult");
      const readPages = resultMessages.filter((message) => message.toolName === "job_read")
        .slice(0, 3).map((message) => JSON.parse(message.content[0].text));
      assert.deepEqual(readPages.map(({ offset, column, next }) => ({ offset, column, next })), [
        { offset: 0, column: 0, next: { offset: 1, column: 0 } },
        { offset: 1, column: 1, next: null },
        { offset: 1, column: 0, next: null },
      ]);
      const denied = resultMessages.filter((message) => message.toolName === "verify_report" && message.isError);
      assert.equal(denied.length, 1);
      assert.match(denied[0].content[0].text, /complete current report.*"offset":1,"column":0/i);
      assert.equal(replay.draftReview.evidenceFilesRead, 11);
      const { paging, ...legacy } = config.draftReview;
      for (const [draftReview, expected] of [[legacy, /Draft review page differs/],
        [{ ...legacy, paging: "unknown" }, /Invalid reviewed draft paging mode/]]) {
        assert.throws(() => verifyReportReplay(sessionBytes, stream, report,
          { draftReview, inputRoot: config.root, inputs: config.inputs }), expected);
      }
    }
    if (orderProbeOnly) {
      assert.equal(replay.draftReview.evidenceFilesRead, 11);
      const denied = transcript.filter((row) => row.message?.role === "toolResult"
        && row.message.toolName === "verify_report" && row.message.isError);
      assert.equal(denied.length, 1);
      assert.match(denied[0].message.content[0].text, /Complete the review evidence rereads/);
    }
    if (turnBoundaryOnly && !wholeLineCase) {
      const reviewAt = transcript.indexOf(custom.find((row) => row.customType === draftReviewType));
      const denied = transcript.slice(reviewAt + 1).filter((row) => row.message?.role === "toolResult"
        && row.message.toolName === "verify_report" && row.message.isError).map((row) => row.message.content[0].text);
      assert.equal(denied.filter((message) => message.includes("required review reads")).length, enforceEvidence ? 2 : 1);
      assert.equal(denied.filter((message) => message.includes("review edit and final check")).length, enforceEvidence ? 1 : 0);
      if (enforceEvidence) {
        assert.equal(replay.draftReview.evidenceFilesRead, 11);
        const deniedReads = transcript.slice(reviewAt + 1).filter((row) => row.message?.role === "toolResult"
          && row.message.toolName === "job_read" && row.message.isError);
        assert.equal(deniedReads.length, 1);
        assert.match(deniedReads[0].message.content[0].text, /report\.md.*next cursor is null.*next assistant turn/i);
        assert.doesNotMatch(deniedReads[0].message.content[0].text, /first evidence|last evidence/);
      }
    }
    assert.equal(replay.draftReview.finalReportSha256, sha256(report), label);
    const reviewedDraft = wholeLineCase ? wholeLineDraft
      : label === "review after restoring missing placements" ? restored : starting;
    assert.equal(replay.draftReview.startingReportSha256, sha256(reviewedDraft), label);
    if (label === "blocked early edit") assert.equal(replay.failedAttempts, 1);
    const checked = runVerifier(config, "check", { env: piEnvironment(plan) });
    const trial = { transcript, events, expectedExpandedPrompt: plan.expandedPrompt, thinking: "off",
      request: spec.request, exitCode: native.status, checked: checked.ok, correction,
      draftReview: config.draftReview, draftReviewReplay: replay.draftReview, writerSystem: config.writerSystem, inputs: config.inputs };
    const proof = collectEvidence(trial);
    assert.equal(proof.success, true, label);
    assert.deepEqual(proof.correction, correction === undefined ? undefined : { verified: true, count: correctionCount }, label);
    if (reminderCount !== undefined) assert.equal(replay.draftReview.reminderCount, reminderCount);
    if (label === "evidence gate and reminder") {
      const encode = (rows) => Buffer.from(rows.map(JSON.stringify).join("\n"));
      assert.equal(replay.draftReview.evidenceFilesRead, 11);
      assert.equal(replay.failedAttempts, 1);
      const mutations = events.filter((row) => row.type === "tool_execution_end" && row.isError === false
        && ["job_write", "job_edit"].includes(row.toolName));
      assert.deepEqual(mutations.map(({ toolName }) => toolName), ["job_write", "job_edit"]);
      for (const { toolCallId, toolName } of mutations) {
        const start = events.find((row) => row.type === "tool_execution_start" && row.toolCallId === toolCallId);
        assert.equal(start?.args.path, "report.md");
        for (const overrides of [{ path: "other/report.md" },
          toolName === "job_write" ? { content: "different write" } : { newText: "different edit" }]) {
          const conflicting = events.map((row) => row === start ? { ...row, args: { ...row.args, ...overrides } } : row);
          assert.throws(() => verifyReplay(sessionBytes, encode(conflicting)), /draft review tool execution order/i, toolName);
        }
      }
      const marker = custom[0];
      assert.equal(replay.draftReview.evidenceSha256, marker.details.evidenceSha256);
      const reminder = custom[1];
      assert.deepEqual(reminder.details.pendingEvidence, JSON.parse(waiting));
      const finalPage = transcript.findLast((row) => row.message?.role === "toolResult" && row.message.toolName === "job_read");
      const pageId = finalPage.message.toolCallId;
      const forge = (result) => ({ ...result, content: [{ type: "text", text: "forged page" }] });
      assert.throws(() => verifyReplay(encode(transcript.map((row) => row === finalPage
        ? { ...row, message: forge(row.message) } : row)), encode(events.map((row) =>
        row.type === "tool_execution_end" && row.toolCallId === pageId ? { ...row, result: forge(row.result) } : row))),
      /draft review page differs/i);
      const checkStart = events.find((row) => row.type === "tool_execution_start"
        && row.toolCallId === replay.draftReview.finalCheckCallId);
      const tooEarly = events.filter((row) => row !== checkStart);
      tooEarly.splice(tooEarly.findIndex((row) => row.type === "tool_execution_end" && row.toolCallId === pageId), 0, checkStart);
      assert.throws(() => verifyReplay(sessionBytes, encode(tooEarly)), /draft review.*execution order/i);
      const disable = { ...config.draftReview, evidence: undefined };
      assert.throws(() => verifyReportReplay(sessionBytes, stream, report, { draftReview: disable }), /continuation record/i);
      assert.throws(() => verifyReportReplay(sessionBytes, stream, report, { draftReview: config.draftReview }), /pinned staged inputs/i);
      const remaining = { ...reminder.details, pendingEvidence: [] };
      const forgedReminder = { ...reminder, details: remaining, content: draftReviewEvidenceReminderText + "\n[]" };
      assert.throws(() => verifyReplay(encode(transcript.map((row) => row === reminder ? forgedReminder : row)),
        encode(events.map((row) => row.entry?.id === reminder.id ? { ...row, entry: forgedReminder } : row))),
      /draft review reminder pending state/i);
      const staged = join(config.root, chemical.path);
      const original = readFileSync(staged);
      chmodSync(staged, 0o600);
      try {
        writeFileSync(staged, Buffer.alloc(original.length, 0x61));
        assert.throws(() => verifyReplay(), /integrity/i);
      } finally {
        writeFileSync(staged, original);
      }
      const offlineEvents = join(plan.runtime.evidence, "fixture-events.jsonl");
      const offlineSpec = join(plan.runtime.evidence, "fixture-reviewed-spec.json");
      writeFileSync(offlineEvents, stream);
      writeFileSync(offlineSpec, JSON.stringify(reviewSpec));
      const cli = spawnSync(process.execPath, [join(here, "verify-report-replay.mjs"),
        "--session", join(plan.runtime.sessions, session), "--events", offlineEvents,
        "--report", join(config.root, "report.md"), "--reviewed-spec", offlineSpec], { encoding: "utf8" });
      assert.equal(cli.status, 0, cli.stderr);
      assert.equal(JSON.parse(cli.stdout).draftReview.evidenceFilesRead, 11);
    }
    if (label === "evidence gate after correcting a declared SDF image") {
      assert.equal(replay.draftReview.evidenceFilesRead, 11);
      assert.equal(replay.edits, 1);
      assert.equal(collectEvidence({ ...trial, inputs: undefined }).success, false);
    }
    if (label === "reminder after partial draft read") {
      const encode = (rows) => Buffer.from(rows.map(JSON.stringify).join("\n"));
      const saved = custom.at(-1);
      const marker = events.find((row) => row.entry?.id === saved.id);
      assert.deepEqual(saved.details.next, { offset: 2, column: 0 });
      const cursor = { ...saved.details, next: null };
      const forgedSession = transcript.map((row) => row === saved ? { ...row, details: cursor } : row);
      const forgedEvents = events.map((row) => row === marker ? { ...row, entry: { ...row.entry, details: cursor } } : row);
      assert.throws(() => verifyReplay(encode(forgedSession), encode(forgedEvents)), /draft review.*reminder/i);
      const request = events.slice(events.indexOf(marker) + 1).find((row) => row.entry?.customType === "pi-writer-request");
      const moved = events.filter((row) => row !== request);
      moved.splice(moved.indexOf(marker), 0, request);
      assert.throws(() => verifyReplay(sessionBytes, encode(moved)), /draft review.*reminder/i);
      assert.throws(() => verifyReportReplay(sessionBytes, stream, report, {
        draftReview: { ...config.draftReview, reminder: undefined },
      }), /draft review.*reminder/i);
      const eventFile = join(plan.runtime.evidence, "fixture-events.jsonl");
      const specFile = join(plan.runtime.evidence, "fixture-reviewed-spec.json");
      writeFileSync(eventFile, stream);
      const offline = (...extra) => spawnSync(process.execPath, [join(here, "verify-report-replay.mjs"),
        "--session", join(plan.runtime.sessions, session), "--events", eventFile,
        "--report", join(plan.runtime.job, "report.md"), ...extra], { encoding: "utf8" });
      assert.equal(offline().status, 1);
      writeFileSync(specFile, JSON.stringify(reviewSpec));
      const cli = offline("--reviewed-spec", specFile);
      assert.equal(cli.status, 0, cli.stderr);
      assert.equal(JSON.parse(cli.stdout).draftReview.reminderCount, 1);
      for (const invalid of [
        { ...reviewSpec, draftReview: { ...reviewSpec.draftReview, reminder: undefined } },
        { ...reviewSpec, inputs: reviewSpec.inputs.map((entry) => entry.path === manifest.path
          ? { ...entry, sha256: sha256("wrong job manifest") } : entry) },
      ]) {
        writeFileSync(specFile, JSON.stringify(invalid));
        assert.equal(offline("--reviewed-spec", specFile).status, 1);
      }
    }
    if (label === "revised") {
      assert.equal(replay.edits, 1);
      assert.equal(replay.failedAttempts, 1);
      const rejectedEdit = transcript.find((row) => row.type === "message" && row.message?.role === "toolResult"
        && row.message.toolName === "job_edit" && row.message.isError);
      assert.equal(rejectedEdit?.message.content[0]?.text, identicalEditHint);
      const eventBytes = (rows) => Buffer.from(rows.map(JSON.stringify).join("\n"));
      const marker = events.find((row) => row.entry?.customType === draftReviewType);
      const request = events.slice(events.indexOf(marker) + 1).find((row) => row.entry?.customType === "pi-writer-request");
      assert.throws(() => verifyReplay(sessionBytes, eventBytes(events.filter((row) => row !== request))), /request/i);
      const reordered = events.filter((row) => row !== request);
      reordered.push(request);
      assert.throws(() => verifyReplay(sessionBytes, eventBytes(reordered)), /request/i);
      assert.throws(() => verifyReplay(sessionBytes, eventBytes([...events, marker])), /continuation record/i);
      assert.throws(() => verifyReplay(sessionBytes, eventBytes(events.filter((row) => row !== marker))), /continuation record/i);
      const lastCheckStart = events.find((row) => row.type === "tool_execution_start"
        && row.toolCallId === replay.draftReview.finalCheckCallId);
      const earlyCheck = events.filter((row) => row !== lastCheckStart);
      earlyCheck.splice(earlyCheck.indexOf(request) + 1, 0, lastCheckStart);
      assert.throws(() => verifyReplay(sessionBytes, eventBytes(earlyCheck)), /draft review.*(?:order|rechecked)/i);
      const results = transcript.filter((row) => row.type === "message" && row.message?.role === "toolResult");
      const finalPage = results.findLast((row) => row.message.toolName === "job_read");
      const afterEdit = results.find((row) => row.message.toolName === "job_edit" && row.message.isError === false);
      const afterCheck = results.find((row) => row.message.toolCallId === replay.draftReview.finalCheckCallId);
      assert.ok(finalPage && afterEdit && afterCheck);
      for (const later of [afterEdit, afterCheck]) {
        const reorderedSession = transcript.filter((row) => row !== finalPage);
        reorderedSession.splice(reorderedSession.indexOf(later) + 1, 0, finalPage);
        assert.throws(() => verifyReplay(eventBytes(reorderedSession)), /draft review.*completion order/i);
      }
      const unknown = { ...custom[0], customType: "unknown-review", id: "extra" };
      assert.equal(collectEvidence({ ...trial, transcript: [...transcript, unknown] }).success, false);
      assert.equal(collectEvidence({ ...trial, draftReview: undefined }).success, false);
    }
  }
}

test("pinned native draft review reads the starting draft and rechecks the final bytes once",
  (t) => nativeDraftReview(t, false));

test("pinned native evidence rereads bind reminder, pages, order and final report",
  (t) => nativeDraftReview(t, true));

test("pinned native yield order-probe correction preserves evidence review and byte replay",
  (t) => nativeDraftReview(t, true, false, true));

test("pinned native review turn boundaries deny batched reads and edits before checks",
  (t) => nativeDraftReview(t, undefined, true));

test("pinned native page overflow recovers only with a revised current passing check",
  (t) => nativeDraftReview(t, true, false, false, true));

test("staging accepts the comparison-sized bundle and rejects 513 files", (t) => {
  const { spec, root, write } = fixture(t);
  assert.throws(() => stageJob({ ...spec, inputs: Array(513).fill(spec.inputs[0]) }), /manifest size/);
  assert.throws(() => stageJob({ ...spec, inputs: Array(512).fill(spec.inputs[0]) }), /duplicate/i);
  const moduleFiles = Array.from({ length: 288 }, (_, index) => write("facts/module-" + index + ".txt", "a"));
  const large = [write("raw/route/tree.json", Buffer.alloc(46_545_441, 97)),
    write("raw/molecule/tree.json", Buffer.alloc(29_000_000, 97))];
  const partial = [...spec.inputs, ...moduleFiles, ...large];
  const already = partial.reduce((sum, item) => sum + statSync(join(root, item.path)).size, 0);
  const inputs = [...partial, write("facts/padding.txt", Buffer.alloc(80_429_249 - already, 97))];
  const plan = stageJob({ ...spec, inputs });
  t.after(() => rmSync(plan.run, { force: true, recursive: true }));
  assert.equal(plan.config.inputs.length, 293);
  assert.equal(plan.config.inputs.reduce((sum, item) => sum + statSync(join(plan.runtime.job, item.path)).size, 0), 80_429_249);
  assert.deepEqual(plan.config.inputs, inputs);
});

test("staging rejects a single file over 64 MiB and a manifest over 128 MiB", (t) => {
  const { spec, root, write } = fixture(t);
  const content = Buffer.alloc(limits.input);
  const digest = sha256(content);
  const first = write("first.txt", "");
  const second = write("second.txt", "");
  truncateSync(join(root, first.path), limits.input + 1);
  assert.throws(() => stageJob({ ...spec, inputs: [{ ...first, sha256: digest }, ...spec.inputs] }), /File exceeds limit/);
  truncateSync(join(root, first.path), limits.input);
  truncateSync(join(root, second.path), limits.input);
  assert.throws(() => stageJob({ ...spec, inputs: [{ ...first, sha256: digest }, { ...second, sha256: digest }, ...spec.inputs] }),
    /manifest exceeds byte budget/);
});
