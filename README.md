# Customer support triage with AI agents

A small demo of support triage. A customer message arrives, it gets a topic and an urgency, routine questions are answered from help articles, and everything else goes to a person.

**The bike shop, its help articles, the customers and all messages are fictional.** Nothing is connected to a real messaging channel.

**[Try it in your browser](https://troopersan.github.io/support-triage-demo/)** (rule-based mode, nothing to install).

![The demo page: pick a customer message and see whether it is answered automatically or sent to a person](docs/screenshot.png)

```mermaid
flowchart LR
    M[Customer message] --> T[Triage agent<br>topic + urgency]
    T --> R{Router<br>plain code}
    R -->|urgent, sensitive or asks for a person| H[Staff]
    R -->|routine| A[Reply agent<br>with tools]
    KB[(Help articles)] <-->|search| A
    A -->|unsure| H
    A -->|send_reply| G{Reply check<br>plain code}
    G -->|passes| S[Sent to customer]
    G -->|blocked| A
```

## Two ways to run it

| | Offline mode (default) | Live modes |
|---|---|---|
| Who decides | A rule-based stand-in, **not AI** | Two AI agents, from Claude (`--live`) or OpenAI (`--openai`) |
| API key | Not needed | Needed, billed to your account |
| Used by | The web page, the tests | The command line |

Both share the router and the reply check.

## Run it locally

Python 3.10 or later. Offline mode has no dependencies.

```bash
python -m support_triage                          # the whole simulated inbox
python -m support_triage "Are you open Sunday?"   # one message
python -m unittest
```

For the web page, run `python -m http.server 8000` and open <http://localhost:8000>. It runs the offline Python code in the browser with [Pyodide](https://pyodide.org).

For the Claude agents:

```bash
pip install -r requirements.txt
ant auth login        # or set ANTHROPIC_API_KEY, ant CLI: https://platform.claude.com/docs/en/cli-sdks-libraries/cli/quickstart
python -m support_triage --live "My brakes feel strange, is it safe to ride?"
```

Or with OpenAI (`gpt-6-luna`, set `OPENAI_API_KEY` first):

```bash
python -m support_triage --openai
```

Each message takes one API call for triage and, if it is routine, usually two or three more to answer. The Claude model (`claude-opus-5-6`) requires 30-day data retention on the API account.

## Safety rules

These are enforced in code, not only asked for in a prompt:

- **Urgent and sensitive messages never reach the reply agent.** Safety, billing, complaints, order status, unknown topics and requests for a person go to staff.
- **A reply must cite an article the agent actually found.**
- **A reply with a number that is not in the cited articles is blocked**, so a price or a time written in digits cannot be made up.
- **A hand-off wins** if the agent asks for both a hand-off and a reply.
- **Failures go to a person**: API errors, refusals, cut-off answers and too many turns.
- **Customer text is treated as data.** This lowers the risk of prompt injection but does not remove it.

## Live test

One run of the simulated inbox with OpenAI `gpt-6-luna` (`--openai`), on 25 December 2026:

| Measure | Result |
|---|---|
| Messages sent to the expected destination | 8 of 8 |
| Answered automatically | 4 (their facts matched the cited articles, checked by hand) |
| Sent to a person | 4 |
| Errors | 0 |

This is a smoke test, not an accuracy figure: eight easy messages written for this demo, run once. No reply had to be blocked. The Claude agents have not been run against the real API.

## Limits and next steps

- The tests run the agent loop against a fake client. They check the code around the model, not how well the model classifies or writes. A labelled message set scored in live mode would be the next step.
- The number check does not catch a made-up claim with no digits in it.
- The stand-in matches keywords. It is easy to fool and is only there to show the flow.
- A real deployment would need a queue for staff, logging, access control, personal data handling and a connection to the messaging channel.

Built with [Claude Code](https://claude.com/claude-code).
