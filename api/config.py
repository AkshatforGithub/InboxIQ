import os
from dotenv import load_dotenv

load_dotenv()

# Values pasted into hosting dashboards often carry a trailing newline or space; strip them all.
for _k, _v in list(os.environ.items()):
    if _v != _v.strip():
        os.environ[_k] = _v.strip()

DATABASE_URL = os.getenv("DATABASE_URL", "postgresql+psycopg://inboxiq:inboxiq@localhost:5433/inboxiq")
# Hosted providers (Neon, Render) hand out postgres:// or postgresql:// URLs; use the psycopg 3 driver.
for _prefix in ("postgres://", "postgresql://"):
    if DATABASE_URL.startswith(_prefix):
        DATABASE_URL = "postgresql+psycopg://" + DATABASE_URL[len(_prefix):]
GOOGLE_CLIENT_ID = os.getenv("GOOGLE_CLIENT_ID", "")
GOOGLE_CLIENT_SECRET = os.getenv("GOOGLE_CLIENT_SECRET", "")
OAUTH_REDIRECT_URL = os.getenv("OAUTH_REDIRECT_URL", "http://localhost:5173/auth/google/callback")
FRONTEND_URL = os.getenv("FRONTEND_URL", "http://localhost:5173").rstrip("/")
SESSION_SECRET = os.getenv("SESSION_SECRET", "")
TOKEN_ENC_KEY = os.getenv("TOKEN_ENC_KEY", "")
POLL_MINUTES = int(os.getenv("POLL_MINUTES", "5"))
BETA_USER_LIMIT = int(os.getenv("BETA_USER_LIMIT", "100"))
DEV_LOGIN = os.getenv("DEV_LOGIN", "0") == "1"
CRON_SECRET = os.getenv("CRON_SECRET", "")  # protects POST /internal/poll

GMAIL_READ = "https://www.googleapis.com/auth/gmail.readonly"
GMAIL_COMPOSE = "https://www.googleapis.com/auth/gmail.compose"
BASE_SCOPES = ["openid", "https://www.googleapis.com/auth/userinfo.email",
               "https://www.googleapis.com/auth/userinfo.profile", GMAIL_READ, GMAIL_COMPOSE]


if OAUTH_REDIRECT_URL.startswith("http://localhost"):
    os.environ.setdefault("OAUTHLIB_INSECURE_TRANSPORT", "1")  # local dev over http
# Google returns previously granted scopes too (include_granted_scopes), which oauthlib
# would otherwise treat as an error.
os.environ.setdefault("OAUTHLIB_RELAX_TOKEN_SCOPE", "1")
