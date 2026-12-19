export const solarBaseUrl = "https://api.upstage.ai/v1";
export const solarContextWindow = 524_288;
export const solarOutputLimit = 131_072;
export const solarRequestProfile = "upstage-chat-completions-no-store-v1";

const efforts = ["none", "minimal", "low", "medium", "high", "xhigh", "max"];

export function validTemperature(value) {
  return Number.isFinite(value) && value >= 0 && value <= 2;
}

export function requestProjection(payload) {
  const temperaturePresent = payload != null && Object.hasOwn(payload, "temperature");
  return {
    model: payload?.model === "solar-pro4" ? "solar-pro4" : null,
    stream: payload?.stream === true,
    includeUsage: payload?.stream_options?.include_usage === true,
    storePresent: payload !== null && typeof payload === "object" && Object.hasOwn(payload, "store"),
    promptCacheKeyPresent: typeof payload?.prompt_cache_key === "string" && payload.prompt_cache_key.length > 0,
    maxTokensPresent: payload?.max_tokens !== undefined,
    maxCompletionTokensPresent: payload?.max_completion_tokens !== undefined,
    reasoningEffort: efforts.includes(payload?.reasoning_effort) ? payload.reasoning_effort : null,
    reasoningEffortPresent: payload?.reasoning_effort !== undefined,
    // Omitted temperature retains the legacy projection shape.
    ...(temperaturePresent ? {
      temperaturePresent, temperature: validTemperature(payload.temperature) ? payload.temperature : null,
    } : {}),
  };
}

export function requestMatches(projection, request) {
  return projection?.model === "solar-pro4" && projection.stream === true && projection.includeUsage === true
    && projection.storePresent === false && projection.promptCacheKeyPresent === true
    && projection.maxTokensPresent === false && projection.maxCompletionTokensPresent === false
    && projection.reasoningEffort === request.reasoningEffort
    && projection.reasoningEffortPresent === (request.reasoningEffort !== null)
    && (request.temperature === undefined
      ? !Object.hasOwn(projection, "temperaturePresent") && !Object.hasOwn(projection, "temperature")
      : validTemperature(request.temperature) && projection.temperaturePresent === true
        && projection.temperature === request.temperature);
}
