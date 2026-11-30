"""Signed-cookie sessions and the current-user dependency."""
from fastapi import Depends, HTTPException, Request, Response
from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer
from sqlalchemy.orm import Session
from api import config
from api.db import get_db
from api.models import User

COOKIE = "iq_session"
MAX_AGE = 30 * 24 * 3600
SECURE = config.FRONTEND_URL.startswith("https://")


def _signer(salt: str) -> URLSafeTimedSerializer:
    if not config.SESSION_SECRET:
        raise RuntimeError("SESSION_SECRET is not set (see .env.example)")
    return URLSafeTimedSerializer(config.SESSION_SECRET, salt=salt)


def sign(data, salt: str) -> str:
    return _signer(salt).dumps(data)


def unsign(value: str | None, salt: str, max_age: int):
    if not value:
        return None
    try:
        return _signer(salt).loads(value, max_age=max_age)
    except (BadSignature, SignatureExpired):
        return None


def set_cookie(resp: Response, name: str, value: str, max_age: int):
    resp.set_cookie(name, value, max_age=max_age, httponly=True, samesite="lax", secure=SECURE, path="/")


def login(resp: Response, user: User):
    set_cookie(resp, COOKIE, sign({"uid": user.id}, "session"), MAX_AGE)


def logout(resp: Response):
    resp.delete_cookie(COOKIE, path="/")


def current_user(request: Request, db: Session = Depends(get_db)) -> User:
    data = unsign(request.cookies.get(COOKIE), "session", MAX_AGE)
    user = db.get(User, data["uid"]) if data else None
    if user is None:
        raise HTTPException(401, "not signed in")
    return user
