# InboxIQ: approval-gated email triage agent

An email triage agent built with LangGraph and Langfuse. It reads emails, classifies them, drafts replies for the ones that need one, and pauses for a human to approve, edit or reject before anything is saved. The code has no send call: the only write to Gmail is creating a draft.

## Architecture

```mermaid
flowchart TD
    CLI["cli.py<br/>ingest / status / review"] --> SRC["Source<br/>Gmail unread (read-only) or emails.json"]
    SRC --> CLS["classify<br/>structured output, temperature 0"]
    CLS --> RT{"route"}
    RT -->|support| DS["draft_support"]
    RT -->|invoice| DI["draft_invoice"]
    RT -->|lead| DL["draft_lead"]
    RT -->|"spam / other"| NA["no_action<br/>status: skipped"]
    DS --> AP["approval<br/>interrupt(): graph pauses"]
    DI --> AP
    DL --> AP
    AP -->|"approve / edit"| SD["save_draft<br/>Gmail drafts.create"]
    AP -->|reject| REJ(["END: rejected"])
    SD --> DONE(["END"])
    NA --> DONE
    CK[("SQLite checkpointer<br/>thread_id = email id")] -.->|"state saved after every step"| AP
    LF["Langfuse<br/>traces, prompts, scores, cost"] -.-> CLS
```

- **State:** one typed dict shared by all nodes (email fields, category, reason, draft, status, final draft, Gmail ids). Nodes return only the keys they change.
- **Routing:** a plain Python function picks the branch from the classifier's category, so control flow is code and not model output.
- **Pause and resume:** `interrupt()` stops the graph and the checkpointer saves its state. `review` resumes it later with the human's decision.
- **Observability:** one Langfuse trace per email, grouped by session and tagged by client. Prompts are fetched from Langfuse at runtime, and each decision is logged as a `human_decision` score.

## Metrics

| Metric | Value | Basis |
|---|---|---|
| Graph size | 7 nodes, 5 categories | from the code |
| LLM calls per email | 1 on the skipped path, 2 on the reply path | from the graph |
| Model | `openai/gpt-oss-120b` on Groq, set with `GROQ_MODEL` | config |
| Model price | $0.15 per 1M input tokens, $0.60 per 1M output tokens | Langfuse model definition |
| Skipped-path trace | about 400 tokens, 0.7 to 2.8 s end to end | observed in Langfuse |
| Estimated cost per email | about $0.0001 skipped, about $0.0003 with a draft | estimate from token counts, verify in Langfuse by client tag |
| Routing check | 10 hand-labelled sample emails, all routed as intended after one prompt fix | manual check, not an eval set |

The prompt fix: a "charged twice" complaint was classified as `invoice`, and a tie-break rule in the classifier prompt moved it to `support`. Accuracy has not been measured on a held-out set, because this project is about the production side (state, approval, observability), not evaluation.

## Project layout

state.py typed state
nodes.py classifier and drafting nodes
approval.py interrupt node (approve / edit / reject)
save_draft.py creates the Gmail draft after approval
graph.py graph wiring, accepts a checkpointer
gmail_client.py read-only fetch and drafts.create
prompts.py Langfuse prompt fetch with in-code fallback
cli.py ingest, status, review
emails.json sample emails for testing without Gmail


## Setup

```bash
git clone https://github.com/AkshatforGithub/InboxIQ.git
cd InboxIQ
python3 -m venv .venv && source .venv/bin/activate
pip install langgraph langchain-groq python-dotenv pydantic langgraph-checkpoint-sqlite \
    langfuse google-api-python-client google-auth-oauthlib
cp .env.example .env   # then fill in your own values
```

`.env` variables: `GROQ_API_KEY`, `GROQ_MODEL`, `LANGFUSE_PUBLIC_KEY`, `LANGFUSE_SECRET_KEY`, `LANGFUSE_HOST`, `CLIENT_NAME`.

For Gmail, create an OAuth client (Desktop app) in Google Cloud, enable the Gmail API, and save the JSON as `credentials.json`. Use a test account. The first run opens a browser for login, and in Testing mode the token expires after about 7 days.

For cost to show in Langfuse, add a model definition for your model under Settings, then Models.

## Usage

```bash
python cli.py ingest              # run sample emails
python cli.py ingest --gmail      # fetch unread Gmail
python cli.py status              # new, pending approval, skipped, approved, ...
python cli.py review              # approve, edit, reject or skip pending drafts
CLIENT_NAME=clientB python cli.py ingest   # tag traces for per-client cost
```

## Design decisions

- **Router plus small prompts** instead of one large prompt: each branch has its own guardrails (no refund promises, no prices, no payment confirmations).
- **`interrupt()` instead of polling:** nothing runs while a human decides, and the checkpointer holds the state.
- **SQLite checkpointer:** simple for local use. It is passed to `compile()`, so a Postgres saver can replace it without touching the graph.
- **Idempotency:** the Gmail message id is the `thread_id`, and `ingest` skips ids that already have saved state.
- **Fallback prompts:** if Langfuse is unreachable or a prompt is missing, the in-code text is used, and it is created in Langfuse the first time.
- **Skipped list:** spam and other emails stay visible in `status`, so a wrongly dropped email can be noticed.

## Security

- Emails are untrusted text. The classifier outputs a fixed category, the drafting nodes have no tools, and a human approves before anything is saved.
- Scopes are Gmail read-only and compose. Google has no draft-only scope, so the code enforces it: `grep -n send gmail_client.py` returns nothing.
- With Gmail, email content ends up in Langfuse traces. Use a test account or mask inputs before real use.

## Known limits

- `thread_id` is the email id, so `CLIENT_NAME` only tags traces and does not separate state per client.
- Prompts are fetched as plain text and not linked to generations, so Langfuse shows no per-prompt-version metrics.
- `drafts.create` is not idempotent: a crash between the API call and the checkpoint could leave a duplicate draft.
.


