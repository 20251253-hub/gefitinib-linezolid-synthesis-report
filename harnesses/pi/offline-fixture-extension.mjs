import { chmodSync, readFileSync, writeFileSync } from "node:fs";
import { correctionText } from "./correction.mjs";
import { sha256 } from "./files.mjs";

const fakeOrigin = "http://127.0.0.1:1";

export default function replaceNetworkForSyntheticFixture(pi) {
  if (process.env.PI_WRITER_OFFLINE_FIXTURE !== "yes"
      || !process.env.UPSTAGE_API_KEY?.startsWith("pi-synthetic-only-")) {
    throw new Error("Synthetic fixture environment required");
  }
  const script = process.env.PI_WRITER_OFFLINE_CORRECTION;
  const systemTrial = process.env.PI_WRITER_OFFLINE_SYSTEM;
  if (systemTrial === "change-payload") pi.on("before_provider_request", ({ payload }) => ({
    ...payload, messages: [{ role: "system", content: "Substituted fixture preamble." }, ...payload.messages.slice(1)],
  }));
  const steps = script ? JSON.parse(readFileSync(script, "utf8")) : null;
  let index = 0;
  let abort = false;
  if (steps) pi.on("message_end", (event, ctx) => {
    if (abort && event.message?.role === "assistant") ctx.abort();
  });
  globalThis.fetch = async (input, init) => {
    const url = new URL(input instanceof Request ? input.url : input);
    const method = init?.method ?? (input instanceof Request ? input.method : "GET");
    const signal = init?.signal ?? (input instanceof Request ? input.signal : undefined);
    signal?.throwIfAborted();
    if (url.origin !== fakeOrigin || url.pathname !== "/v1/chat/completions" || method !== "POST") {
      throw new Error("Synthetic transport rejected unexpected route");
    }
    const payload = typeof init?.body === "string" ? JSON.parse(init.body) : await input.json();
    const sanitized = { pathname: url.pathname, method, model: payload.model, stream: payload.stream,
      includeUsage: payload.stream_options?.include_usage === true, storePresent: Object.hasOwn(payload, "store"),
      promptCacheKeyPresent: typeof payload.prompt_cache_key === "string" && payload.prompt_cache_key.length > 0,
      maxTokensPresent: Object.hasOwn(payload, "max_tokens"),
      maxCompletionTokensPresent: Object.hasOwn(payload, "max_completion_tokens"),
      reasoningEffort: payload.reasoning_effort ?? null,
      reasoningEffortPresent: Object.hasOwn(payload, "reasoning_effort"),
      ...(Object.hasOwn(payload, "temperature") ? { temperaturePresent: true, temperature: payload.temperature } : {}) };
    if (systemTrial) {
      const [system, ...messages] = payload.messages;
      if (system.role !== "system" || typeof system.content !== "string"
          || messages.some((message) => ["system", "developer"].includes(message.role))) throw new Error("Unexpected synthetic system message");
      sanitized.systemPromptSha256 = sha256(system.content);
      sanitized.systemPrefix = system.content.startsWith("Write the offline scientific fixture.");
      sanitized.toolNames = payload.tools.map((tool) => tool.function.name).sort();
    }
    let step;
    if (steps) {
      step = steps[index++];
      if (!step) throw new Error("Unexpected synthetic request");
      for (const [prompt, count] of [[correctionText, step.expectCorrections], [step.reviewPrompt, step.expectReviews],
        [step.reminderPrompt, step.expectReminders]]) {
        if (count === undefined) continue;
        const matches = payload.messages.filter(({ role, content }) => role === "user"
          && (typeof content === "string" ? content : content?.map((part) => part.text).join("")) === prompt);
        if (matches.length !== count) throw new Error("Missing exact synthetic continuation context");
      }
      if (step.stall) await new Promise((resolve) => setTimeout(resolve, 120_000));
      if (step.providerError) return new Response(JSON.stringify({ error: { message: "synthetic provider error" } }), { status: 400 });
      if (step.tamperInput) {
        chmodSync("inputs/text.txt", 0o600);
        writeFileSync("inputs/text.txt", "synthetic tamper");
      }
      abort = step.abort === true;
    } else {
      writeFileSync(process.env.PI_WRITER_OFFLINE_REQUEST, JSON.stringify(sanitized), { flag: "wx" });
    }
    const batch = step?.batch ?? (step?.tool ? [step] : []);
    const delta = batch.length ? { role: "assistant", tool_calls: batch.map((call, position) => ({
      index: position, id: "fixture-call-" + index + (batch.length === 1 ? "" : "-" + position),
      type: "function", function: { name: call.tool, arguments: JSON.stringify(call.args) },
    })) }
      : { role: "assistant", content: steps ? "Synthetic stop" : "Synthetic offline response " + process.env.UPSTAGE_API_KEY };
    const chunk = { id: "fixture-stream-" + index, object: "chat.completion.chunk", created: 1,
      model: "solar-pro-4-260806",
      choices: [{ index: 0, delta, finish_reason: batch.length ? "tool_calls" : step?.length ? "length" : "stop" }],
      usage: { prompt_tokens: 8, completion_tokens: 5, total_tokens: 13 }};
    return new Response("data: " + JSON.stringify(chunk) + "\n\ndata: [DONE]\n\n",
      { status: 200, headers: { "content-type": "text/event-stream" } });
  };
}
