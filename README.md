# InboxIQ: approval-gated email triage agent

**Live app:** https://inboxiq-gamma.vercel.app (API on Render's free tier, so the first request after a quiet spell can take up to a minute while it wakes up)

An email triage agent built with LangGraph and Langfuse, served as a multi-user web app. People sign in with Google, and the Inbox view shows their mail from the last 7 days, read and unread, up to 50 emails. Each email gets a category label (support, invoice, lead, spam or other) but no draft. Users tick the emails they want answered, and InboxIQ writes drafts for them to approve, edit, have rewritten from their instructions, or discard. An approved reply becomes a Gmail draft. Users can also **monitor a conversation**: new mail in that thread is then drafted automatically, or sent automatically if they choose that for the thread.

## Architecture

```mermaid
flowchart TD
    WEB["React dashboard (web/)<br/>FastAPI (api/)"] --> SYNC
    WK["worker / POST /internal/poll<br/>polls each user"] --> SYNC
    SYNC["sync_inbox<br/>Gmail inbox, last 7 days, read + unread, max 50<br/>or emails.json (dev user)"] --> BULK{"bulk mail?<br/>(List-Unsubscribe, no-reply...)"}
    BULK -->|yes| OTH["label 'other'<br/>no LLM call"]
    BULK -->|no| CLS0["classify<br/>gpt-oss-20b, structured output"]
    OTH --> INBOX["Inbox tab<br/>status: new"]
    CLS0 --> INBOX
    INBOX -->|"user selects emails<br/>POST /api/emails/draft"| G
    SYNC -->|"new mail in a<br/>monitored thread"| G

    subgraph G["LangGraph (one run per email)"]
        ST{"start<br/>already classified?"} -->|no| CLS["classify"]
        ST -->|yes| RT
        CLS --> RT{"route"}
        RT -->|support| DS["draft_support"]
        RT -->|invoice| DI["draft_invoice"]
        RT -->|lead| DL["draft_lead"]
        RT -->|"spam / other, requested"| DG["draft_general"]
        RT -->|"spam / other, not requested"| NA["no_action<br/>status: skipped"]
        DS & DI & DL & DG --> AS{"auto_send?<br/>(thread monitored in send mode)"}
        AS -->|no| AP["approval<br/>interrupt(): graph pauses"]
        AS -->|yes| SR["send_reply<br/>atomic claim, then messages.send"]
        AP -->|"approve / edit"| SD["save_draft<br/>Gmail drafts.create"]
        AP -->|"revise<br/>(model rewrites draft)"| AP
        AP -->|discard| REJ(["END: rejected"])
    end

    CK[("Postgres checkpointer<br/>thread_id = user_id:email_id")] -.->|"state saved after every step"| AP
    LF["Langfuse<br/>traces, prompts, scores, cost"] -.-> CLS0
```

- **State:** one typed dict shared by all nodes (email fields, category, reason, draft, status, final draft, Gmail ids). Nodes return only the keys they change.
- **Two stages:** syncing only classifies (one cheap call per new email, none for bulk mail). The full graph runs only when the user asks for a draft or the email belongs to a monitored conversation. Emails classified during sync skip the `classify` node.
- **Routing:** a plain Python function picks the branch from the classifier's category, so control flow is code and not model output. Spam and other emails get the `draft_general` node only when the user explicitly asked for a reply.
- **Pause and resume:** `interrupt()` stops the graph and the checkpointer saves its state. The dashboard (or `cli.py review`) resumes it later with the human's decision.
- **Revisions:** "Ask for changes" rewrites the pending draft outside the graph (`revise_draft` in `nodes.py`), then resumes it with a `revise` decision that loops back to `approval`, so the new draft waits for approval again. A failed rewrite leaves the pending draft untouched. The state counts `revisions`, capped at 5 per email.
- **Model fallback:** drafting calls go to `GROQ_MODEL` with a timeout (`GROQ_TIMEOUT_SECONDS`) and fall back to `GROQ_FALLBACK_MODEL` if the main model errors, times out or is rate limited.
- **Per-run settings** (Gmail service, `auto_send` from the monitored thread's mode, the send claim) go in `config["configurable"]`, not in state, so they never reach checkpoints.
- **Observability:** one Langfuse trace per email, grouped into one session per user and tagged by plan (`plan:<plan>`). Prompts are fetched from Langfuse at runtime, and each decision is logged as a `human_decision` score (auto-sent replies get an `auto_sent` score).

## Metrics

| Metric | Value | Basis |
|---|---|---|
| Graph size | 9 nodes (classify, 4 drafters, no_action, approval, save_draft, send_reply), 5 categories | from the code |
| LLM calls per email | 0 for bulk mail, 1 to classify; +1 only when a draft is requested or the thread is monitored; +1 per "Ask for changes" (max 5) | from the code |
| Models | drafting: `openai/gpt-oss-120b` (`GROQ_MODEL`), falling back to `openai/gpt-oss-20b` (`GROQ_FALLBACK_MODEL`); sorting: `openai/gpt-oss-20b` (`GROQ_CLASSIFY_MODEL`), on Groq. Separate models have separate Groq rate limits | config |
| Model price | $0.15 per 1M input tokens, $0.60 per 1M output tokens | Langfuse model definition |
| Skipped-path trace | about 400 tokens, 0.7 to 2.8 s end to end | observed in Langfuse |
| Estimated cost per email | about $0.0001 skipped, about $0.0003 with a draft | estimate from token counts, verify in Langfuse per user or plan tag |
| Routing check | 10 hand-labelled sample emails, all routed as intended after one prompt fix | manual check, not an eval set |

The prompt fix: a "charged twice" complaint was classified as `invoice`, and a tie-break rule in the classifier prompt moved it to `support`. Accuracy has not been measured on a held-out set, because this project is about the production side (state, approval, observability), not evaluation.

## Project layout

```
state.py            typed state
nodes.py            classifier, drafting nodes (support, invoice, lead, general), revise_draft and no_action
approval.py         interrupt node (approve / edit / reject / revise, which loops back to approval)
save_draft.py       creates the Gmail draft after approval
send_reply.py       auto-reply node (opt-in), guarded by an atomic DB claim
graph.py            graph wiring, accepts a checkpointer
gmail_client.py     per-user Gmail: fetch, drafts.create, messages.send
prompts.py          Langfuse prompt fetch with in-code fallback
triage_service.py   ingest / list / decide / revise, shared by API, worker and CLI
cli.py              terminal front end (dev user by default)
api/                FastAPI app: Google sign-in, sessions, emails, settings, monitors,
                    worker (api/worker.py) and the cron poll endpoint (api/routes/internal.py)
alembic/            database migrations
web/                React dashboard (Vite + TypeScript + TanStack Query)
render.yaml         Render blueprint for the API
.github/workflows/  scheduled poll that wakes the Render instance
emails.json         sample inbox for the dev user
```


## Setup

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env           # fill in keys; the file explains how to generate secrets
docker compose up -d           # Postgres on localhost:5433
alembic upgrade head
cd web && npm install && cd ..
```

### Google OAuth (private beta, up to 100 users)

1. In Google Cloud, enable the Gmail API and create an OAuth client of type **Web application**.
2. Add `http://localhost:5173/auth/google/callback` as an authorized redirect URI (use your real domain in production). Put the client id and secret in `.env`.
3. On the OAuth consent screen, choose External and add these scopes: `openid`, `userinfo.email`, `userinfo.profile`, `gmail.readonly`, `gmail.compose`.
4. Choose a publishing status:
   - **Testing:** you add each beta user under Test users. Their sign-in expires every 7 days.
   - **In production, unverified:** anyone can sign in after clicking past Google's "hasn't verified this app" screen. Google caps an unverified app at 100 users in total.

   `BETA_USER_LIMIT` puts sign-ups past the cap on a waitlist instead of failing. Lifting Google's cap requires app verification plus a CASA security assessment, because `gmail.readonly` and `gmail.compose` are restricted scopes.

For cost to show in Langfuse, add a model definition for your model under Settings, then Models.

## Running

```bash
uvicorn api.main:app --port 8001 --reload   # API
python -m api.worker                        # polls every user's inbox every POLL_MINUTES
cd web && npm run dev                       # http://localhost:5173 (proxies /api and /auth to :8001)
```

With `DEV_LOGIN=1` and the Vite dev server (`npm run dev`), the sign-in page shows "Use the sample inbox", which logs in as a dev user whose inbox is `emails.json`. That user needs no Google setup.

### Using the dashboard

- **Tabs:** Inbox (classified, no draft yet), Pending (drafts waiting for you), Sent (auto-sent replies) and History (approved, edited, rejected, skipped).
- **Drafting:** tick emails in Inbox and press "Draft reply" (or "Draft N replies"); drafts appear in Pending, where you approve (saved as a Gmail draft), edit, ask the model for changes ("Ask for changes": describe what to change and it rewrites the draft; one rewrite per 15 s per user, up to 5 per email), or discard them.
- **Monitoring:** from an email, choose *Draft for my approval* or *Send automatically* for its conversation. Monitored threads are listed under Settings, where you can change their mode or stop monitoring. Settings also has the automatic-check toggle; "Check now" in the Inbox fetches mail on demand.
- **Keyboard:** `↑`/`↓` move; in Inbox `s` selects and `d` drafts; in Pending `e` edits, `a` approves and `r` asks for changes. The available shortcuts are shown at the bottom of the reading pane.
- **Cold starts:** the sign-in page wakes the API in the background by polling `/healthz`. If the API is still asleep when you press "Continue with Google", the button shows "Getting things ready…" until it answers (up to 2 minutes), instead of sending you to Render's wake-up page.

The CLI acts on the same database:

```bash
python cli.py ingest                       # dev user, emails.json
python cli.py draft e1 e3                  # write drafts for chosen inbox emails
python cli.py status
python cli.py review                       # approve / edit / reject pending drafts
python cli.py --user you@gmail.com status  # a user who signed in through the web app
```

## Deployment

```
browser ──► Vercel (web/, inboxiq-gamma.vercel.app) ──/api, /auth──► Render (FastAPI) ──► Neon Postgres
GitHub Actions (every 10 min) ──POST /internal/poll──► Render: wakes the free instance, polls all inboxes
```

- **Frontend:** a Vercel project with root `web/`, deployed on every push to `main`. `web/vercel.json` forwards `/api`, `/auth` and `/healthz` to the API, so the browser only ever talks to the Vercel domain and session cookies stay first-party.
- **Database:** a Neon project. Use its **direct** (non-pooler) connection string as `DATABASE_URL`.
- **API:** on Render, choose New → Blueprint and pick this repo. `render.yaml` creates `inboxiq-api`.
  - Set the `sync: false` variables, with `FRONTEND_URL=https://inboxiq-gamma.vercel.app` and `OAUTH_REDIRECT_URL=https://inboxiq-gamma.vercel.app/auth/google/callback`.
  - Generate a new `TOKEN_ENC_KEY` and `CRON_SECRET` for production. Never change `TOKEN_ENC_KEY` afterwards, or stored Gmail tokens become unreadable.
  - Migrations run on every start.
  - If Render names the service something other than `inboxiq-api`, update the API URLs in `web/vercel.json`.
- **Polling:** add the repo secrets `POLL_URL` (`https://inboxiq-api-flep.onrender.com/internal/poll`) and `CRON_SECRET`. On a paid Render plan, a background worker running `python -m api.worker` can replace the scheduled workflow.
- **Google:** add `https://inboxiq-gamma.vercel.app/auth/google/callback` as an authorized redirect URI on the OAuth client.

## Design decisions

- **Router plus small prompts** instead of one large prompt: each branch has its own guardrails (no refund promises, no prices, no payment confirmations).
- **`interrupt()` instead of polling:** nothing runs while a human decides, and the checkpointer holds the state.
- **Postgres checkpointer:** `PostgresSaver` is passed to `compile()`; the graph did not change when SQLite was swapped out.
- **Idempotency:** `email_index` has a unique `(user_id, email_id)` row that is claimed before the graph runs, so the worker and "Check now" never process the same email twice. A failed run is marked `error` and retried on the next poll.
- **Auto-send is opt-in per conversation.** It only happens for a thread the user monitors in *send* mode, never by category. A double send is worse than a duplicate draft, so `send_reply` atomically claims the row (`status -> sending`) before calling Gmail.
- **No second consent for sending:** `gmail.compose` already allows `messages.send`, because Google has no draft-only scope. The app gates sending itself: it only sends for conversations the user put in send mode.
- **Fallback prompts:** if Langfuse is unreachable or a prompt is missing, the in-code text is used, and it is created in Langfuse the first time.
- **Skipped list:** spam and other emails stay visible in `status`, so a wrongly dropped email can be noticed.

## Security

- Emails are untrusted text. The classifier outputs a fixed category, the drafting nodes have no tools, and a human approves before anything is saved.
- Scopes are Gmail read-only and compose. `messages.send` is called in exactly one place (`send_reply.py`), which is reachable only for new mail in a conversation the user monitors in send mode.
- Refresh tokens are encrypted at rest (Fernet, `TOKEN_ENC_KEY`). Sessions are signed httpOnly cookies, and state-changing requests must come from `FRONTEND_URL`. Every query is scoped to the signed-in user.
- With Gmail, email content ends up in Langfuse traces. Use a test account or mask inputs before real use.

## Known limits

- Polling, not push: new mail shows up within `POLL_MINUTES`. Gmail push (Pub/Sub `watch`) would make it instant.
- The Inbox view covers the last 7 days, up to 50 emails (`INBOX_DAYS` and `INBOX_MAX` in `triage_service.py`). Each new email costs one classification call; drafts are written only on request or for monitored conversations.
- Rate limits: bulk mail (newsletters, notifications, no-reply senders, detected from headers) is labelled without an LLM call, the classifier sees only the first 1,500 characters, and emails that failed to classify are retried on the next check. Sorting and drafting use different models, and Groq caps tokens per minute separately for each model.
- Monitored conversations never auto-answer newsletters, auto-replies (`Auto-Submitted` or `Precedence` headers) or the user's own messages. Auto-sent replies carry `Auto-Submitted: auto-replied`, so other systems don't answer them back.
- Prompts are fetched as plain text and not linked to generations, so Langfuse shows no per-prompt-version metrics.
- `drafts.create` is not idempotent: a crash between the API call and the checkpoint could leave a duplicate draft.
- The "Ask for changes" cooldown (15 s per user) is kept in memory, so it resets on restart and is not shared between API instances.
