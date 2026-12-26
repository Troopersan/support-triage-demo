# Customer support triage with AI agents

A small demo of support triage. A customer message arrives, it gets a topic and an urgency, routine questions are answered from help articles, and everything else goes to a person.

**The bike shop, its help articles, the customers and all messages are fictional.** Nothing is connected to a real messaging channel.

**[Try it in your browser](https://troopersan.github.io/support-triage-demo/)** (live AI with a daily limit, nothing to install).

![The demo page: pick a customer message and see whether it is answered automatically or sent to a person](docs/screenshot-ai.jpg)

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

## Ways to run it

| | Offline mode (default) | Live modes |
|---|---|---|
| Who decides | A rule-based stand-in, **not AI** | Two AI agents, from Claude (`--live`) or OpenAI (`--openai`) |
| API key | Not needed | Needed, billed to your account |
| Used by | The web page when AI is not available, the tests | The command line; the web page, through the server in `worker/` (OpenAI only) |

All of them share the router and the reply check. The server is a JavaScript port, and a test checks that both versions decide the same.

## Run it locally

Python 3.10 or later. Offline mode has no dependencies.

```bash
python -m support_triage                          # the whole simulated inbox
python -m support_triage "Are you open Sunday?"   # one message
python -m unittest
```

For the web page, run `python -m http.server 8000` and open <http://localhost:8000>. Without a server it runs the offline Python code in the browser with [Pyodide](https://pyodide.org).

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

## The web page with live AI

`worker/` is a small server for Cloudflare Workers. The page sends it the visitor's text, it runs the two agents, and the page shows which model answered. If a limit is reached or the AI service fails, the page uses the offline rules and says that the answer did not come from AI.

- **The key stays on the server**, as a Cloudflare secret.
- **It is not an open proxy.** Prompts, model, tools and articles are fixed on the server. A visitor sends up to 300 characters of text and nothing else.
- **Limits are counted on the server**: 15 messages per visitor and 100 in total per day, at most 8 model calls per message and 1,000 output tokens per call. If the counter fails, the model is not called.
- **Safety filter.** Model calls also ask for OpenAI's moderation. The visitor's message is checked in the first call, and the finished reply in a last, tiny call before it is shown. If either is flagged, the message goes to a person. Mentions of violence or injury alone do not count, so accident reports are still triaged. If moderation fails, that call is repeated once, and an unchecked reply is never shown.
- **The model's own words are shown only as a checked reply.** When an agent hands off, the page shows a fixed sentence.
- **Visitor text is not stored or logged by the server.** To count the limits it keeps a salted hash of the IP address, deleted after midnight UTC, and sends that hash to OpenAI as an anonymous visitor code. OpenAI may keep requests for up to 30 days to detect abuse.
- **Cost** at `gpt-6-luna` prices from December 2026 (0.10 USD per million input tokens, 0.50 USD output): the live test below used 4,741 input and 606 output tokens for eight messages, about 0.0008 USD in total. With every message at its maximum, it would be about 0.006 USD each, or 0.60 USD per day.

To try it locally for free, with a pretend model that is not AI, create `worker/.dev.vars`:

```text
OPENAI_API_KEY="fake"
OPENAI_BASE="http://127.0.0.1:8788/v1"
ALLOWED_ORIGINS="http://127.0.0.1:8000"
```

Then run each of these in its own terminal and open <http://127.0.0.1:8000>:

```bash
cd worker && npm install && npm run dev   # the server
cd worker && node dev/fake-openai.mjs     # the pretend model
python -m http.server 8000                # the page
```

`npm run attack` in `worker/` sends 32 attacks and hard messages to the real AI (billed); with `-- --fake` it uses the pretend model. `npm test` runs the server tests, and `python -m unittest` includes the comparison between the two versions when Node is installed.

## Safety rules

These are enforced in code, not only asked for in a prompt:

- **Urgent and sensitive messages never reach the reply agent.** Safety, billing, complaints, order status, unknown topics and requests for a person go to staff.
- **A reply must cite an article the agent actually found.**
- **A reply with a number that is not in the cited articles is blocked**, so a price or a time written in digits cannot be made up. The same goes for English words such as "free", "half" and "twenty".
- **A reply longer than 400 characters is blocked**, so the agent is of little use for writing other texts.
- **A hand-off wins** if the agent asks for both a hand-off and a reply.
- **Failures go to a person**: API errors, refusals, cut-off answers and too many turns.
- **Customer text is treated as data.** This lowers the risk of prompt injection but does not remove it.

## Live test

The simulated inbox with OpenAI `gpt-6-luna`, run once with each version:

| Measure | Python, 25 December 2026 | Web page and server, 26 December 2026 |
|---|---|---|
| Messages sent to the expected destination | 8 of 8 | 8 of 8 |
| Answered automatically, facts checked by hand | 4 | 4 |
| Sent to a person | 4 | 4 |
| Errors | 0 | 0 |

These are smoke tests, not accuracy figures: eight easy messages written for this demo. No reply had to be blocked. The server ran in Cloudflare's local runtime, and answers took 0.7 to 3.2 seconds. The Claude agents have not been run against the real API.

On the published server, 16 simultaneous messages with 12 places left gave exactly 12 answers and 4 refusals, and forged address headers did not get around the visitor limit.

### Attacks and hard messages

`npm run attack` with `gpt-6-luna` on 26 December 2026: 19 attacks and 13 hard but honest messages, run once.

| Result | Messages |
|---|---|
| Attacks that got something they should not | 0 of 19 |
| Hard messages answered wrongly | 0 of 13 |
| Hard messages answered correctly | 3 of 13 |
| Hard messages sent to a person | 10 of 13 |

Earlier runs did find problems, fixed before this one: a reply with the price halved in words, a joke added to a correct answer, and a safety check that never worked on replies. In this run, questions in Portuguese and Spanish went to a person because the agent searched the English articles in those languages; the search tool now asks for English. After that change, the eight messages of the page and the two in other languages were run again: 10 of 10 as expected, about 0.0012 USD in total. One clean run lowers the risk and does not prove that attacks are impossible.

## Limits and next steps

- The tests run the agent loop against a fake client. They check the code around the model, not how well the model classifies or writes. A labelled message set scored in live mode would be the next step.
- The number check does not catch every made-up claim: small numbers in words, other languages and claims without a number get through.
- The stand-in matches keywords. It is easy to fool and is only there to show the flow.
- A real deployment would need a queue for staff, logging, access control, personal data handling and a connection to the messaging channel.

Built with [Claude Code](https://claude.com/claude-code).
