// Runs the JavaScript version on the cases that test_worker_parity.py sends on stdin.

import ARTICLES from "../data/help_articles.json" with { type: "json" };
import * as js from "../worker/src/triage.js";

let input = "";
for await (const chunk of process.stdin.setEncoding("utf8")) input += chunk;
const cases = JSON.parse(input);
const seen = new Map(ARTICLES.filter((a) => cases.seen.includes(a.id)).map((a) => [a.id, a]));

const clean = { input: { categories: {} }, output: { categories: {} } };
const outcomes = [];
for (const responses of cases.conversations) {
  const queue = [...responses];
  const create = js.openAI({
    apiKey: "", base: "", usage: { calls: 0, input_tokens: 0, output_tokens: 0 },
    fetcher: async () => Response.json({ ...queue.shift(), moderation: clean }),
  });
  outcomes.push(await js.triageMessage("How much is a tune-up?", create));
}

process.stdout.write(JSON.stringify({
  config: {
    model: js.MODEL, turns: js.MAX_TURNS, triage_prompt: js.TRIAGE_PROMPT, reply_prompt: js.REPLY_PROMPT,
    schema: js.TRIAGE_SCHEMA, functions: js.FUNCTIONS,
  },
  searches: cases.queries.map((query) => js.search(query).map((a) => a.id)),
  routes: cases.triages.map((triage) => js.staffReason(triage)),
  checks: cases.replies.map(([reply, ids]) => js.replyProblem(reply, ids, seen)),
  outcomes,
}));
