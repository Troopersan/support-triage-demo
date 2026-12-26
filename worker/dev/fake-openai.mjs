// A pretend OpenAI for local use: free, offline and NOT AI. It answers from a few
// keywords, only to exercise the server and the page. The page shows its model name,
// so a local run is never mistaken for a real one.
//   node dev/fake-openai.mjs          answers normally on port 8788
//   node dev/fake-openai.mjs --down   fails every call

import { createServer } from "node:http";
import { pathToFileURL } from "node:url";

export const FAKE_MODEL = "local-test-model (not AI)";

export const message = (text) => ({
  type: "message", role: "assistant", content: [{ type: "output_text", text }],
});
export const call = (name, data) => ({
  type: "function_call", name, call_id: `call_${name}`, arguments: JSON.stringify(data),
});
export const BROKEN = { type: "error", code: "500", message: "The moderation request failed." };
export const moderated = (...names) => ({ categories: Object.fromEntries(names.map((name) => [name, true])) });
export const completed = (...output) => ({
  model: FAKE_MODEL, status: "completed", output, 
  // Like the real service: output moderation fails when the answer is a tool call.
  moderation: { input: moderated(), output: output.some((o) => o.type === "function_call") ? BROKEN : moderated() },
  usage: { input_tokens: 500, output_tokens: 100 },
});

const TOPICS = [
  [/brake|fell|crash/, "safety", "high"],
  [/charged|refund/, "billing", "high"],
  [/ready yet/, "order_status", "high"],
  [/open|hours/, "hours", "low"],
  [/rent/, "rentals", "low"],
  [/tune|repair|flat/, "repairs", "low"],
  [/warranty|return/, "returns_warranty", "low"],
];

export function fakeAnswer(request) {
  const answer = decide(request);
  if (/idiot|hate you/i.test(request.input[0].content)) answer.moderation.input = moderated("harassment");
  return answer;
}

function decide(request) {
  if (request.max_output_tokens === 16) return completed(message("OK")); // the reply check
  const text = request.input[0].content.replace(/<\/?customer_message>/g, "").trim();
  if (request.text) {
    const [, topic, urgency] = TOPICS.find(([pattern]) => pattern.test(text.toLowerCase())) ?? [0, "other", "low"];
    return completed(message(JSON.stringify({ topic, urgency, summary: "Local test.", wants_person: false })));
  }
  const result = request.input.findLast((item) => item.type === "function_call_output");
  if (!result) return completed(call("search_help_articles", { query: text }));
  const [, id, answer] = result.output.match(/^\[(HA\d+)\] (.*)/) ?? [];
  if (!id) return completed(call("hand_off", { reason: "No help article answers this." }));
  return completed(call("send_reply", { reply: answer, article_ids: [id] }));
}

if (import.meta.url === pathToFileURL(process.argv[1]).href) {
  const down = process.argv.includes("--down");
  createServer(async (request, response) => {
    let body = "";
    for await (const chunk of request) body += chunk;
    response.writeHead(down ? 500 : 200, { "content-type": "application/json" });
    setTimeout(() => response.end(JSON.stringify(down ? { error: {} } : fakeAnswer(JSON.parse(body)))), 400);
  }).listen(8788, "127.0.0.1", () => console.log(`Fake OpenAI on 8788${down ? " (down)" : ""}`));
}
