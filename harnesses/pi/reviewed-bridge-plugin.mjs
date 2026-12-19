import { join } from "node:path";
import { privateLocation, runOnceArmed } from "./private-bridge-plugin.mjs";
import { checkReviewedSpec } from "./reviewed-spec.mjs";
import { runReviewedBridge } from "./native.mjs";

export default {
  id: "pi.writer-reviewed-readonly",
  setup(ctx) {
    const root = privateLocation(ctx);
    const digest = process.env.PI_WRITER_REVIEWED_SPEC_SHA256;
    const spec = checkReviewedSpec(join(root, "reviewed-spec.json"), digest);
    return runOnceArmed(root, () => runReviewedBridge(ctx, spec, {
      mode: "approved-real-readonly", reviewedSpecSha256: digest,
    }));
  },
};
