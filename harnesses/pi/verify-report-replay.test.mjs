import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import { mkdtempSync, rmdirSync, unlinkSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { test } from "node:test";
import { fileURLToPath } from "node:url";
import { sha256 } from "./files.mjs";
import { verifyReportReplay } from "./verify-report-replay.mjs";

const jsonl = (items) => Buffer.from(items.map((item) => JSON.stringify(item)).join("\r\n") + "\r\n");
const initial = "\uFEFF# Report\r\nOriginal $&\r\n";
const final = Buffer.from("# Report\r\n수정 $&\r\n");

function fixture() {
  const header = { type: "session", id: "synthetic" };
  const session = [header];
  const events = [{ ...header }];
  function mutation(id, name, args, isError = false) {
    const call = { type: "toolCall", id, name, arguments: args };
    const result = { role: "toolResult", toolCallId: id, toolName: name, isError };
    const end = { type: "tool_execution_end", toolCallId: id, toolName: name, isError };
    session.push({ type: "message", message: { role: "assistant", content: [call] } },
      { type: "message", message: result });
    events.push(end);
    return { call, result, end };
  }
  const write = mutation("write", "job_write", { path: "report.md", content: initial });
  mutation("failed", "job_edit", { path: "different.md", oldText: "", newText: "discarded" }, true);
  const edit = mutation("edit", "job_edit", { path: "report.md", oldText: "Original", newText: "수정" });
  return { session, events, write, edit,
    replay: (expected = final) => verifyReportReplay(jsonl(session), jsonl(events), expected) };
}

test("replays one write and a literal edit with exact UTF-8 and only metadata in output", () => {
  const { session, events, replay } = fixture();
  assert.deepEqual(replay(), { byteExact: true, writes: 1, edits: 1, failedAttempts: 1,
    bytes: final.length, reportSha256: sha256(final), sessionSha256: sha256(jsonl(session)),
    eventsSha256: sha256(jsonl(events)) });
});

test("uses completion order and rejects different final bytes", () => {
  const { events, replay } = fixture();
  assert.throws(() => replay(Buffer.from(final.toString().replace(/\r\n/gu, "\n"))), /differs from final/);
  [events[1], events[3]] = [events[3], events[1]];
  assert.throws(() => replay(), /prior write/);
});

test("rejects missing, duplicate, wrong-tool and inconsistent mutation evidence", () => {
  const missing = fixture();
  missing.events.pop();
  assert.throws(() => missing.replay(), /Incomplete/);
  const duplicate = fixture();
  duplicate.events[3] = { ...duplicate.write.end };
  assert.throws(() => duplicate.replay(), /events do not correlate/);
  const wrongTool = fixture();
  wrongTool.edit.end.toolName = "job_read";
  assert.throws(() => wrongTool.replay(), /events do not correlate/);
  const disagree = fixture();
  disagree.edit.result.isError = true;
  assert.throws(() => disagree.replay(), /events do not correlate/);
  const otherSession = fixture();
  otherSession.events[0].id = "different";
  assert.throws(() => otherSession.replay(), /identities differ/);
});

test("rejects a non-root mutation, an unknown edit and a nonunique literal", () => {
  const wrongTarget = fixture();
  wrongTarget.write.call.arguments.path = "other/report.md";
  assert.throws(() => wrongTarget.replay(), /mutation arguments/);
  const unknownEdit = fixture();
  unknownEdit.edit.call.arguments.replaceAll = true;
  assert.throws(() => unknownEdit.replay(), /mutation arguments/);
  const repeated = fixture();
  repeated.write.call.arguments.content = "Original Original";
  assert.throws(() => repeated.replay(), /exactly once/);
});

function incompleteReviewFixture() {
  const header = { type: "session", id: "synthetic-review" };
  const user = { role: "user", content: "Use the fixture." };
  const stop = { role: "assistant", content: [], stopReason: "stop" };
  const report = "# Report\n\nExact fixture bytes.\n";
  const guide = "Read the whole draft and recheck it.";
  const manifest = "{}";
  const reportSha256 = sha256(report);
  const manifestSha256 = sha256(manifest);
  const promptSha256 = sha256(guide);
  const marker = { type: "custom_message", id: "review", customType: "pi-writer-draft-review",
    content: guide, display: false, details: { checkCallId: "check", reportSha256, promptSha256, manifestSha256 } };
  const request = { type: "custom", id: "request", customType: "pi-writer-request", data: { matches: true } };
  const session = [header, { type: "message", message: user }];
  const events = [{ ...header }, { type: "message_end", message: user }];
  const tool = (id, name, args, text) => {
    const assistant = { role: "assistant", stopReason: "toolUse",
      content: [{ type: "toolCall", id, name, arguments: args }] };
    const content = [{ type: "text", text }];
    session.push({ type: "message", message: assistant },
      { type: "message", message: { role: "toolResult", toolCallId: id, toolName: name, isError: false, content } });
    events.push({ type: "message_end", message: assistant },
      { type: "tool_execution_start", toolCallId: id, toolName: name, args },
      { type: "tool_execution_end", toolCallId: id, toolName: name, isError: false, result: { content } });
  };
  tool("write", "job_write", { path: "report.md", content: report }, "OK");
  tool("check", "verify_report", { action: "check" }, JSON.stringify({ ok: true, exitCode: 0,
    output: JSON.stringify({ status: "pass", report_sha256: reportSha256, job_manifest_sha256: manifestSha256 }) }));
  session.push({ type: "message", message: stop }, marker, request, { type: "message", message: stop });
  events.push({ type: "message_end", message: stop }, { type: "entry_appended", entry: marker },
    { type: "entry_appended", entry: request }, { type: "message_start", message: stop },
    { type: "message_end", message: stop }, { type: "agent_settled", aborted: false });
  const draftReview = { path: "references/draft-review.md", sha256: promptSha256 };
  const spec = JSON.stringify({ draftReview, inputs: [draftReview, { path: "job-manifest.json", sha256: manifestSha256 }] });
  return { session, events, report, spec };
}

test("CLI names incomplete review while masking unknown parser and filesystem errors", (t) => {
  const root = mkdtempSync(join(tmpdir(), "pi-replay-cli-"));
  const written = [];
  t.after(() => {
    for (const path of written) unlinkSync(path);
    rmdirSync(root);
  });
  const write = (name, bytes) => {
    const path = join(root, name);
    writeFileSync(path, bytes, { flag: "wx" });
    written.push(path);
    return path;
  };
  const fixture = incompleteReviewFixture();
  const session = write("session.jsonl", jsonl(fixture.session));
  const events = write("events.jsonl", jsonl(fixture.events));
  const report = write("report.md", fixture.report);
  const spec = write("reviewed-spec.json", fixture.spec);
  const invalid = write("invalid-spec.json", '{"DO_NOT_ECHO_PARSE_CONTENT":}');
  const cli = fileURLToPath(new URL("./verify-report-replay.mjs", import.meta.url));
  const check = (specPath, expected) => {
    const result = spawnSync(process.execPath, [cli, "--session", session, "--events", events,
      "--report", report, "--reviewed-spec", specPath], { encoding: "utf8", windowsHide: true, timeout: 15_000 });
    assert.ifError(result.error);
    assert.equal(result.status, 1);
    assert.equal(result.stdout, "");
    assert.equal(result.stderr.trim(), expected);
  };
  const privateError = "Could not read or parse the Pi replay inputs";
  check(invalid, privateError);
  check(join(root, "DO_NOT_ECHO_MISSING_PATH.json"), privateError);
  check(spec, "Draft review did not complete required reads and recheck the final report");
});
