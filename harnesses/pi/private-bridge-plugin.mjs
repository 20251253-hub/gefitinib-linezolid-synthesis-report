import { existsSync, renameSync, writeFileSync } from "node:fs";
import { join } from "node:path";
import { plainDirectory, samePath } from "./files.mjs";

export function privateLocation(ctx) {
  const configuredRoot = process.env.PI_WRITER_BRIDGE_ROOT;
  if (!configuredRoot) throw new Error("Private bridge activation rejected");
  const root = plainDirectory(configuredRoot);
  const expectedDb = process.env.PI_WRITER_BRIDGE_DB;
  if (!expectedDb || !samePath(process.env.OPENCODE_DB, expectedDb)
      || !samePath(ctx.location.directory, join(root, "project"))
      || ctx.app.version !== "2.0.18") throw new Error("Private bridge activation rejected");
  return root;
}

export function runOnceArmed(root, action) {
  const trigger = join(root, "bridge-start");
  const claim = join(root, "bridge-claim");
  const pending = join(root, "bridge-result.pending");
  const result = join(root, "bridge-result.json");
  const timer = setInterval(async () => {
    if (!existsSync(trigger)) return;
    clearInterval(timer);
    try { writeFileSync(claim, "claimed\n", { flag: "wx", mode: 0o600 }); }
    catch { return; }
    let proof;
    try { proof = await action(); }
    catch { proof = { success: false, phase: "dispatch", errorCode: "BRIDGE_DISPATCH_FAILED" }; }
    try {
      writeFileSync(pending, JSON.stringify(proof), { flag: "wx", mode: 0o600 });
      renameSync(pending, result);
    } catch { /* Host lease handles missing completion. */ }
  }, 250);
  return () => clearInterval(timer);
}

export default {
  id: "pi.writer-private-launch-fixture",
  setup(ctx) {
    // This fixture exposes no resolver, login, model or generic HTTP route.
    return runOnceArmed(privateLocation(ctx), () => ({ isolatedHost: true, setup: true }));
  },
};
