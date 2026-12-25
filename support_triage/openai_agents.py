"""The same two agents on OpenAI's Responses API.

Prompts, tools, router and reply check are shared with the Claude version.
Calling the API is billed to your account.
"""

import json

from .agents import REPLY_PROMPT, TOOLS, TRIAGE_PROMPT, TRIAGE_SCHEMA, parse_triage, run_tool
from .core import HandOff, Outcome, Triage, run_pipeline
from .knowledge import load_articles

MODEL = "gpt-6-luna"
MAX_TURNS = 5

FUNCTIONS = [
    {"type": "function", "name": t["name"], "description": t["description"],
     "parameters": t["input_schema"], "strict": True}
    for t in TOOLS
]


def _create(client, **request):
    response = client.responses.create(
        model=MODEL,
        max_output_tokens=16000,
        reasoning={"effort": "low"},
        store=False,
        **request,
    )
    # Nothing from a cut-off or failed response is used.
    if response.status != "completed":
        raise HandOff(f"The model did not finish ({response.status}).")
    return response


def _customer_message(message: str) -> dict:
    return {"role": "user", "content": f"<customer_message>\n{message}\n</customer_message>"}


def classify(message: str, client) -> Triage:
    response = _create(
        client,
        instructions=TRIAGE_PROMPT,
        input=[_customer_message(message)],
        text={"format": {"type": "json_schema", "name": "triage",
                         "schema": TRIAGE_SCHEMA, "strict": True}},
    )
    if not response.output_text:
        raise HandOff("The triage agent gave no answer.")
    return parse_triage(response.output_text)


def answer(message: str, triage: Triage, steps: list[str], client) -> tuple[str, list[str]]:
    articles = load_articles()
    seen = {}
    history = [_customer_message(message)]

    for _ in range(MAX_TURNS):
        response = _create(client, instructions=REPLY_PROMPT, input=list(history), tools=FUNCTIONS)
        calls = [item for item in response.output if item.type == "function_call"]
        if not calls:
            raise HandOff("The reply agent ended without a decision.")

        arguments = [json.loads(call.arguments) for call in calls]
        # A hand-off wins over anything else asked for in the same turn.
        for call, data in zip(calls, arguments):
            if call.name == "hand_off":
                raise HandOff(str(data.get("reason", "The reply agent handed off.")))

        # With store=False the whole output, reasoning included, is sent back.
        history.extend(item.to_dict() for item in response.output)
        for call, data in zip(calls, arguments):
            reply, content, is_error = run_tool(call.name, data, articles, seen, steps)
            if reply:
                return reply
            history.append({"type": "function_call_output", "call_id": call.call_id,
                            "output": f"Error: {content}" if is_error else content})

    raise HandOff("The reply agent reached its turn limit.")


def triage_message(message: str, client=None) -> Outcome:
    if client is None:
        import openai  # optional dependency, only needed with --openai

        client = openai.OpenAI()
    return run_pipeline(
        message,
        lambda text: classify(text, client),
        lambda text, triage, steps: answer(text, triage, steps, client),
    )
