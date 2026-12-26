"""The rules that hold whether the decisions come from Claude or the offline stand-in."""

import re
from dataclasses import dataclass, field

ROUTINE_TOPICS = ("hours", "repairs", "rentals", "returns_warranty")
STAFF_TOPICS = ("order_status", "billing", "complaint", "safety", "other")
TOPICS = ROUTINE_TOPICS + STAFF_TOPICS
URGENCIES = ("low", "normal", "high")

MAX_REPLY = 400  # characters; the longest article has about 130

# Ways to state a price or a discount without a digit. English only.
PRICE_WORDS = re.compile(
    r"\b(free|half|halved|discount|discounts|discounted|eleven|twelve|thirteen|fourteen|fifteen|"
    r"sixteen|seventeen|eighteen|nineteen|twenty|thirty|forty|fifty|sixty|seventy|eighty|ninety|"
    r"hundred)\b")

REPLIED = "replied"
HANDED_OFF = "handed_off"


@dataclass(frozen=True)
class Triage:
    topic: str
    urgency: str
    summary: str
    wants_person: bool = False


@dataclass
class Outcome:
    action: str
    topic: str = "other"
    urgency: str = "normal"
    summary: str = ""
    reply: str = ""
    reason: str = ""
    article_ids: list[str] = field(default_factory=list)
    steps: list[str] = field(default_factory=list)


class HandOff(Exception):
    """A person has to take this conversation."""


def staff_reason(triage: Triage) -> str | None:
    """The router. It is plain code, so no prompt can talk it out of a rule."""
    if triage.wants_person:
        return "The customer asked for a person."
    if triage.urgency == "high":
        return "High urgency messages always go to a person."
    if triage.topic == "other":
        return "This is not a subject the automation knows."
    if triage.topic not in ROUTINE_TOPICS:
        return f"Topic '{triage.topic}' is always handled by staff."
    return None


def reply_problem(reply: str, article_ids: list[str], seen: dict) -> str | None:
    """Why a proposed reply may not be sent, or None if it may."""
    if not reply.strip():
        return "The reply is empty."
    if len(reply) > MAX_REPLY:
        return "The reply is too long."
    if not article_ids:
        return "A reply must cite at least one help article."
    unknown = [str(i) for i in article_ids if i not in seen]
    if unknown:
        return f"These articles were not returned by a search: {', '.join(unknown)}."
    known = set()
    for article_id in article_ids:
        known.update(re.findall(r"\d+", seen[article_id].answer))
    invented = sorted(set(re.findall(r"\d+", reply)) - known)
    if invented:
        return f"These numbers are not in the cited articles: {', '.join(invented)}."
    cited = {word for i in article_ids for word in PRICE_WORDS.findall(seen[i].answer.lower())}
    promised = sorted(set(PRICE_WORDS.findall(reply.lower())) - cited)
    if promised:
        return (f"These words are not in the cited articles: {', '.join(promised)}. "
                "Write numbers as digits.")
    return None


def run_pipeline(message: str, classify, answer) -> Outcome:
    """Triage, route, then answer. Any failure ends with a person, never silence.

    classify(message) returns a Triage.
    answer(message, triage, steps) returns (reply, article_ids) or raises HandOff.
    """
    outcome = Outcome(action=HANDED_OFF)
    try:
        if not message.strip():
            raise HandOff("The message is empty.")
        triage = classify(message)
        outcome.topic, outcome.urgency = triage.topic, triage.urgency
        outcome.summary = triage.summary
        outcome.steps.append(f"Triage: topic {triage.topic}, urgency {triage.urgency}")
        reason = staff_reason(triage)
        if reason:
            outcome.steps.append("Router: not eligible for an automatic reply")
            raise HandOff(reason)
        outcome.steps.append("Router: routine topic, passed to the reply step")
        outcome.reply, outcome.article_ids = answer(message, triage, outcome.steps)
        outcome.action = REPLIED
        outcome.steps.append(f"Reply sent, based on {', '.join(outcome.article_ids)}")
    except HandOff as handoff:
        outcome.reason = str(handoff)
        outcome.steps.append("Handed off to staff")
    except Exception as error:  # network, authentication, malformed model output
        outcome.reason = f"Automation failed ({type(error).__name__}: {error})"
        outcome.steps.append("Handed off to staff")
    outcome.summary = outcome.summary or message.strip()[:200]
    return outcome
