import { dirname } from "node:path";
import { inside, plainDirectory, readChecked } from "./files.mjs";
import { preparePrivateHost, runPrivateHost } from "./private-host.mjs";
import { checkReviewedSpec } from "./reviewed-spec.mjs";

export async function launchReviewedPrivate(specPath, reviewedSha256, database, executable) {
  const spec = checkReviewedSpec(specPath, reviewedSha256);
  const host = preparePrivateHost(executable, { database, runRoot: spec.runRoot, reviewed: { spec, digest: reviewedSha256 } });
  await runPrivateHost(host);
  const result = JSON.parse(readChecked(host.status, 16 * 1024).toString("utf8"));
  const writerRuns = plainDirectory(dirname(host.root));
  const run = typeof result.run === "string" ? plainDirectory(result.run) : null;
  if (run && !inside(writerRuns, run)) throw new Error("Private bridge returned an unexpected run path");
  return { success: result.success === true && Boolean(run), run, host: host.root,
    phase: result.phase, ...(result.errorCode ? { errorCode: result.errorCode } : {}) };
}
