const digest = (value) => typeof value === "string" && /^[a-f0-9]{64}$/u.test(value);

export function piGeneration({ proof, replay, checked, inputs, sessionFile }) {
  const inventory = new Map(inputs.map(({ path, sha256 }) => [path, sha256]));
  const jobHash = inventory.get("job-manifest.json");
  if (proof.success !== true || proof.requestedModel !== "solar-pro4" || proof.provider !== "upstage-direct"
      || proof.api !== "openai-completions" || !["off", "high"].includes(proof.thinking)
      || !/^[A-Za-z0-9_.-]+\.jsonl$/u.test(sessionFile)
      || replay.byteExact !== true || !digest(replay.reportSha256) || !digest(replay.sessionSha256)
      || !digest(replay.eventsSha256) || !digest(jobHash) || checked?.status !== "pass"
      || checked.report_sha256 !== replay.reportSha256 || checked.job_manifest_sha256 !== jobHash) {
    throw new Error("Pi generation evidence does not match the run");
  }
  const images = checked.image_sha256;
  if (!images || typeof images !== "object" || Array.isArray(images)
      || !Number.isSafeInteger(checked.image_count) || checked.image_count < 0
      || Object.keys(images).length > checked.image_count
      || Boolean(Object.keys(images).length) !== Boolean(checked.image_count)
      || Object.entries(images).some(([path, hash]) => !digest(hash) || inventory.get(path) !== hash)) {
    throw new Error("Pi generation image hashes do not match the verified inventory");
  }
  return {
    schema: "pi-writer-generation-v1", harness: "pi", model: proof.requestedModel,
    provider: proof.provider, api: proof.api, thinking: proof.thinking, session: proof.sessionId,
    markdown_sha256: replay.reportSha256, transcript_path: "sessions/" + sessionFile,
    transcript_sha256: replay.sessionSha256, events_sha256: replay.eventsSha256, job_manifest_sha256: jobHash,
    image_sha256: images, scientific_review: "pending",
  };
}
