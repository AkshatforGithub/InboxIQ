from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session
from api import config
from api.db import get_db
from api.models import User
from api.routes.auth import me_payload
from api.session import current_user
from triage_service import get_settings

router = APIRouter(prefix="/api")


def payload(db: Session, user: User) -> dict:
    s = get_settings(db, user)
    return {
        "poll_enabled": s.poll_enabled,
        "auto_reply_enabled": s.auto_reply_enabled,
        "auto_reply_categories": list(s.auto_reply_categories or []),
        "available_categories": list(config.DRAFT_CATEGORIES),
        "poll_minutes": config.POLL_MINUTES,
    }


@router.get("/me")
def me(user: User = Depends(current_user)):
    return me_payload(user)


@router.get("/settings")
def get(user: User = Depends(current_user), db: Session = Depends(get_db)):
    return payload(db, user)


class SettingsIn(BaseModel):
    poll_enabled: bool | None = None
    auto_reply_enabled: bool | None = None
    auto_reply_categories: list[str] | None = None


@router.put("/settings")
def put(body: SettingsIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    s = get_settings(db, user)
    if body.auto_reply_categories is not None:
        bad = set(body.auto_reply_categories) - set(config.DRAFT_CATEGORIES)
        if bad:
            raise HTTPException(422, f"unknown categories: {sorted(bad)}")
        s.auto_reply_categories = sorted(set(body.auto_reply_categories))
    if body.auto_reply_enabled:
        if not me_payload(user)["can_send"]:
            raise HTTPException(409, "needs_reconnect")
    if body.auto_reply_enabled is not None:
        s.auto_reply_enabled = body.auto_reply_enabled
    if body.poll_enabled is not None:
        s.poll_enabled = body.poll_enabled
    db.commit()
    return payload(db, user)
