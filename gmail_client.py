import base64, os
from functools import lru_cache
from email.message import EmailMessage
from email.utils import parseaddr
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build

SCOPES = [
    "https://www.googleapis.com/auth/gmail.readonly",
    "https://www.googleapis.com/auth/gmail.compose",
]


@lru_cache(maxsize=1)
def service():
    creds = None
    if os.path.exists("token.json"):
        creds = Credentials.from_authorized_user_file("token.json", SCOPES)
    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            creds.refresh(Request())
        else:
            flow = InstalledAppFlow.from_client_secrets_file("credentials.json", SCOPES)
            creds = flow.run_local_server(port=0)
        open("token.json", "w").write(creds.to_json())
    return build("gmail", "v1", credentials=creds)


def _body(payload):
    data = payload.get("body", {}).get("data")
    if payload.get("mimeType") == "text/plain" and data:
        return base64.urlsafe_b64decode(data).decode("utf-8", "ignore")
    for part in payload.get("parts", []):
        text = _body(part)
        if text:
            return text
    return ""


def fetch_unread(max_results=10, query="is:unread in:inbox"):
    svc = service()
    refs = svc.users().messages().list(userId="me", q=query, maxResults=max_results).execute()
    out = []
    for m in refs.get("messages", []):
        msg = svc.users().messages().get(userId="me", id=m["id"], format="full").execute()
        h = {x["name"].lower(): x["value"] for x in msg["payload"]["headers"]}
        out.append({
            "email_id": msg["id"],
            "sender": h.get("from", ""),
            "subject": h.get("subject", ""),
            "body": (_body(msg["payload"]) or msg.get("snippet", ""))[:4000],
            "gmail_thread_id": msg["threadId"],
            "message_id": h.get("message-id", ""),
        })
    return out


def create_draft(state):
    msg = EmailMessage()
    msg["To"] = parseaddr(state["sender"])[1]
    subj = state["subject"]
    msg["Subject"] = subj if subj.lower().startswith("re:") else "Re: " + subj
    if state.get("message_id"):
        msg["In-Reply-To"] = state["message_id"]
        msg["References"] = state["message_id"]
    msg.set_content(state["final_draft"])
    raw = base64.urlsafe_b64encode(msg.as_bytes()).decode()
    body = {"message": {"raw": raw, "threadId": state["gmail_thread_id"]}}
    return service().users().drafts().create(userId="me", body=body).execute()["id"]
