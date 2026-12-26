// The HTTP side. It accepts one thing: a short text. Prompts, model, tools and
// articles are fixed here, so this cannot be used as an open proxy to the model.

import { AIUnavailable, moderator, openAI, triageMessage } from "./triage.js";

export const MAX_MESSAGE = 300; // characters, same as the page
const MAX_BODY = 4096; // bytes

export async function handle(request, env, fetcher = fetch) {
  const origin = request.headers.get("origin") ?? "";
  const allowed = env.ALLOWED_ORIGINS.split(",").includes(origin);
  const headers = { "cache-control": "no-store", vary: "Origin" };
  if (allowed) headers["access-control-allow-origin"] = origin;
  const reply = (status, body) => Response.json(body, { status, headers });

  if (new URL(request.url).pathname !== "/triage") return reply(404, { error: "not_found" });
  // Keeps other sites' pages out. It is not protection against scripts; the limits are.
  if (!allowed) return reply(403, { error: "origin_not_allowed" });
  if (request.method === "OPTIONS") {
    return new Response(null, {
      status: 204,
      headers: {
        ...headers,
        "access-control-allow-methods": "POST",
        "access-control-allow-headers": "content-type",
        "access-control-max-age": "86400",
      },
    });
  }
  if (request.method !== "POST") return reply(405, { error: "method_not_allowed" });

  const size = Number(request.headers.get("content-length") ?? NaN);
  if (!(size <= MAX_BODY)) return reply(413, { error: "too_long" });
  let message;
  try {
    ({ message } = await request.json());
  } catch {
    return reply(400, { error: "invalid_request" });
  }
  if (typeof message !== "string" || !message.trim()) return reply(400, { error: "invalid_request" });
  if (message.length > MAX_MESSAGE) return reply(413, { error: "too_long" });

  // Removing the secret is the off switch.
  if (!env.OPENAI_API_KEY) return reply(503, { error: "ai_unavailable" });

  try {
    // Counted before the model is called, so failed attempts count too.
    const quota = env.QUOTA.get(env.QUOTA.idFromName("daily"));
    const ip = request.headers.get("cf-connecting-ip") ?? "unknown";
    const ticket = await quota.take(ip);
    if (!ticket.allowed) return reply(429, { error: `limit_${ticket.limit}` });

    const usage = { model: "", calls: 0, input_tokens: 0, output_tokens: 0 };
    const service = { apiKey: env.OPENAI_API_KEY, base: env.OPENAI_BASE, fetcher };
    const create = openAI({ ...service, safetyIdentifier: ticket.visitor, usage });
    // The steps may repeat text written by the model, so they stay here.
    const { steps, ...outcome } = await triageMessage(message, create, moderator(service));
    return reply(200, { ...outcome, usage });
  } catch (error) {
    // Also reached when the counter fails: no counter, no paid call.
    return reply(503, { error: error instanceof AIUnavailable ? "ai_unavailable" : "server_error" });
  }
}
