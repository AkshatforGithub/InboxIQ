"""Shared triage logic for the API, the worker and the CLI. Everything is scoped to one user."""
import json
import logging
from functools import lru_cache
from langfuse import get_client
from langfuse.langchain import CallbackHandler
from langgraph.types import Command
from sqlalchemy import select, text
from sqlalchemy.orm import Session
from api.db import checkpointer
from api.gmail_auth import service_for_user
from api.models import EmailIndex, Settings, User
from graph import build_graph
import gmail_client

log = logging.getLogger("triage")

TABS = {
    "pending": ("pending",),
    "sent": ("sent", "sending"),
    "history": ("approved", "edited", "rejected"),
    "skipped": ("skipped",),
}


@lru_cache(maxsize=1)
def graph():
    return build_graph(checkpointer())


@lru_cache(maxsize=1)
def sample_emails():
    return {e["email_id"]: e for e in json.load(open("emails.json"))}


def thread_id(user: User, email_id: str) -> str:
    return f"{user.id}:{email_id}"


def get_settings(db: Session, user: User) -> Settings:
    s = db.get(Settings, user.id)
    if s is None:
        from api.config import DEFAULT_AUTO_CATEGORIES
        s = Settings(user_id=user.id, poll_enabled=True, auto_reply_enabled=False,
                     auto_reply_categories=list(DEFAULT_AUTO_CATEGORIES))
        db.add(s)
        db.commit()
    return s


def _claim_send(db: Session, user: User):
    def claim(email_id: str) -> bool:
        row = db.execute(text(
            "update email_index set status='sending', updated_at=now() "
            "where user_id=:u and email_id=:e and status not in ('sending','sent') returning id"
        ), {"u": user.id, "e": email_id}).first()
        db.commit()
        return row is not None
    return claim


def _config(db: Session, user: User, email_id: str, handler, svc):
    s = get_settings(db, user)
    return {
        "configurable": {
            "thread_id": thread_id(user, email_id),
            "gmail": svc,
            "auto_reply": s.auto_reply_enabled,
            "auto_categories": list(s.auto_reply_categories or []),
            "claim_send": _claim_send(db, user),
        },
        "callbacks": [handler],
        "run_name": "email-triage",
        "metadata": {
            "langfuse_session_id": f"user-{user.id}",
            "langfuse_user_id": str(user.id),
            "langfuse_tags": [f"plan:{user.plan}"],
            "email_id": email_id,
        },
    }


def _sync_index(db: Session, user: User, email_id: str):
    """Copy the outcome of a graph run from the checkpoint into email_index."""
    s = graph().get_state({"configurable": {"thread_id": thread_id(user, email_id)}})
    row = db.scalar(select(EmailIndex).where(EmailIndex.user_id == user.id, EmailIndex.email_id == email_id))
    v = s.values
    row.category = v.get("category")
    row.status = "pending" if s.next else v.get("status", "done")
    row.draft_id = v.get("draft_id") or row.draft_id
    row.sent_message_id = v.get("sent_message_id") or row.sent_message_id
    row.error = None
    db.commit()
    return row


def _claim_ingest(db: Session, user: User, e: dict) -> bool:
    """Insert the index row, or re-claim one that errored. False means someone else has it."""
    row = db.execute(text(
        "insert into email_index (user_id, email_id, subject, sender, status, created_at, updated_at) "
        "values (:u, :e, :s, :f, 'processing', now(), now()) "
        "on conflict (user_id, email_id) do update set status='processing', updated_at=now() "
        "where email_index.status='error' returning id"
    ), {"u": user.id, "e": e["email_id"], "s": e.get("subject", ""), "f": e.get("sender", "")}).first()
    db.commit()
    return row is not None


def ingest_for_user(db: Session, user: User, max_results: int = 10) -> int:
    svc = service_for_user(db, user)
    emails = gmail_client.fetch_unread(svc, max_results) if svc else list(sample_emails().values())
    lf = get_client()
    done = 0
    for e in emails:
        if not _claim_ingest(db, user, e):
            continue  # already processed: never run the same email twice
        handler = CallbackHandler()
        try:
            graph().invoke(e, _config(db, user, e["email_id"], handler, svc))
            row = _sync_index(db, user, e["email_id"])
            row.trace_id = getattr(handler, "last_trace_id", None)
            db.commit()
            if row.status == "sent" and row.trace_id:
                lf.create_score(trace_id=row.trace_id, name="auto_sent", value="sent",
                                data_type="CATEGORICAL", comment=row.category)
            done += 1
        except Exception as exc:
            db.rollback()
            log.exception("ingest failed user=%s email=%s", user.id, e["email_id"])
            db.execute(text(
                "update email_index set status='error', error=:err, updated_at=now() "
                "where user_id=:u and email_id=:e and status='processing'"
            ), {"u": user.id, "e": e["email_id"], "err": str(exc)[:500]})
            db.commit()
    lf.flush()
    return done


def _row(db: Session, user: User, email_id: str) -> EmailIndex | None:
    return db.scalar(select(EmailIndex).where(EmailIndex.user_id == user.id, EmailIndex.email_id == email_id))


def serialize(row: EmailIndex) -> dict:
    return {
        "email_id": row.email_id, "subject": row.subject, "sender": row.sender,
        "category": row.category, "status": row.status, "draft_id": row.draft_id,
        "created_at": row.created_at.isoformat(), "updated_at": row.updated_at.isoformat(),
    }


def list_emails(db: Session, user: User, tab: str) -> list[dict]:
    statuses = TABS.get(tab, TABS["pending"])
    rows = db.scalars(select(EmailIndex)
                      .where(EmailIndex.user_id == user.id, EmailIndex.status.in_(statuses))
                      .order_by(EmailIndex.created_at.desc()).limit(200))
    return [serialize(r) for r in rows]


def counts(db: Session, user: User) -> dict:
    rows = db.execute(text("select status, count(*) from email_index where user_id=:u group by status"),
                      {"u": user.id}).all()
    by = dict(rows)
    return {tab: sum(by.get(s, 0) for s in sts) for tab, sts in TABS.items()}


def get_email(db: Session, user: User, email_id: str) -> dict | None:
    row = _row(db, user, email_id)
    if row is None:
        return None
    v = graph().get_state({"configurable": {"thread_id": thread_id(user, email_id)}}).values
    return {**serialize(row), "body": v.get("body", ""), "reason": v.get("reason", ""),
            "draft": v.get("draft", ""), "final_draft": v.get("final_draft", "")}


def decide(db: Session, user: User, email_id: str, action: str, draft: str | None = None) -> dict | None:
    row = _row(db, user, email_id)
    if row is None:
        return None
    if row.status != "pending":
        raise ValueError(f"email is {row.status}, not pending")
    decision = {"action": action}
    if action == "edit":
        decision["draft"] = draft or ""
    svc = service_for_user(db, user) if action != "reject" else None
    graph().invoke(Command(resume=decision), _config(db, user, email_id, CallbackHandler(), svc))
    row = _sync_index(db, user, email_id)
    if row.trace_id:
        lf = get_client()
        lf.create_score(trace_id=row.trace_id, name="human_decision", value=action,
                        data_type="CATEGORICAL", comment=row.category)
        lf.flush()
    return serialize(row)
