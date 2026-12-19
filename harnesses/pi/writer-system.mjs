import { TextDecoder } from "node:util";
import { sha256 } from "./files.mjs";

export const writerSystemFlag = "--system-prompt";
export const writerSystemLimit = 8 * 1024;

export function writerSystemPin(bytes) {
  const text = new TextDecoder("utf-8", { fatal: true, ignoreBOM: true }).decode(bytes);
  if (!text.trim() || text.includes("\0") || bytes.length > writerSystemLimit) {
    throw new Error("Writer system prompt is empty or invalid");
  }
  return { text, sha256: sha256(bytes) };
}

export function reviewedWriterSystem(pin) {
  if (typeof pin?.text !== "string") throw new Error("Writer system prompt text required");
  const bytes = Buffer.from(pin.text, "utf8");
  const verified = writerSystemPin(bytes);
  if (verified.sha256 !== pin.sha256 || verified.text !== pin.text) throw new Error("Writer system prompt pin mismatch");
  return { bytes, customPromptSha256: sha256(pin.text.replace(/^\uFEFF/u, "")) };
}

// Pi 1.7.0 adds cwd after a custom preamble. This tool set has no native
// read or bash tool, so Pi omits its skill catalogue from the system message.
export function writerSystemDigest(preamble, cwd) {
  return sha256(preamble + "\n\n<cwd>\n" + cwd.replaceAll("\\", "/") + "\n</cwd>");
}

export function systemMessageDigest(payload) {
  const messages = payload?.messages;
  if (!Array.isArray(messages)) return null;
  const [system, ...rest] = messages;
  return system?.role === "system" && typeof system.content === "string"
    && !rest.some((message) => ["system", "developer"].includes(message?.role))
    ? sha256(system.content) : null;
}

export function writerSystemEvidence(transcript, events, expected) {
  if (![expected.sha256, expected.customPromptSha256, expected.effectivePromptSha256]
      .every((value) => typeof value === "string" && /^[a-f0-9]{64}$/u.test(value))) return { verified: false };
  const inSession = (row) => row?.type === "custom" ? row : undefined;
  const inEvents = (row) => row?.type === "entry_appended" ? inSession(row.entry) : undefined;
  const audit = (rows, entryFor, messageType) => {
    const prompts = [];
    const requests = [];
    for (const [index, row] of rows.entries()) {
      const entry = entryFor(row);
      if (entry?.customType === "pi-writer-prompt") prompts.push({ index, entry });
      if (entry?.customType === "pi-writer-request") requests.push({ index, entry });
    }
    const prompt = prompts[0];
    const metadata = prompt?.entry.data?.writerSystem;
    if (prompts.length !== 1 || !requests.length || prompt.entry.data?.approved !== true
        || metadata?.option !== writerSystemFlag || metadata?.sha256 !== expected.sha256
        || metadata?.customPromptSha256 !== expected.customPromptSha256
        || metadata?.effectivePromptSha256 !== expected.effectivePromptSha256) return;
    const system = rows.flatMap((row, index) =>
      row.type === messageType && row.message?.role === "system" ? [{ index, message: row.message }] : []);
    const initial = system[0];
    const sections = initial?.message.sections;
    if (system.length !== 1 || initial.index <= prompt.index || initial.index >= requests[0].index
        || initial.message.content !== "" || !sections || Object.keys(sections).join(",") !== "preamble,cwd"
        || typeof sections.preamble !== "string" || typeof sections.cwd !== "string"
        || sha256(sections.preamble) !== expected.customPromptSha256
        || sha256(sections.preamble + "\n\n" + sections.cwd) !== expected.effectivePromptSha256) return;
    const assistants = rows.flatMap((row, index) =>
      row.type === messageType && row.message?.role === "assistant" ? [index] : []);
    if (assistants.length !== requests.length || requests.some(({ index, entry }, ordinal) =>
      index <= (assistants[ordinal - 1] ?? prompt.index) || index >= assistants[ordinal]
      || entry.data?.matches !== true || entry.data?.systemPromptSha256 !== metadata.effectivePromptSha256)) return;
    return { metadata, entries: [prompt, ...requests].map(({ entry }) => entry) };
  };
  const saved = audit(transcript, inSession, "message");
  const emitted = audit(events, inEvents, "message_end");
  const verified = Boolean(saved && emitted && saved.entries.every((entry, index) => {
    const other = emitted.entries[index];
    return typeof entry.id === "string" && entry.id.length > 0 && entry.id === other?.id
      && JSON.stringify(entry.data) === JSON.stringify(other.data);
  }) && saved.entries.length === emitted.entries.length
    && new Set(saved.entries.map((entry) => entry.id)).size === saved.entries.length);
  return { verified, ...(verified ? saved.metadata : {}) };
}
