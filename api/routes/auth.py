"""Sign in with Google. One consent grants login plus Gmail read and compose.

gmail.compose covers both drafts.create and messages.send (Google has no draft-only scope),
so auto-reply needs no extra grant. The app only ever sends when the user turns auto-reply on.
"""
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import RedirectResponse
from google.auth.transport.requests import Request as GoogleRequest
from google.oauth2 import id_token
from google_auth_oauthlib.flow import Flow
from sqlalchemy import func, select
from sqlalchemy.orm import Session
from api import config, session
from api.db import get_db
from api.gmail_auth import has_scope, store_credentials
from api.models import User, Waitlist
from triage_service import get_settings

router = APIRouter(prefix="/auth")
OAUTH_COOKIE = "iq_oauth"


def _flow(scopes, state=None, code_verifier=None) -> Flow:
    if not (config.GOOGLE_CLIENT_ID and config.GOOGLE_CLIENT_SECRET):
        raise HTTPException(500, "Google OAuth is not configured (GOOGLE_CLIENT_ID / SECRET)")
    client = {"web": {
        "client_id": config.GOOGLE_CLIENT_ID,
        "client_secret": config.GOOGLE_CLIENT_SECRET,
        "auth_uri": "https://accounts.google.com/o/oauth2/auth",
        "token_uri": "https://oauth2.googleapis.com/token",
    }}
    return Flow.from_client_config(client, scopes=scopes, state=state, code_verifier=code_verifier,
                                   redirect_uri=config.OAUTH_REDIRECT_URL)


@router.get("/google/login")
def google_login():
    flow = _flow(list(config.BASE_SCOPES))
    url, state = flow.authorization_url(access_type="offline", prompt="consent",
                                        include_granted_scopes="true")
    resp = RedirectResponse(url)
    session.set_cookie(resp, OAUTH_COOKIE,
                       session.sign({"state": state, "cv": flow.code_verifier}, "oauth"), 600)
    return resp


def _back(path: str) -> RedirectResponse:
    resp = RedirectResponse(config.FRONTEND_URL + path)
    resp.delete_cookie(OAUTH_COOKIE, path="/")
    return resp


@router.get("/google/callback")
def google_callback(request: Request, db: Session = Depends(get_db)):
    if request.query_params.get("error"):
        return _back("/?error=" + request.query_params["error"])
    saved = session.unsign(request.cookies.get(OAUTH_COOKIE), "oauth", 600)
    if not saved or saved["state"] != request.query_params.get("state"):
        return _back("/?error=state")

    flow = _flow(None, state=saved["state"], code_verifier=saved["cv"])
    flow.fetch_token(code=request.query_params.get("code", ""))
    creds = flow.credentials
    info = id_token.verify_oauth2_token(creds.id_token, GoogleRequest(), config.GOOGLE_CLIENT_ID)
    granted = flow.oauth2session.token.get("scope", [])
    granted = granted.split() if isinstance(granted, str) else list(granted)

    if config.GMAIL_READ not in granted or config.GMAIL_COMPOSE not in granted:
        return _back("/?error=scopes")  # user unticked Gmail access on the consent screen

    user = db.scalar(select(User).where(User.google_sub == info["sub"]))
    if user is None:
        if db.scalar(select(func.count()).select_from(User)) >= config.BETA_USER_LIMIT:
            if db.get(Waitlist, info["email"]) is None:
                db.add(Waitlist(email=info["email"]))
                db.commit()
            return _back("/?waitlist=1")
        user = User(google_sub=info["sub"], email=info["email"], name=info.get("name", ""))
        db.add(user)
        db.flush()
    if creds.refresh_token:
        store_credentials(db, user, creds.refresh_token, granted)
    db.commit()
    get_settings(db, user)

    resp = _back("/inbox")
    session.login(resp, user)
    return resp


@router.get("/dev-login")
def dev_login(db: Session = Depends(get_db)):
    """Local only (DEV_LOGIN=1): a user without Gmail whose inbox is emails.json."""
    if not config.DEV_LOGIN:
        raise HTTPException(404)
    user = db.scalar(select(User).where(User.email == "dev@localhost"))
    if user is None:
        user = User(email="dev@localhost", name="Dev User")
        db.add(user)
        db.commit()
    get_settings(db, user)
    resp = _back("/inbox")
    session.login(resp, user)
    return resp


@router.post("/logout")
def logout():
    resp = RedirectResponse(config.FRONTEND_URL + "/", status_code=303)
    session.logout(resp)
    return resp


def me_payload(user: User) -> dict:
    creds = user.credentials
    return {
        "id": user.id, "email": user.email, "name": user.name, "plan": user.plan,
        "gmail_connected": creds is not None,
        "needs_reconnect": bool(creds and creds.needs_reconnect),
        "can_send": creds is None or has_scope(user, config.GMAIL_COMPOSE),
        "dev": creds is None,
    }
