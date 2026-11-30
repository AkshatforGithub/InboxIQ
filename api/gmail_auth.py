"""Per-user Gmail credentials: encrypted at rest, refreshed on demand."""
from cryptography.fernet import Fernet
from google.auth.exceptions import RefreshError
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from sqlalchemy.orm import Session
from api import config
from api.models import GmailCredentials, User
import gmail_client


class ReconnectNeeded(Exception):
    pass


def _fernet() -> Fernet:
    if not config.TOKEN_ENC_KEY:
        raise RuntimeError("TOKEN_ENC_KEY is not set (see .env.example)")
    return Fernet(config.TOKEN_ENC_KEY.encode())


def encrypt(token: str) -> str:
    return _fernet().encrypt(token.encode()).decode()


def decrypt(token_enc: str) -> str:
    return _fernet().decrypt(token_enc.encode()).decode()


def store_credentials(db: Session, user: User, refresh_token: str, scopes: list[str]):
    row = db.get(GmailCredentials, user.id)
    if row is None:
        row = GmailCredentials(user_id=user.id)
        db.add(row)
    row.refresh_token_enc = encrypt(refresh_token)
    row.scopes = sorted(set(scopes))
    row.needs_reconnect = False


def has_scope(user: User, scope: str) -> bool:
    return bool(user.credentials and scope in (user.credentials.scopes or []))


def service_for_user(db: Session, user: User):
    """Gmail service for this user, or None for a user without Gmail (dev user)."""
    row = user.credentials
    if row is None:
        return None
    if row.needs_reconnect:
        raise ReconnectNeeded(user.email)
    creds = Credentials(
        token=None,
        refresh_token=decrypt(row.refresh_token_enc),
        token_uri="https://oauth2.googleapis.com/token",
        client_id=config.GOOGLE_CLIENT_ID,
        client_secret=config.GOOGLE_CLIENT_SECRET,
        scopes=row.scopes,
    )
    try:
        creds.refresh(Request())
    except RefreshError as e:
        # Revoked, expired (Testing mode: 7 days) or password changed.
        row.needs_reconnect = True
        db.commit()
        raise ReconnectNeeded(user.email) from e
    if creds.refresh_token and creds.refresh_token != decrypt(row.refresh_token_enc):
        row.refresh_token_enc = encrypt(creds.refresh_token)
        db.commit()
    return gmail_client.service_for(creds)
