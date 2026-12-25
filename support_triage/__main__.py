"""Run the simulated inbox, or one message: python -m support_triage ["message"]"""

import argparse
import json
import os
import sys

from .core import REPLIED, Outcome
from .knowledge import DATA


def show(sender: str, message: str, outcome: Outcome) -> None:
    print(f"\n{sender}: {message}")
    print(f"  topic: {outcome.topic} | urgency: {outcome.urgency}")
    if outcome.action == REPLIED:
        print(f"  AUTO REPLY ({', '.join(outcome.article_ids)}): {outcome.reply}")
    else:
        print(f"  TO A PERSON: {outcome.reason}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="support_triage", description=__doc__)
    parser.add_argument("message", nargs="?", help="a customer message; omit to run the inbox")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--live", action="store_true",
                      help="use the Claude agents (needs credentials; billed)")
    mode.add_argument("--openai", action="store_true",
                      help="use the OpenAI agents (needs OPENAI_API_KEY; billed)")
    args = parser.parse_args(argv)

    if args.live:
        try:
            import anthropic  # noqa: F401
        except ImportError:
            print("Install the SDK first: pip install -r requirements.txt", file=sys.stderr)
            return 1
        from .agents import triage_message
    elif args.openai:
        try:
            import openai  # noqa: F401
        except ImportError:
            print("Install the SDK first: pip install -r requirements.txt", file=sys.stderr)
            return 1
        if not os.environ.get("OPENAI_API_KEY"):
            print("Set OPENAI_API_KEY first.", file=sys.stderr)
            return 1
        from .openai_agents import MODEL, triage_message

        print(f"OpenAI mode: model {MODEL}. Calls are billed to your account.")
    else:
        from .offline import triage_message

        print("Offline mode: rule-based stand-in, no AI model is called.")

    if args.message is not None:
        inbox = [{"from": "Customer", "text": args.message}]
    else:
        with open(DATA / "inbox.json", encoding="utf-8") as handle:
            inbox = json.load(handle)
    for item in inbox:
        outcome = triage_message(item["text"])
        show(item["from"], item["text"], outcome)
        if args.live or args.openai:
            for step in outcome.steps:
                print(f"    - {step}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
