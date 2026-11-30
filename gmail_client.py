"""Gmail access for one user. The caller builds the service from that user's credentials.

Reads use gmail.readonly; drafts and sends use gmail.compose. send_reply is only called by
the auto-reply node, for users who turned auto-reply on.
"""
import base64
from email.message import EmailMessage
from email.utils import parseaddr
from googleapiclient.discovery import build


def service_for(creds):
    return build("gmail", "v1", credentials=creds, cache_discovery=False)


def _body(payload):
    data = payload.get("body", {}).get("data")
    if payload.get("mimeType") == "text/plain" and data:
        return base64.urlsafe_b64decode(data).decode("utf-8", "ignore")
    for part in payload.get("parts", []):
        text = _body(part)
        if text:
            return text
    return ""


def fetch_unread(svc, max_results=10, query="is:unread in:inbox newer_than:2d"):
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


def _reply_message(state, text):
    msg = EmailMessage()
    msg["To"] = parseaddr(state["sender"])[1]
    subj = state["subject"]
    msg["Subject"] = subj if subj.lower().startswith("re:") else "Re: " + subj
    if state.get("message_id"):
        msg["In-Reply-To"] = state["message_id"]
        msg["References"] = state["message_id"]
    msg.set_content(text)
    raw = base64.urlsafe_b64encode(msg.as_bytes()).decode()
    return {"raw": raw, "threadId": state["gmail_thread_id"]}


def create_draft(svc, state):
    body = {"message": _reply_message(state, state["final_draft"])}
    return svc.users().drafts().create(userId="me", body=body).execute()["id"]


def send_reply(svc, state):
    body = _reply_message(state, state["draft"])
    return svc.users().messages().send(userId="me", body=body).execute()["id"]
