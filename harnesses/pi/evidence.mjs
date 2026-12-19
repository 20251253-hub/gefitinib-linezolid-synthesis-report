import { identity } from "./prepare.mjs";
import { requestMatches, solarRequestProfile } from "./request.mjs";
import { correctionEvidence } from "./correction.mjs";
import { writerSystemEvidence } from "./writer-system.mjs";

// Concrete Solar Pro 4 identifier documented in Upstage's Chat API example.
const documentedSnapshots = new Set(["solar-pro-4-260806"]);

export const jsonLines = (text) => text.split("\n").filter((line) => line.trim()).map((line) => JSON.parse(line));

function userText(message) {
  if (typeof message?.content === "string") return message.content;
  if (!Array.isArray(message?.content) || message.content.some((block) => block.type !== "text")) return undefined;
  return message.content.map((block) => block.text).join("");
}

function completedAssistant(message) {
  return message?.role === "assistant" && ["stop", "toolUse"].includes(message.stopReason);
}

function matched(message) {
  return message.provider === identity.provider && message.model === identity.model && message.api === identity.api;
}

export function collectEvidence({ transcript, events, expectedExpandedPrompt, thinking, request, exitCode, checked, correction,
  writerSystem, draftReview, draftReviewReplay, inputs }) {
  const sessionHeader = transcript[0];
  const streamHeader = events.find((entry) => entry.type === "session");
  const sessionCorrelated = sessionHeader?.type === "session" && typeof sessionHeader.id === "string"
    && sessionHeader.id === streamHeader?.id;
  const selected = transcript.find((entry) => entry.type === "model_change");
  const selectedModel = selected?.provider === identity.provider && selected?.modelId === identity.model;
  const user = transcript.find((entry) => entry.type === "message" && entry.message?.role === "user");
  const userEvent = events.find((entry) => entry.type === "message_end" && entry.message?.role === "user");
  const expandedSkillAndPrompt = userText(user?.message) === expectedExpandedPrompt
    && userText(userEvent?.message) === expectedExpandedPrompt;
  const settled = events.findLast((entry) => entry.type === "agent_settled");
  const hasSettled = settled?.aborted === false;
  const successful = (entries, type) => entries.filter((entry) => entry.type === type
    && completedAssistant(entry.message)).map((entry) => entry.message);
  const inSession = successful(transcript, "message");
  const inEvents = successful(events, "message_end");
  const allAssistantEntries = transcript.filter((entry) => entry.type === "message" && entry.message?.role === "assistant");
  const finalAssistantStopped = allAssistantEntries.length === inSession.length && inSession.at(-1)?.stopReason === "stop";
  const messageKey = (message) => JSON.stringify([message.provider, message.api, message.model,
    message.responseId ?? null, message.responseModel ?? null,
    message.thinkingLevel ?? null, message.providerThinkingLevel ?? null]);
  const assistantTurnsMatched = inSession.length > 0 && inEvents.length === inSession.length
    && inSession.every((message, index) => matched(message) && matched(inEvents[index])
      && messageKey(message) === messageKey(inEvents[index]));
  const custom = (name) => transcript.filter((entry) => entry.type === "custom" && entry.customType === name)
    .map((entry) => entry.data);
  const policy = custom("pi-writer-policy")[0];
  const prompt = custom("pi-writer-prompt")[0];
  const policyVerified = policy?.startup === true && policy.exactTools === true && policy.correctCwd === true
    && policy.intendedModel === true && policy.thinking === thinking && prompt?.approved === true && prompt.expanded === true;
  const observations = custom("pi-writer-provider");
  const requests = custom("pi-writer-request");
  const requestMatched = requests.length === inSession.length && requests.every((item) =>
    item.matches === true && item.profile === solarRequestProfile && requestMatches(item.projection, request));
  const turns = inSession.map((message) => {
    const reportedModels = [...new Set([message.responseModel,
      ...observations.filter((item) => item.responseId && item.responseId === message.responseId)
        .map((item) => item.responseModel)].filter(Boolean))];
    const snapshots = reportedModels.filter((model) => documentedSnapshots.has(model));
    return { thinkingLevel: message.thinkingLevel ?? null, providerThinkingLevel: message.providerThinkingLevel ?? null,
      reportedModels, snapshot: snapshots.length === 1 && reportedModels.every((id) =>
        documentedSnapshots.has(id) || ["solar-pro4", "solar-pro-4"].includes(id)) ? snapshots[0] : null };
  });
  const thinkingMatched = turns.length > 0 && turns.every((turn) => turn.thinkingLevel === thinking
    && (turn.providerThinkingLevel === null || turn.providerThinkingLevel === request.reasoningEffort));
  const reportedModels = [...new Set(turns.flatMap((turn) => turn.reportedModels))];
  const snapshotModels = [...new Set(turns.map((turn) => turn.snapshot).filter(Boolean))];
  const snapshotTurns = turns.filter((turn) => turn.snapshot).length;
  const reminderProved = draftReview?.reminder === true && draftReviewReplay?.verified === true
    && draftReviewReplay.reminderCount === 1;
  const corrective = correctionEvidence(transcript, events, correction, draftReview !== undefined, reminderProved, inputs);
  const reviewed = draftReview === undefined ? undefined : draftReviewReplay?.verified === true
    && draftReviewReplay.count === 1 && draftReviewReplay.promptSha256 === draftReview.sha256
    && (draftReview.reminder !== true || [0, 1].includes(draftReviewReplay.reminderCount));
  const authorPrompt = writerSystem === undefined ? undefined : writerSystemEvidence(transcript, events, writerSystem);
  return { success: exitCode === 0 && checked && sessionCorrelated && selectedModel && expandedSkillAndPrompt
      && hasSettled && assistantTurnsMatched && policyVerified && requestMatched && thinkingMatched && finalAssistantStopped
      && corrective.verified && (authorPrompt === undefined || authorPrompt.verified) && reviewed !== false,
    ...(correction === undefined ? {} : { correction: corrective }),
    ...(authorPrompt === undefined ? {} : { writerSystem: authorPrompt }),
    ...(reviewed === undefined ? {} : { draftReview: reviewed ? draftReviewReplay : { verified: false, count: 0 } }),
    exitCode, checked, sessionCorrelated, sessionId: sessionCorrelated ? sessionHeader.id : null, selectedModel, finalAssistantStopped,
    expandedSkillAndPrompt, hasSettled, assistantTurnsMatched, successfulTurns: inSession.length,
    provider: identity.provider, api: identity.api, requestedModel: identity.model, thinking,
    policyVerified, request, requestProfile: solarRequestProfile, requestMatched, requestProjections: requests.map((item) => item.projection),
    thinkingMatched, turns, reportedModels, snapshotTurns,
    snapshotIdentityVerified: turns.length > 0 && snapshotTurns === turns.length && snapshotModels.length === 1, snapshotModels };
}
