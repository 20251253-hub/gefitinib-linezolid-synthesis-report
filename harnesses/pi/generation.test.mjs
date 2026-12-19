import assert from "node:assert/strict";
import { test } from "node:test";
import { sha256 } from "./files.mjs";
import { piGeneration } from "./generation.mjs";

function fixture() {
  const reportSha256 = sha256("synthetic Markdown");
  const jobHash = sha256("synthetic job manifest");
  const imageHash = sha256("synthetic PNG");
  return {
    proof: { success: true, provider: "upstage-direct", api: "openai-completions", requestedModel: "solar-pro4",
      thinking: "high", sessionId: "synthetic" },
    replay: { byteExact: true, reportSha256, sessionSha256: sha256("synthetic transcript"), eventsSha256: sha256("synthetic events") },
    checked: { status: "pass", report_sha256: reportSha256, job_manifest_sha256: jobHash,
      image_count: 1, image_sha256: { "figures/route.png": imageHash } },
    inputs: [{ path: "job-manifest.json", sha256: jobHash }, { path: "figures/route.png", sha256: imageHash }],
    sessionFile: "test-session.jsonl",
  };
}

test("Pi generation uses native identity and hashes with relative artifact paths", () => {
  const options = fixture();
  const generation = piGeneration(options);
  assert.deepEqual(generation, {
    schema: "pi-writer-generation-v1", harness: "pi", model: "solar-pro4", provider: "upstage-direct",
    api: "openai-completions", thinking: "high", session: "synthetic",
    markdown_sha256: options.replay.reportSha256, transcript_path: "sessions/test-session.jsonl",
    transcript_sha256: options.replay.sessionSha256, events_sha256: options.replay.eventsSha256,
    job_manifest_sha256: options.checked.job_manifest_sha256, image_sha256: options.checked.image_sha256,
    scientific_review: "pending",
  });
  options.checked.image_count = 0;
  options.checked.image_sha256 = {};
  assert.deepEqual(piGeneration(options).image_sha256, {});
});

test("Pi generation refuses unchecked proof, changed hashes and unverified image maps", () => {
  for (const mutate of [
    ({ proof }) => { proof.success = false; },
    ({ replay }) => { replay.byteExact = false; },
    ({ checked }) => { checked.report_sha256 = sha256("different Markdown"); },
    ({ checked }) => { checked.job_manifest_sha256 = sha256("different manifest"); },
    ({ checked }) => { checked.image_sha256["figures/route.png"] = sha256("different PNG"); },
    ({ checked }) => { checked.image_sha256 = {}; },
  ]) {
    const options = fixture();
    mutate(options);
    assert.throws(() => piGeneration(options), /do not match|does not match/u);
  }
});
