from typing import Literal
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session
from api import config
from api.db import get_db
from api.models import User
from api.routes.auth import me_payload
from api.session import current_user
import triage_service as ts

router = APIRouter(prefix="/api")


def payload(db: Session, user: User) -> dict:
    s = ts.get_settings(db, user)
    return {"poll_enabled": s.poll_enabled, "poll_minutes": config.POLL_MINUTES,
            "inbox_days": ts.INBOX_DAYS, "inbox_max": ts.INBOX_MAX}


@router.get("/me")
def me(user: User = Depends(current_user)):
    return me_payload(user)


@router.get("/settings")
def get(user: User = Depends(current_user), db: Session = Depends(get_db)):
    return payload(db, user)


class SettingsIn(BaseModel):
    poll_enabled: bool | None = None


@router.put("/settings")
def put(body: SettingsIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    s = ts.get_settings(db, user)
    if body.poll_enabled is not None:
        s.poll_enabled = body.poll_enabled
    db.commit()
    return payload(db, user)


@router.get("/monitors")
def monitors(user: User = Depends(current_user), db: Session = Depends(get_db)):
    return {"items": ts.list_monitors(db, user)}


class MonitorIn(BaseModel):
    mode: Literal["draft", "send"]


@router.put("/monitors/{gmail_thread_id}")
def set_monitor(gmail_thread_id: str, body: MonitorIn, user: User = Depends(current_user),
                db: Session = Depends(get_db)):
    if body.mode == "send" and not me_payload(user)["can_send"]:
        raise HTTPException(409, "needs_reconnect")
    try:
        ts.set_monitor(db, user, gmail_thread_id, body.mode)
    except LookupError:
        raise HTTPException(404)  # only conversations already in this user's inbox
    return {"items": ts.list_monitors(db, user)}


@router.delete("/monitors/{gmail_thread_id}")
def remove_monitor(gmail_thread_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    ts.remove_monitor(db, user, gmail_thread_id)
    return {"items": ts.list_monitors(db, user)}
