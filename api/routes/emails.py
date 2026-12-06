import logging
import threading
import time
from typing import Literal
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Response
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session
from api.db import get_db, session_scope
from api.gmail_auth import ReconnectNeeded
from api.models import User
from api.session import current_user
import triage_service as ts

router = APIRouter(prefix="/api")
log = logging.getLogger("api")
_running: set[int] = set()
_lock = threading.Lock()


def run_ingest(user_id: int):
    """Background ingest; at most one run per user per process."""
    with _lock:
        if user_id in _running:
            return
        _running.add(user_id)
    try:
        with session_scope() as db:
            ts.sync_inbox(db, db.get(User, user_id))
    except ReconnectNeeded:
        pass
    except Exception:
        log.exception("ingest failed for user %s", user_id)
    finally:
        with _lock:
            _running.discard(user_id)


@router.get("/emails")
def emails(tab: Literal["inbox", "pending", "sent", "history"] = "inbox",
           user: User = Depends(current_user), db: Session = Depends(get_db)):
    items = ts.list_emails(db, user, tab)
    counts = ts.counts(db, user)
    busy = user.id in _running or any(e["status"] in ("classifying", "drafting") for e in items)
    return {"items": items, "counts": counts, "checking": user.id in _running, "busy": busy}


@router.get("/emails/{email_id}")
def email(email_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    data = ts.get_email(db, user, email_id)
    if data is None:
        raise HTTPException(404)
    return data


class Decision(BaseModel):
    action: Literal["approve", "edit", "reject"]
    draft: str | None = None


@router.post("/emails/{email_id}/decision")
def decide(email_id: str, body: Decision, user: User = Depends(current_user), db: Session = Depends(get_db)):
    if body.action == "edit" and not (body.draft or "").strip():
        raise HTTPException(422, "edited draft is empty")
    try:
        data = ts.decide(db, user, email_id, body.action, body.draft)
    except ValueError as e:
        raise HTTPException(409, str(e))
    except ReconnectNeeded:
        raise HTTPException(409, "needs_reconnect")
    if data is None:
        raise HTTPException(404)
    return data


REVISE_COOLDOWN = 15  # seconds between rewrite requests, per user
_last_revise: dict[int, float] = {}


class Revision(BaseModel):
    instruction: str = Field(min_length=1, max_length=1000)
    draft: str | None = Field(default=None, max_length=20000)  # unsaved edits to rewrite from


@router.post("/emails/{email_id}/revise")
def revise(email_id: str, body: Revision, response: Response, user: User = Depends(current_user),
           db: Session = Depends(get_db)):
    """Ask the model to rewrite a pending draft. Rate limited so one user can't flood the LLM."""
    if not body.instruction.strip():
        raise HTTPException(422, "instruction is empty")
    with _lock:
        wait = REVISE_COOLDOWN - (time.monotonic() - _last_revise.get(user.id, 0))
        if wait > 0:
            raise HTTPException(429, "cooldown", headers={"Retry-After": str(int(wait) + 1)})
        _last_revise[user.id] = time.monotonic()
    try:
        data = ts.revise(db, user, email_id, body.instruction.strip(), body.draft)
    except ts.RevisionLimit:
        raise HTTPException(409, "revision_limit")
    except ValueError as e:
        raise HTTPException(409, str(e))
    except Exception:
        log.exception("revise failed user=%s email=%s", user.id, email_id)
        raise HTTPException(503, "revise_failed")
    if data is None:
        raise HTTPException(404)
    response.headers["Retry-After"] = str(REVISE_COOLDOWN)
    return data


class DraftRequest(BaseModel):
    email_ids: list[str] = Field(min_length=1, max_length=50)


@router.post("/emails/draft", status_code=202)
def draft(body: DraftRequest, tasks: BackgroundTasks, user: User = Depends(current_user),
          db: Session = Depends(get_db)):
    """Write drafts for the emails the user picked in the Inbox view."""
    if user.credentials and user.credentials.needs_reconnect:
        raise HTTPException(409, "needs_reconnect")
    claimed = ts.mark_drafting(db, user, body.email_ids)
    if claimed:
        tasks.add_task(ts.draft_emails, user.id, claimed)
    return {"drafting": claimed}


@router.post("/ingest/now", status_code=202)
def ingest_now(tasks: BackgroundTasks, user: User = Depends(current_user)):
    if user.credentials and user.credentials.needs_reconnect:
        raise HTTPException(409, "needs_reconnect")
    tasks.add_task(run_ingest, user.id)
    return {"started": True}
