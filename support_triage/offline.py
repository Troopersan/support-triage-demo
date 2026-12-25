"""A rule-based stand-in for the two agents, so the demo runs without an API key.

This is NOT AI. It exists to show the flow and the safety rules, and it hands off
when its rules are unsure.
"""

import re

from .core import ROUTINE_TOPICS, HandOff, Outcome, Triage, reply_problem, run_pipeline
from .knowledge import load_articles, search

# Checked in this order: the more serious topic wins.
PATTERNS = {
    "safety": r"fell|fall|crash\w*|accident|hurt|injur\w*|hit by|bleeding|brakes? (are |is )?(failed|broke|broken|stopped|(not|do not|don't|doesn't|isn't|aren't) work(ing)?)|crack\w*|came off",
    "complaint": r"unhappy|disappoint\w*|terrible|angry|complain\w*|worst|unacceptable|ruined|still (not|broken)",
    "billing": r"charged|refund\w*|invoice|overcharg\w*|money back|payment",
    "order_status": r"my order|where is my|tracking|ready yet|is my \w+ ready|delivery",
    "hours": r"open|opening|hours|clos(e|ed|ing)|park(ing)?",
    "rentals": r"rent\w*|hire",
    "repairs": r"repair\w*|tune[- ]?up|service|flat|puncture|fix",
    "returns_warranty": r"return\w*|exchange|warranty|guarantee",
}
URGENT = r"urgent\w*|asap|emergency|immediately|right now"
DEADLINE = r"today|tonight|tomorrow"
WANTS_PERSON = r"(speak|talk) (to|with)|real person|human|manager|call me"
MIN_COVERAGE = 0.4


def _normalize(message: str) -> str:
    return message.lower().replace("\u2019", "'")


def _has(pattern: str, text: str) -> bool:
    return re.search(rf"\b({pattern})\b", text) is not None


def _matched_topics(message: str) -> list[str]:
    text = _normalize(message)
    return [topic for topic, pattern in PATTERNS.items() if _has(pattern, text)]


def classify(message: str) -> Triage:
    text = _normalize(message)
    matched = _matched_topics(message)
    topic = matched[0] if matched else "other"
    urgent = topic == "safety" or _has(URGENT, text)
    if topic == "order_status" and _has(DEADLINE, text):
        urgent = True
    if urgent:
        urgency = "high"
    else:
        urgency = "low" if topic in ROUTINE_TOPICS else "normal"
    return Triage(topic, urgency, message.strip()[:200], _has(WANTS_PERSON, text))


def answer(message: str, triage: Triage, steps: list[str]) -> tuple[str, list[str]]:
    if len(_matched_topics(message)) > 1 or message.count("?") > 1:
        raise HandOff("The message covers more than one subject.")
    articles = [a for a in load_articles() if a.topic == triage.topic]
    found = search(message, articles, min_coverage=MIN_COVERAGE)
    steps.append(f"Help article search: {', '.join(a.id for a in found) or 'no match'}")
    if not found:
        raise HandOff("No help article answers this.")
    best = found[0]
    problem = reply_problem(best.answer, [best.id], {best.id: best})
    if problem:
        raise HandOff(problem)
    return best.answer, [best.id]


def triage_message(message: str) -> Outcome:
    return run_pipeline(message, classify, answer)
