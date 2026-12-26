"""The Python and JavaScript versions must decide the same. Needs Node 22 or later."""

import json
import random
import shutil
import subprocess
import unittest
from pathlib import Path
from types import SimpleNamespace

from support_triage import openai_agents
from support_triage.agents import REPLY_PROMPT, TRIAGE_PROMPT, TRIAGE_SCHEMA
from support_triage.core import TOPICS, URGENCIES, Triage, reply_problem, staff_reason
from support_triage.knowledge import DATA, load_articles, search

RUNNER = Path(__file__).resolve().parent / "worker_parity.mjs"
NODE = shutil.which("node")


def message(**triage):
    text = triage.pop("raw", None) or json.dumps(
        {"topic": "repairs", "urgency": "low", "summary": "s", "wants_person": False, **triage})
    return {"status": "completed",
            "output": [{"type": "message", "content": [{"type": "output_text", "text": text}]}]}


def call(*calls, status="completed"):
    return {"status": status,
            "output": [{"type": "function_call", "name": name, "call_id": str(i),
                        "arguments": json.dumps(data)} for i, (name, data) in enumerate(calls)]}


def find(query="tune-up cost"):
    return "search_help_articles", {"query": query}


def send(reply="A basic tune-up is 45 EUR.", ids=("HA03",)):
    return "send_reply", {"reply": reply, "article_ids": list(ids)}


STOP = "hand_off", {"reason": "Unsure."}

# Each case is the list of model responses, played back to both versions.
CONVERSATIONS = {
    "replied": [message(), call(find()), call(send())],
    "handed off by the agent": [message(), call(find()), call(STOP)],
    "hand-off wins": [message(), call(find()), call(send(), STOP)],
    "invented price, then corrected": [message(), call(find()), call(send("Only 20 EUR")), call(send())],
    "price in words": [message(), call(find()), call(send("Forty-five euros, half is free.")), call(STOP)],
    "article never searched": [message(), call(send()), call(STOP)],
    "reply too long": [message(), call(find()), call(send("a" * 401)), call(STOP)],
    "longest reply": [message(), call(find()), call(send("\U0001F6B2" * 400))],
    "empty reply": [message(), call(find()), call(send(" ")), call(STOP)],
    "no article cited": [message(), call(find()), call(send(ids=())), call(STOP)],
    "invalid tool input": [message(), call(("send_reply", {"reply": 5})), call(STOP)],
    "unknown tool": [message(), call(("delete_all", {})), call(STOP)],
    "search without a match": [message(), call(find("zebra")), call(STOP)],
    "no decision": [message(), message(raw="Hello!")],
    "turn limit": [message()] + [call(find())] * 5,
    "triage cut off": [{**message(), "status": "incomplete"}],
    "reply cut off": [message(), call(send(), status="incomplete")],
    "triage without text": [{"status": "completed", "output": []}],
    "triage not JSON": [message(raw="Sure!")],
    "unknown topic": [message(topic="vip")],
    "unknown urgency": [message(urgency="extreme")],
    **{f"router {topic} {urgency}": [message(topic=topic, urgency=urgency), call(STOP)]
       for topic in TOPICS for urgency in URGENCIES},
    "asked for a person": [message(wants_person=True)],
}


def as_sdk(response):
    """The raw JSON in the shape the OpenAI SDK gives to the Python version."""
    items = [SimpleNamespace(**item, to_dict=lambda item=item: item) for item in response["output"]]
    text = "".join(part["text"] for item in response["output"] if item["type"] == "message"
                   for part in item["content"])
    return SimpleNamespace(status=response["status"], output=items, output_text=text)


def run_python(responses):
    queue = [as_sdk(r) for r in responses]
    client = SimpleNamespace(responses=SimpleNamespace(create=lambda **_: queue.pop(0)))
    outcome = openai_agents.triage_message("How much is a tune-up?", client=client)
    # The web server shows fixed sentences instead of technical details or the model's words.
    reason = "Automation failed." if outcome.reason.startswith("Automation failed") else outcome.reason
    if reason == STOP[1]["reason"]:
        reason = "The reply agent could not answer this from the help articles."
    return {"action": outcome.action, "topic": outcome.topic, "urgency": outcome.urgency,
            "reply": outcome.reply, "reason": reason, "article_ids": outcome.article_ids,
            "steps": outcome.steps}


@unittest.skipUnless(NODE, "Node is not installed")
class WorkerParityTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        rng = random.Random(7)
        articles = load_articles()
        words = " ".join(f"{a.question} {a.answer}" for a in articles).split() + [
            "price", "hire", "tire", "zebra", "2", "\u00e9t\u00e9", "\u0130"]
        with open(DATA / "inbox.json", encoding="utf-8") as handle:
            cls.queries = [item["text"] for item in json.load(handle)] + ["", "?!"]
        cls.queries += [" ".join(rng.choices(words, k=rng.randint(1, 8))) for _ in range(500)]

        cls.seen = {a.id: a for a in articles[:6]}
        numbers = ["45", "90", "12", "9:00", "\u0664\u0665", "007", "2,5", "EUR", "", " ", "free", "Half", "forty-five", "carefree"]
        cls.replies = [
            (" ".join(rng.choices(numbers, k=rng.randint(0, 4))),
             rng.sample(["HA01", "HA03", "HA05", "HA09", "HA99", "__proto__"], k=rng.randint(0, 3)))
            for _ in range(500)]
        cls.triages = [{"topic": t, "urgency": u, "summary": "", "wants_person": w}
                       for t in TOPICS for u in URGENCIES for w in (True, False)]
        cases = {"queries": cls.queries, "replies": cls.replies, "seen": list(cls.seen),
                 "triages": cls.triages, "conversations": list(CONVERSATIONS.values())}
        result = subprocess.run([NODE, str(RUNNER)], input=json.dumps(cases), text=True,
                                capture_output=True, encoding="utf-8", timeout=60)
        if result.returncode:
            raise AssertionError(result.stderr)
        cls.js = json.loads(result.stdout)

    def test_prompts_tools_and_limits(self):
        self.assertEqual(self.js["config"], {
            "model": openai_agents.MODEL, "turns": openai_agents.MAX_TURNS,
            "triage_prompt": TRIAGE_PROMPT, "reply_prompt": REPLY_PROMPT,
            "schema": TRIAGE_SCHEMA, "functions": openai_agents.FUNCTIONS})

    def test_search(self):
        articles = load_articles()
        for query, got in zip(self.queries, self.js["searches"], strict=True):
            self.assertEqual([a.id for a in search(query, articles)], got, query)

    def test_router(self):
        for triage, got in zip(self.triages, self.js["routes"], strict=True):
            self.assertEqual(staff_reason(Triage(**triage)), got, triage)

    def test_reply_check(self):
        for (reply, ids), got in zip(self.replies, self.js["checks"], strict=True):
            self.assertEqual(reply_problem(reply, ids, self.seen), got, (reply, ids))

    def test_whole_conversations(self):
        for (name, responses), got in zip(CONVERSATIONS.items(), self.js["outcomes"], strict=True):
            with self.subTest(name):
                self.assertEqual(run_python(responses), got)


if __name__ == "__main__":
    unittest.main()
