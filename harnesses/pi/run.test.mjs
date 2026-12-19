import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import { existsSync, mkdirSync, mkdtempSync, readFileSync, readdirSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { test } from "node:test";
import { inside, plainDirectory, sha256 } from "./files.mjs";
import { databaseFromPaths, parseCli, runComparison, snapshotInputs } from "./run.mjs";

const here = dirname(fileURLToPath(import.meta.url));
const args = ["--pi-exe", "pi.exe", "--opencode-exe", "opencode.exe", "--python", "python.exe",
  "--job", "prepared folder", "--prompt", "prompt.md", "--out", "new output"];

function fixture(t) {
  const parent = plainDirectory(resolve(tmpdir()));
  const root = mkdtempSync(join(parent, "pi-relocated-"));
  t.after(() => {
    assert.ok(inside(parent, plainDirectory(root)));
    rmSync(root, { recursive: true, force: true });
  });
  const job = join(root, "prepared job");
  mkdirSync(join(job, "guides"), { recursive: true });
  const skillPath = "guides/SKILL.md";
  const skill = "---\r\nname: synthesis-report\r\ndescription: Test fixture\r\n---\r\nWrite the report.\r\n";
  const manifest = { format: "solar-report-job", schema_version: 1, status: "prepared", skill: skillPath,
    files: { [skillPath]: { bytes: Buffer.byteLength(skill), sha256: sha256(skill) } } };
  const manifestPath = join(job, "job-manifest.json");
  const save = () => writeFileSync(manifestPath, JSON.stringify(manifest));
  writeFileSync(join(job, skillPath), skill);
  writeFileSync(join(job, "undeclared.txt"), "excluded");
  save();
  return { root, job, skill, skillPath, manifest, manifestPath, save };
}

test("public adapter defaults to prepare-only and accepts one explicit live switch", () => {
  assert.equal(parseCli(args).run, false);
  assert.equal(parseCli(args).thinking, "high");
  assert.equal(parseCli([...args, "--run", "--thinking", "off"]).run, true);
  for (const invalid of [args.slice(2), [...args, "--thinking", "max"], [...args, "--out", "elsewhere"],
    [...args, "--run", "--run"], [...args, "--unknown"]]) {
    assert.throws(() => parseCli(invalid));
  }
});

test("CLI generic exception gives phase-neutral guidance without exposing paths",
  { skip: process.platform !== "win32" }, (t) => {
    const { root, job } = fixture(t);
    const out = join(root, "new output");
    const result = spawnSync(process.execPath, [join(here, "run.mjs"),
      "--pi-exe", join(root, "missing-pi.exe"), "--opencode-exe", "opencode.exe", "--python", "python.exe",
      "--job", job, "--prompt", "prompt.md", "--out", out], {
      encoding: "utf8", windowsHide: true, timeout: 10_000,
    });
    assert.equal(result.status, 1);
    assert.equal(result.stdout, "");
    assert.equal(result.stderr.trim(), "Pi comparison failed. Check local prerequisites and any saved run evidence.");
    assert.equal(existsSync(out), false);
  });

test("temperature is optional and accepts only finite decimals from zero through two", () => {
  assert.equal(Object.hasOwn(parseCli(args), "temperature"), false);
  for (const [raw, expected] of [["0", 0], [".2", 0.2], ["2", 2]]) {
    assert.equal(parseCli([...args, "--temperature", raw]).temperature, expected);
  }
  for (const raw of ["", " ", "warm", "NaN", "Infinity", "-0.01", "2.01", "0x1", "1e999"]) {
    assert.throws(() => parseCli([...args, `--temperature=${raw}`]), /finite decimal/);
  }
  assert.throws(() => parseCli([...args, "--temperature", "0", "--temperature", "2"]));
  assert.throws(() => parseCli([...args, "--temperature"]));
});

test("writer system prompt is opt-in and accepts a single package switch", () => {
  assert.equal(parseCli(args)["writer-system"], undefined);
  assert.equal(parseCli([...args, "--writer-system"])["writer-system"], true);
  assert.throws(() => parseCli([...args, "--writer-system", "--writer-system"]));
  assert.throws(() => parseCli([...args, "--writer-system=other.md"]));
});

test("draft review is opt-in with an explicit declared reference path", () => {
  assert.equal(parseCli(args)["review-draft"], undefined);
  assert.equal(parseCli([...args, "--review-draft", "targets/demo/references/draft-review.md"])["review-draft"],
    "targets/demo/references/draft-review.md");
  for (const path of ["../draft-review.md", "references/other.md", "C:/draft-review.md", ""]) {
    assert.throws(() => parseCli([...args, `--review-draft=${path}`]));
  }
});

test("review completion reminder requires explicit draft review", () => {
  assert.throws(() => parseCli([...args, "--review-reminder"]));
  const review = [...args, "--review-draft", "references/draft-review.md"];
  assert.equal(parseCli(review)["review-reminder"], undefined);
  assert.equal(parseCli([...review, "--review-reminder"])["review-reminder"], true);
  assert.throws(() => parseCli([...review, "--review-reminder", "--review-reminder"]));
});

test("enriched evidence rereads require explicit draft review without changing the default", () => {
  assert.equal(parseCli(args)["review-evidence"], undefined);
  assert.throws(() => parseCli([...args, "--review-evidence"]));
  const review = [...args, "--review-draft", "references/draft-review.md", "--review-evidence"];
  assert.equal(parseCli(review)["review-evidence"], true);
  assert.throws(() => parseCli([...review, "--review-evidence"]));
});

test("database discovery handles spaces and CRLF and rejects ambiguity and relative output", () => {
  const path = join(resolve(tmpdir()), "configured location", "opencode.db");
  assert.equal(databaseFromPaths("home irrelevant\r\ndb     " + path + "\r\nlog irrelevant\r\n"), path);
  for (const invalid of ["db relative.db\r\n", "database " + path, `db ${path}\ndb ${path}`]) {
    assert.throws(() => databaseFromPaths(invalid), /one absolute database path/);
  }
});

test("relocated prepared input source copies only declared bytes and rejects an existing report", (t) => {
  const { job, skillPath, skill } = fixture(t);
  const { files } = snapshotInputs(job);
  assert.deepEqual(files.map(({ path }) => path), ["job-manifest.json", skillPath]);
  assert.equal(files[1].bytes.toString(), skill);
  writeFileSync(join(job, "REPORT.md"), "prior result");
  assert.throws(() => snapshotInputs(job), /no existing report/);
});

test("snapshot rejects byte count mismatch, hash mutation and traversal", (t) => {
  const { job, skillPath, skill, manifest, save } = fixture(t);
  const fingerprint = manifest.files[skillPath];
  fingerprint.bytes++;
  save();
  assert.throws(() => snapshotInputs(job), /byte count does not match/);
  fingerprint.bytes--;
  writeFileSync(join(job, skillPath), skill.replace("Write", "Check"));
  assert.throws(() => snapshotInputs(job), /integrity mismatch/);
  writeFileSync(join(job, skillPath), skill);
  manifest.files["../outside"] = fingerprint;
  save();
  assert.throws(() => snapshotInputs(job), /relative filename/);
});

test("offline prepare with native binary pins and relocated prepared job", async (t) => {
  const { PI_WRITER_TEST_PI: piExe, PI_WRITER_TEST_OPENCODE: opencodeExe, PI_WRITER_TEST_PYTHON: python } = process.env;
  if (!piExe || !opencodeExe || !python) {
    t.skip("Set the three PI_WRITER_TEST executable paths for full offline prepare");
    return;
  }
  const { root, job, skillPath, skill, manifest, manifestPath, save } = fixture(t);
  const out = join(root, "run space");
  const database = join(root, "placeholder db");
  const prompt = join(root, "explicit prompt.txt");
  const promptBytes = Buffer.from("Use the fixture.\r\nKeep the prompt bytes.\r\n");
  writeFileSync(database, "placeholder only; OpenCode is never started against it");
  writeFileSync(prompt, promptBytes);
  const prepareArgs = ["--pi-exe", piExe, "--opencode-exe", opencodeExe, "--python", python,
    "--job", job, "--prompt", prompt, "--opencode-db", database];
  const options = parseCli([...prepareArgs, "--out", out]);
  const before = readFileSync(manifestPath);
  const result = await runComparison(options);
  assert.equal(result.mode, "prepare-only");
  assert.equal(result.success, true);
  assert.equal(result.declaredFiles, 1);
  assert.deepEqual(readFileSync(manifestPath), before);
  assert.deepEqual(readFileSync(join(out, "inputs", "comparison-prompt.txt")), promptBytes);
  assert.equal(readFileSync(join(result.run, "job", skillPath), "utf8"), skill);
  assert.deepEqual(readdirSync(join(result.run, "sessions")), []);
  assert.deepEqual(readdirSync(join(out, "runs")), [result.run.split(/[\\/]/u).at(-1)]);
  assert.equal(existsSync(join(result.run, "job", "undeclared.txt")), false);
  assert.equal(existsSync(join(result.run, "job", "report.md")), false);
  const spec = readFileSync(join(out, "reviewed-spec.json"));
  assert.equal(sha256(spec), result.specSha256);
  assert.equal(Object.hasOwn(JSON.parse(spec).request, "temperature"), false);
  const policyRequest = (run) => JSON.parse(readFileSync(join(run, "evidence", "policy.json"))).request;
  assert.equal(Object.hasOwn(policyRequest(result.run), "temperature"), false);
  for (const source of ["check_report.py", "condition_display.py"]) {
    const expected = readFileSync(resolve(here, "../../scripts", source));
    assert.deepEqual(readFileSync(join(result.run, "verifier", "public", source)), expected);
    assert.ok(JSON.parse(spec).verifier.dependencies.some((pin) =>
      pin.path === "public/" + source && pin.sha256 === sha256(expected)));
  }
  await assert.rejects(runComparison(options), { code: "EEXIST" });

  const customOut = join(root, "temperature run");
  const custom = await runComparison(parseCli([...prepareArgs, "--out", customOut, "--temperature", "0.2", "--writer-system"]));
  const customSpec = readFileSync(join(customOut, "reviewed-spec.json"));
  assert.equal(custom.success, true);
  assert.equal(sha256(customSpec), custom.specSha256);
  assert.equal(JSON.parse(customSpec).request.temperature, 0.2);
  assert.equal(policyRequest(custom.run).temperature, 0.2);
  const writerBytes = readFileSync(join(here, "scientific-writer-system.md"));
  assert.deepEqual(JSON.parse(customSpec).writerSystem, { text: writerBytes.toString("utf8"), sha256: sha256(writerBytes) });
  assert.deepEqual(readFileSync(join(custom.run, "evidence", "writer-system.md")), writerBytes);
  assert.equal(Object.hasOwn(JSON.parse(spec), "writerSystem"), false);

  const guide = "references/draft-review.md";
  const guideBytes = Buffer.from("Review the current draft.");
  mkdirSync(join(job, "references"));
  writeFileSync(join(job, guide), guideBytes);
  manifest.files[guide] = { bytes: guideBytes.length, sha256: sha256(guideBytes) };
  manifest.reading_contract = "research-sections-v2";
  manifest.research_sections = [];
  save();
  const incomplete = join(root, "incomplete evidence run");
  const rejected = spawnSync(process.execPath, [join(here, "run.mjs"), ...prepareArgs, "--out", incomplete,
    "--review-draft", guide, "--review-evidence"], { encoding: "utf8" });
  assert.equal(rejected.status, 1);
  assert.match(rejected.stderr, /review evidence pin: report-facts\/research-sections\/chemical_interpretation\.json/);
  assert.equal(existsSync(incomplete), false);
});
