import { readChecked, scopedFile } from "./files.mjs";
import { wholeReportLinePaging } from "./pagination.mjs";

export const draftReviewType = "pi-writer-draft-review";
export const draftReviewReminderType = "pi-writer-draft-review-reminder";
export const draftReviewReadBatchError = "Wait for the required review reads to finish before editing or checking. Retry on the next turn.";
export const draftReviewEditBatchError = "Run the review edit and final check in separate turns. Retry the check after the edit result.";
export const draftReviewReminderText = "If the report.md read is incomplete, continue from the next cursor returned by job_read on report.md until its next is null. "
  + "If no report page has been read, start at the first page. If the report read is complete, skip rereading it. "
  + "Finish the remaining original review instructions, then run verify_report with action check, even if you made no edits. "
  + "Finish after that fresh check passes.";
export const draftReviewEvidenceReminderText = draftReviewReminderText
  + " After reading the entire starting draft and before any edit or check, finish all pending pinned evidence rereads with job_read. "
  + "Follow the pending paths and next cursors until each returns next null. Earlier evidence reads do not count.";
export const draftReviewLimit = 8 * 1024;
export const reviewEvidenceVersion = "enriched-review-evidence-v1";
export function validDraftReviewPaging(review) {
  return review?.paging === undefined
    || (review.paging === wholeReportLinePaging && review.evidence === reviewEvidenceVersion);
}
const sectionPath = (name) => `report-facts/research-sections/${name}.json`;
const requiredReviewSections = ["chemical_interpretation", "structure_class_facts", "required_model_results",
  "yield_input_distinction", "target_physical_properties", "physical_control", "required_method_sources",
  "harness_comparison", "approach_geometry", "supplementary_assessment"].map(sectionPath);
const optionalReviewSection = sectionPath("interpretation_scope");
export class ReviewEvidencePinError extends Error {}

export function reviewEvidencePins(version, manifest, inputs) {
  if (version === undefined) return;
  if (version !== reviewEvidenceVersion || manifest?.reading_contract !== "research-sections-v2"
      || !Array.isArray(manifest.research_sections)) throw new ReviewEvidencePinError("Expected the enriched review evidence contract");
  const count = (path) => manifest.research_sections.filter((section) => section === path).length;
  const paths = [...requiredReviewSections];
  if (count(optionalReviewSection) || Object.hasOwn(manifest.files ?? {}, optionalReviewSection)) {
    paths.push(optionalReviewSection);
  }
  return paths.map((path) => {
    const declared = manifest.files?.[path];
    const pins = inputs.filter((item) => item.path === path);
    if (count(path) !== 1 || !declared || !Number.isSafeInteger(declared.bytes) || declared.bytes < 1
        || !/^[a-f0-9]{64}$/u.test(declared.sha256 ?? "") || pins.length !== 1 || pins[0].sha256 !== declared.sha256
        || (Buffer.isBuffer(pins[0].bytes) && pins[0].bytes.length !== declared.bytes)) {
      throw new ReviewEvidencePinError(`Missing, ambiguous or mismatched review evidence pin: ${path}`);
    }
    return { path, sha256: declared.sha256, bytes: declared.bytes };
  });
}

export function pendingReviewEvidence(cursors) {
  return [...cursors].filter(([, next]) => next !== null).map(([path, next]) => ({ path, ...next }));
}
export const draftReviewPath = (path) => typeof path === "string"
  && /^(?:targets\/[a-z0-9][a-z0-9_-]*\/)?references\/draft-review\.md$/u.test(path);

export function draftReviewText(bytes) {
  const text = new TextDecoder("utf-8", { fatal: true, ignoreBOM: true }).decode(bytes);
  if (bytes.length > draftReviewLimit || !text.trim() || /[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]/u.test(text)) {
    throw new Error("Expected a small plain UTF-8 draft review reference");
  }
  return text;
}

export function readDraftReview(root, pin) {
  if (!draftReviewPath(pin?.path) || !/^[a-f0-9]{64}$/u.test(pin?.sha256 ?? "")) {
    throw new Error("Expected a pinned draft review reference");
  }
  return draftReviewText(readChecked(scopedFile(root, pin.path), draftReviewLimit, pin.sha256));
}

export function passedDraftCheck(summary, reportSha256, manifestSha256) {
  if (summary?.ok !== true || summary.exitCode !== 0 || typeof summary.output !== "string") return false;
  try {
    const record = JSON.parse(summary.output);
    return record?.status === "pass" && record.report_sha256 === reportSha256
      && record.job_manifest_sha256 === manifestSha256;
  } catch {
    return false;
  }
}
