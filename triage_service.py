"""Shared triage logic for the API, the worker and the CLI. Everything is scoped to one user.

Flow:
  sync_inbox      lists recent inbox mail (read and unread), classifies new mail only
                  (one cheap LLM call each, no draft), and runs monitored threads automatically.
  draft_emails    the user picked emails in the Inbox view: run the graph to write drafts.
  decide          approve / edit / reject a pending draft.
  revise          have the model rewrite a pending draft from the user's instructions.
"""
import json
import logging
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from functools import lru_cache
from langfuse import get_client
from langfuse.langchain import CallbackHandler
from langgraph.types import Command
from sqlalchemy import select, text, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session
from api.db import checkpointer, session_scope
from api.gmail_auth import service_for_user
from api.models import EmailIndex, MonitoredThread, Settings, User
from graph import build_graph
from nodes import classify, revise_draft
import gmail_client

log = logging.getLogger("triage")

INBOX_DAYS = 7
INBOX_MAX = 50
WORKERS = 6

TABS = {
    "inbox": ("new", "classifying", "error"),
    "pending": ("pending", "drafting"),
    "sent": ("sent", "sending"),
    "history": ("approved", "edited", "rejected", "skipped"),
}
DRAFTABLE = ("new", "error", "classifying")
MAX_REVISIONS = 5


class RevisionLimit(Exception):
    pass


@lru_cache(maxsize=1)
def graph():
    return build_graph(checkpointer())


@lru_cache(maxsize=1)
def sample_emails() -> list[dict]:
    """Dev user's inbox: emails.json, shaped like gmail_client.get_message output."""
    now = datetime.now(timezone.utc)
    return [{**e, "gmail_thread_id": e["email_id"], "message_id": "", "snippet": e["body"][:140],
             "received_at": now, "is_unread": True, "automated": False}
            for e in json.load(open("emails.json"))]


def thread_id(user: User, email_id: str) -> str:
    return f"{user.id}:{email_id}"


def get_settings(db: Session, user: User) -> Settings:
    s = db.get(Settings, user.id)
    if s is None:
        s = Settings(user_id=user.id, poll_enabled=True)
        db.add(s)
        db.commit()
    return s


def monitors(db: Session, user: User) -> dict[str, str]:
    rows = db.execute(select(MonitoredThread.gmail_thread_id, MonitoredThread.mode)
                      .where(MonitoredThread.user_id == user.id)).all()
    return dict(rows)


def _metadata(user: User, email_id: str) -> dict:
    return {
        "langfuse_session_id": f"user-{user.id}",
        "langfuse_user_id": str(user.id),
        "langfuse_tags": [f"plan:{user.plan}"],
        "email_id": email_id,
    }


def _claim_send(user_id: int):
    def claim(email_id: str) -> bool:
        with session_scope() as db:
            row = db.execute(text(
                "update email_index set status='sending', updated_at=now() "
                "where user_id=:u and email_id=:e and status not in ('sending','sent') returning id"
            ), {"u": user_id, "e": email_id}).first()
        return row is not None
    return claim


def _config(user: User, email_id: str, handler, svc, auto_send=False):
    return {
        "configurable": {
            "thread_id": thread_id(user, email_id),
            "gmail": svc,
            "auto_send": auto_send,
            "claim_send": _claim_send(user.id),
        },
        "callbacks": [handler],
        "run_name": "email-triage",
        "metadata": _metadata(user, email_id),
    }


def _row(db: Session, user: User, email_id: str) -> EmailIndex | None:
    return db.scalar(select(EmailIndex).where(EmailIndex.user_id == user.id, EmailIndex.email_id == email_id))


def _sync_index(db: Session, user: User, email_id: str) -> EmailIndex:
    """Copy the outcome of a graph run from the checkpoint into email_index."""
    s = graph().get_state({"configurable": {"thread_id": thread_id(user, email_id)}})
    row = _row(db, user, email_id)
    v = s.values
    row.category = v.get("category") or row.category
    row.reason = v.get("reason") or row.reason
    row.status = "pending" if s.next else v.get("status", "done")
    row.draft_id = v.get("draft_id") or row.draft_id
    row.sent_message_id = v.get("sent_message_id") or row.sent_message_id
    row.error = None
    db.commit()
    return row


def _initial_state(db: Session, user: User, row: EmailIndex) -> dict:
    body = row.body
    if body is None:  # rows from before the Inbox view kept the body only in the checkpoint
        body = graph().get_state({"configurable": {"thread_id": thread_id(user, row.email_id)}}).values.get("body", "")
    state = {
        "email_id": row.email_id, "sender": row.sender, "subject": row.subject, "body": body or "",
        "gmail_thread_id": row.gmail_thread_id or "", "message_id": row.message_id or "",
        "requested": True,
    }
    if row.category:
        state.update(category=row.category, reason=row.reason or "")
    return state


def _run_graph(user_id: int, email_id: str, auto_send: bool = False) -> None:
    """Write a draft (and send it, if auto_send) for one email. Own DB session: safe in a thread."""
    with session_scope() as db:
        user = db.get(User, user_id)
        row = _row(db, user, email_id)
        try:
            svc = service_for_user(db, user)
            handler = CallbackHandler()
            graph().invoke(_initial_state(db, user, row), _config(user, email_id, handler, svc, auto_send))
            row = _sync_index(db, user, email_id)
            row.trace_id = getattr(handler, "last_trace_id", None) or row.trace_id
            db.commit()
            if row.status == "sent" and row.trace_id:
                get_client().create_score(trace_id=row.trace_id, name="auto_sent", value="sent",
                                          data_type="CATEGORICAL", comment=row.category)
        except Exception as exc:
            db.rollback()
            log.exception("draft failed user=%s email=%s", user_id, email_id)
            db.execute(update(EmailIndex)
                       .where(EmailIndex.user_id == user_id, EmailIndex.email_id == email_id,
                              EmailIndex.status.not_in(("sending", "sent")))
                       .values(status="error", error=str(exc)[:500]))


def _classify(user: User, e: dict) -> dict:
    handler = CallbackHandler()
    out = classify(e, {"callbacks": [handler], "run_name": "classify-inbox", "metadata": _metadata(user, e["email_id"])})
    return {**out, "trace_id": getattr(handler, "last_trace_id", None)}


def sync_inbox(db: Session, user: User) -> int:
    """List recent inbox mail; classify what's new; auto-handle monitored threads. Returns new count."""
    svc = service_for_user(db, user)
    if svc:
        ids, unread = gmail_client.recent_ids(svc, INBOX_DAYS, INBOX_MAX)
        # read/unread changes for mail we already have
        if ids:
            db.execute(update(EmailIndex).where(EmailIndex.user_id == user.id, EmailIndex.email_id.in_(ids))
                       .values(is_unread=EmailIndex.email_id.in_(unread or [""])))
            db.commit()
        known = set(db.scalars(select(EmailIndex.email_id)
                               .where(EmailIndex.user_id == user.id, EmailIndex.email_id.in_(ids or [""]),
                                      EmailIndex.body.is_not(None) | EmailIndex.status.not_in(DRAFTABLE))))
        fresh = [gmail_client.get_message(svc, i) for i in ids if i not in known]
    else:
        known = set(db.scalars(select(EmailIndex.email_id)
                               .where(EmailIndex.user_id == user.id,
                                      EmailIndex.body.is_not(None) | EmailIndex.status.not_in(DRAFTABLE))))
        fresh = [e for e in sample_emails() if e["email_id"] not in known]
    retry = _claim_failed(db, user)  # earlier classification failures (e.g. rate limits)
    if not fresh and not retry:
        return 0

    watched = monitors(db, user)
    me = user.email.lower()

    def auto_mode(e):
        if e["gmail_thread_id"] not in watched or e["automated"] or me in e["sender"].lower():
            return None
        return watched[e["gmail_thread_id"]]

    # Claim rows first: a concurrent poll ("Check now" + scheduler) inserts nothing twice.
    claimed = []
    for e in fresh:
        mode = auto_mode(e)
        values = dict(
            gmail_thread_id=e["gmail_thread_id"], message_id=e["message_id"], subject=e["subject"],
            sender=e["sender"], snippet=e["snippet"], body=e["body"], received_at=e["received_at"],
            is_unread=e["is_unread"], automated=e["automated"],
            status="drafting" if mode else "classifying", error=None,
        )
        stmt = insert(EmailIndex).values(user_id=user.id, email_id=e["email_id"], **values)
        # Insert new mail; refill rows the old pipeline left without a body (and not yet decided).
        stmt = stmt.on_conflict_do_update(
            index_elements=["user_id", "email_id"], set_=values,
            where=EmailIndex.body.is_(None) & EmailIndex.status.in_(DRAFTABLE),
        )
        row = db.execute(stmt.returning(EmailIndex.email_id)).first()
        if row:
            claimed.append((e, mode))
    db.commit()

    to_classify = [e for e, mode in claimed if not mode] + retry
    # Bulk mail (newsletters, notifications, no-reply senders) is labelled from its headers: no LLM call.
    bulk = [e for e in to_classify if e["automated"]]
    for e in bulk:
        db.execute(update(EmailIndex).where(EmailIndex.user_id == user.id, EmailIndex.email_id == e["email_id"])
                   .values(status="new", category="other", reason=BULK_REASON, error=None))
    db.commit()
    to_classify = [e for e in to_classify if not e["automated"]]
    with ThreadPoolExecutor(WORKERS) as pool:
        results = list(pool.map(lambda e: _safe(_classify, user, e), to_classify))
    for e, res in zip(to_classify, results):
        values = ({"status": "error", "error": res["error"]} if "error" in res else
                  {"status": "new", "category": res["category"], "reason": res["reason"], "trace_id": res["trace_id"]})
        db.execute(update(EmailIndex).where(EmailIndex.user_id == user.id, EmailIndex.email_id == e["email_id"])
                   .values(**values))
    db.commit()

    for e, mode in claimed:
        if mode:
            _run_graph(user.id, e["email_id"], auto_send=(mode == "send"))
    get_client().flush()
    return len(claimed) + len(retry)


BULK_REASON = "Newsletter, notification or no-reply sender."


def _claim_failed(db: Session, user: User, limit: int = INBOX_MAX) -> list[dict]:
    """Re-queue emails whose classification failed, so a later check fixes them on its own."""
    rows = db.execute(update(EmailIndex)
                      .where(EmailIndex.id.in_(
                          select(EmailIndex.id).where(EmailIndex.user_id == user.id, EmailIndex.status == "error",
                                                      EmailIndex.category.is_(None), EmailIndex.body.is_not(None))
                          .limit(limit).scalar_subquery()))
                      .values(status="classifying", error=None)
                      .returning(EmailIndex.email_id, EmailIndex.sender, EmailIndex.subject,
                                 EmailIndex.body, EmailIndex.automated)).all()
    db.commit()
    return [dict(r._mapping) for r in rows]


def _safe(fn, *args):
    try:
        return fn(*args)
    except Exception as exc:
        log.exception("%s failed", fn.__name__)
        return {"error": f"{type(exc).__name__}: {exc}"[:500]}


def mark_drafting(db: Session, user: User, email_ids: list[str]) -> list[str]:
    """Claim the selected emails for drafting; returns the ids actually claimed."""
    rows = db.execute(update(EmailIndex)
                      .where(EmailIndex.user_id == user.id, EmailIndex.email_id.in_(email_ids),
                             EmailIndex.status.in_(DRAFTABLE))
                      .values(status="drafting", error=None)
                      .returning(EmailIndex.email_id)).scalars().all()
    db.commit()
    return list(rows)


def draft_emails(user_id: int, email_ids: list[str]) -> None:
    """Write drafts for already-claimed emails, a few at a time. Drafts wait for approval."""
    with ThreadPoolExecutor(min(WORKERS, max(1, len(email_ids)))) as pool:
        list(pool.map(lambda eid: _run_graph(user_id, eid), email_ids))
    get_client().flush()


def serialize(row: EmailIndex, watched: dict[str, str]) -> dict:
    return {
        "email_id": row.email_id, "subject": row.subject, "sender": row.sender,
        "snippet": row.snippet, "category": row.category, "reason": row.reason,
        "status": row.status, "draft_id": row.draft_id, "unread": row.is_unread,
        "gmail_thread_id": row.gmail_thread_id, "monitor": watched.get(row.gmail_thread_id or ""),
        "received_at": (row.received_at or row.created_at).isoformat(),
        "updated_at": row.updated_at.isoformat(),
    }


def list_emails(db: Session, user: User, tab: str) -> list[dict]:
    statuses = TABS.get(tab, TABS["inbox"])
    order = EmailIndex.received_at.desc().nulls_last() if tab == "inbox" else EmailIndex.updated_at.desc()
    rows = db.scalars(select(EmailIndex)
                      .where(EmailIndex.user_id == user.id, EmailIndex.status.in_(statuses))
                      .order_by(order, EmailIndex.id.desc()).limit(200))
    watched = monitors(db, user)
    return [serialize(r, watched) for r in rows]


def counts(db: Session, user: User) -> dict:
    rows = db.execute(text("select status, count(*) from email_index where user_id=:u group by status"),
                      {"u": user.id}).all()
    by = dict(rows)
    return {tab: sum(by.get(s, 0) for s in sts) for tab, sts in TABS.items()}


def get_email(db: Session, user: User, email_id: str) -> dict | None:
    row = _row(db, user, email_id)
    if row is None:
        return None
    v = {}
    # Inbox emails have no graph run yet: don't touch the checkpointer just to show them.
    if row.status not in TABS["inbox"] or row.body is None:
        v = graph().get_state({"configurable": {"thread_id": thread_id(user, email_id)}}).values
    return {**serialize(row, monitors(db, user)), "body": row.body if row.body is not None else v.get("body", ""),
            "draft": v.get("draft", ""), "final_draft": v.get("final_draft", ""), "error": row.error}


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
    graph().invoke(Command(resume=decision), _config(user, email_id, CallbackHandler(), svc))
    row = _sync_index(db, user, email_id)
    if row.trace_id:
        lf = get_client()
        lf.create_score(trace_id=row.trace_id, name="human_decision", value=action,
                        data_type="CATEGORICAL", comment=row.category)
        lf.flush()
    return serialize(row, monitors(db, user))


def revise(db: Session, user: User, email_id: str, instruction: str, draft: str | None = None) -> dict | None:
    """Rewrite the pending draft (or the user's unsaved edit of it); it stays in Pending."""
    row = _row(db, user, email_id)
    if row is None:
        return None
    if row.status != "pending":
        raise ValueError(f"email is {row.status}, not pending")
    v = graph().get_state({"configurable": {"thread_id": thread_id(user, email_id)}}).values
    if v.get("revisions", 0) >= MAX_REVISIONS:
        raise RevisionLimit()
    handler = CallbackHandler()
    cfg = {"callbacks": [handler], "run_name": "revise-draft", "metadata": _metadata(user, email_id)}
    new = revise_draft(v, (draft or "").strip() or v.get("draft", ""), instruction, cfg)
    if not new.strip():
        raise RuntimeError("model returned an empty draft")
    graph().invoke(Command(resume={"action": "revise", "draft": new}), _config(user, email_id, handler, None))
    row = _sync_index(db, user, email_id)
    if row.trace_id:
        get_client().create_score(trace_id=row.trace_id, name="human_decision", value="revise",
                                  data_type="CATEGORICAL", comment=instruction[:200])
    get_client().flush()
    return serialize(row, monitors(db, user))


def set_monitor(db: Session, user: User, gmail_thread_id: str, mode: str) -> None:
    subject = db.scalar(select(EmailIndex.subject)
                        .where(EmailIndex.user_id == user.id, EmailIndex.gmail_thread_id == gmail_thread_id)
                        .order_by(EmailIndex.received_at.desc().nulls_last()).limit(1))
    if subject is None:
        raise LookupError(gmail_thread_id)
    db.execute(insert(MonitoredThread)
               .values(user_id=user.id, gmail_thread_id=gmail_thread_id, mode=mode, subject=subject)
               .on_conflict_do_update(index_elements=["user_id", "gmail_thread_id"], set_={"mode": mode}))
    db.commit()


def remove_monitor(db: Session, user: User, gmail_thread_id: str) -> None:
    db.execute(text("delete from monitored_threads where user_id=:u and gmail_thread_id=:t"),
               {"u": user.id, "t": gmail_thread_id})
    db.commit()


def list_monitors(db: Session, user: User) -> list[dict]:
    rows = db.scalars(select(MonitoredThread).where(MonitoredThread.user_id == user.id)
                      .order_by(MonitoredThread.created_at.desc()))
    return [{"gmail_thread_id": r.gmail_thread_id, "mode": r.mode, "subject": r.subject,
             "created_at": r.created_at.isoformat()} for r in rows]
