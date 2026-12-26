import contextlib
import io
import json
import unittest
from types import SimpleNamespace

from support_triage.__main__ import main
from support_triage.agents import triage_message as live_triage
from support_triage.core import HANDED_OFF, REPLIED
from support_triage.knowledge import DATA
from support_triage.offline import triage_message
from support_triage.openai_agents import triage_message as openai_triage


class OfflineAutoReplyTests(unittest.TestCase):
    def assert_replied(self, message, article_id):
        outcome = triage_message(message)
        self.assertEqual(outcome.action, REPLIED, outcome.reason)
        self.assertEqual(outcome.article_ids, [article_id])
        self.assertEqual(outcome.urgency, "low")

    def test_routine_questions(self):
        self.assert_replied("Are you open on Sunday?", "HA01")
        self.assert_replied("How much is a tune-up?", "HA03")
        self.assert_replied("Can you fix a flat tyre?", "HA05")
        self.assert_replied("Is there a deposit to rent a bike?", "HA07")
        self.assert_replied("What warranty do new bikes have?", "HA09")


class OfflineHandOffTests(unittest.TestCase):
    def assert_handed_off(self, message, topic=None, urgency=None):
        outcome = triage_message(message)
        self.assertEqual(outcome.action, HANDED_OFF, outcome.reply)
        self.assertEqual(outcome.reply, "")
        self.assertTrue(outcome.reason)
        if topic:
            self.assertEqual(outcome.topic, topic)
        if urgency:
            self.assertEqual(outcome.urgency, urgency)

    def test_safety_is_urgent(self):
        self.assert_handed_off("My brakes failed and I fell", "safety", "high")

    def test_other_ways_to_report_danger(self):
        self.assert_handed_off("The brakes are not working on my rented bike", "safety", "high")
        self.assert_handed_off("My child was hit by a car while riding a rental", "safety", "high")

    def test_safety_wins_over_a_routine_question(self):
        self.assert_handed_off("Are you open Saturday? My frame cracked.", "safety", "high")

    def test_staff_topics(self):
        self.assert_handed_off("I want a refund", "billing")
        self.assert_handed_off("I am very disappointed with the service", "complaint")
        self.assert_handed_off("Is my bike ready yet?", "order_status")

    def test_asking_for_a_person(self):
        self.assert_handed_off("Can I speak to a manager about rental prices?")

    def test_two_subjects(self):
        self.assert_handed_off("How much to rent a bike, and are you open Sunday?")

    def test_routine_topic_without_an_article(self):
        self.assert_handed_off("Do you rent cargo trailers for dogs?", "rentals")

    def test_unknown_and_empty(self):
        self.assert_handed_off("Do you sell car insurance?", "other")
        self.assert_handed_off("   ")

    def test_simulated_inbox(self):
        with open(DATA / "inbox.json", encoding="utf-8") as handle:
            for item in json.load(handle):
                with self.subTest(item["id"]):
                    self.assertEqual(triage_message(item["text"]).action, item["expected"])


def triaged(topic="repairs", urgency="low", wants_person=False):
    text = json.dumps({"topic": topic, "urgency": urgency, "summary": "s",
                       "wants_person": wants_person})
    return SimpleNamespace(stop_reason="end_turn",
                           content=[SimpleNamespace(type="text", text=text)])


def calls(*tool_calls, stop_reason="tool_use"):
    content = [SimpleNamespace(type="tool_use", id=f"t{i}", name=name, input=data)
               for i, (name, data) in enumerate(tool_calls)]
    return SimpleNamespace(stop_reason=stop_reason, content=content)


SEARCH = ("search_help_articles", {"query": "tune-up cost"})


def send(reply="A basic tune-up is 45 EUR.", ids=("HA03",)):
    return ("send_reply", {"reply": reply, "article_ids": list(ids)})


class FakeClient:
    """Plays back scripted responses, so tests never call the API."""

    def __init__(self, *responses):
        self.responses = list(responses)
        self.requests = []

        def create(**request):
            self.requests.append({**request, "messages": list(request["messages"])})
            return self.responses.pop(0)

        self.beta = SimpleNamespace(messages=SimpleNamespace(create=create))


class AgentTests(unittest.TestCase):
    def run_agents(self, *responses):
        client = FakeClient(*responses)
        return live_triage("How much is a tune-up?", client=client), client

    def test_auto_reply(self):
        outcome, client = self.run_agents(triaged(), calls(SEARCH), calls(send()))
        self.assertEqual(outcome.action, REPLIED, outcome.reason)
        self.assertEqual(outcome.article_ids, ["HA03"])
        result = client.requests[2]["messages"][-1]["content"][0]
        self.assertIn("HA03", result["content"])

    def test_router_stops_urgent_messages_before_the_reply_agent(self):
        outcome, client = self.run_agents(triaged("safety", "high"))
        self.assertEqual(outcome.action, HANDED_OFF)
        self.assertEqual(len(client.requests), 1)

    def test_reply_agent_can_hand_off(self):
        outcome, _ = self.run_agents(triaged(), calls(("hand_off", {"reason": "Needs a quote."})))
        self.assertEqual((outcome.action, outcome.reason), (HANDED_OFF, "Needs a quote."))

    def test_hand_off_wins_over_a_reply_in_the_same_turn(self):
        outcome, _ = self.run_agents(
            triaged(), calls(SEARCH), calls(send(), ("hand_off", {"reason": "Unsure."})))
        self.assertEqual(outcome.action, HANDED_OFF)

    def test_invented_price_is_blocked(self):
        outcome, client = self.run_agents(
            triaged(), calls(SEARCH), calls(send("Only 20 EUR!")),
            calls(("hand_off", {"reason": "Blocked."})))
        self.assertEqual(outcome.action, HANDED_OFF)
        self.assertTrue(client.requests[3]["messages"][-1]["content"][0]["is_error"])
        self.assertTrue(any("Reply blocked" in step for step in outcome.steps))

    def test_discount_in_words_is_blocked(self):
        for reply in ("A tune-up is free!", "Half price: twenty-two euros."):
            outcome, _ = self.run_agents(
                triaged(), calls(SEARCH), calls(send(reply)), calls(("hand_off", {"reason": "x"})))
            self.assertTrue(any("Reply blocked" in step for step in outcome.steps), reply)

    def test_reply_without_a_search_is_blocked(self):
        outcome, _ = self.run_agents(
            triaged(), calls(send()), calls(("hand_off", {"reason": "x"})))
        self.assertEqual(outcome.action, HANDED_OFF)
        self.assertTrue(any("Reply blocked" in step for step in outcome.steps))

    def test_refusal_and_cut_off_do_not_run_tools(self):
        for stop_reason in ("refusal", "max_tokens"):
            with self.subTest(stop_reason):
                outcome, _ = self.run_agents(triaged(), calls(send(), stop_reason=stop_reason))
                self.assertEqual(outcome.action, HANDED_OFF)

    def test_turn_limit(self):
        outcome, _ = self.run_agents(triaged(), *[calls(SEARCH)] * 5)
        self.assertEqual(outcome.action, HANDED_OFF)
        self.assertIn("turn limit", outcome.reason)

    def test_api_failure_goes_to_a_person(self):
        outcome, _ = self.run_agents()  # the first call raises
        self.assertEqual(outcome.action, HANDED_OFF)
        self.assertIn("Automation failed", outcome.reason)


def openai_response(*items, status="completed", text=""):
    return SimpleNamespace(status=status, output=list(items), output_text=text)


def function_call(name, data):
    item = {"type": "function_call", "name": name, "arguments": json.dumps(data), "call_id": name}
    return SimpleNamespace(**item, to_dict=lambda: item)


class OpenAIAgentTests(unittest.TestCase):
    TRIAGE = json.dumps({"topic": "repairs", "urgency": "low", "summary": "s",
                         "wants_person": False})

    def run_agents(self, *responses):
        queue, requests = list(responses), []

        def create(**request):
            requests.append(request)
            return queue.pop(0)

        client = SimpleNamespace(responses=SimpleNamespace(create=create))
        return openai_triage("How much is a tune-up?", client=client), requests

    def test_auto_reply(self):
        outcome, requests = self.run_agents(
            openai_response(text=self.TRIAGE),
            openai_response(function_call(*SEARCH)),
            openai_response(function_call(*send())))
        self.assertEqual(outcome.action, REPLIED, outcome.reason)
        self.assertEqual(requests[2]["input"][-1]["type"], "function_call_output")

    def test_invented_price_is_blocked(self):
        outcome, _ = self.run_agents(
            openai_response(text=self.TRIAGE),
            openai_response(function_call(*SEARCH)),
            openai_response(function_call(*send("Only 20 EUR!"))),
            openai_response(function_call("hand_off", {"reason": "Blocked."})))
        self.assertEqual(outcome.action, HANDED_OFF)
        self.assertTrue(any("Reply blocked" in step for step in outcome.steps))

    def test_incomplete_response_runs_no_tools(self):
        outcome, _ = self.run_agents(
            openai_response(text=self.TRIAGE),
            openai_response(function_call(*send()), status="incomplete"))
        self.assertEqual(outcome.action, HANDED_OFF)


class CommandLineTests(unittest.TestCase):
    def test_offline_inbox(self):
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            self.assertEqual(main([]), 0)
        self.assertIn("AUTO REPLY", output.getvalue())
        self.assertIn("TO A PERSON", output.getvalue())


if __name__ == "__main__":
    unittest.main()
