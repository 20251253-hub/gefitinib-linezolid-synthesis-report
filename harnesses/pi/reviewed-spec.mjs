import { resolve } from "node:path";
import { readChecked, sha256 } from "./files.mjs";

export function checkReviewedSpec(specPath, reviewedSha256) {
  if (!/^[a-f0-9]{64}$/u.test(reviewedSha256 ?? "")) throw new Error("Reviewed spec SHA-256 required");
  const bytes = readChecked(resolve(specPath), 2 * 1024 * 1024);
  const spec = JSON.parse(new TextDecoder("utf-8", { fatal: true }).decode(bytes));
  if (!spec || typeof spec !== "object" || Array.isArray(spec) || sha256(JSON.stringify(spec)) !== reviewedSha256) {
    throw new Error("Reviewed spec SHA-256 mismatch");
  }
  return spec;
}
