"""Gmail access for one user. The caller builds the service from that user's credentials.

Reads (read and unread mail) use gmail.readonly; drafts and sends use gmail.compose. send_reply is only called by
the auto-reply node, for users who turned auto-reply on.
"""
import base64
from datetime import datetime, timezone
from html import unescape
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


def _list_ids(svc, query, max_results):
    ids, token = [], None
    while len(ids) < max_results:
        resp = svc.users().messages().list(userId="me", q=query, pageToken=token,
                                           maxResults=min(100, max_results - len(ids))).execute()
        ids += [m["id"] for m in resp.get("messages", [])]
        token = resp.get("nextPageToken")
        if not token:
            break
    return ids


def recent_ids(svc, days=7, max_results=50):
    """Ids of recent inbox mail, read and unread, newest first, plus which of them are unread."""
    window = f"in:inbox newer_than:{days}d"
    ids = _list_ids(svc, window, max_results)
    unread = set(_list_ids(svc, window + " is:unread", max_results))
    return ids, unread


NOREPLY = ("noreply", "no-reply", "donotreply", "do-not-reply", "notifications@", "notification@", "mailer-daemon")


def _automated(h):
    """Newsletters, notifications, mailing lists and auto-responders.

    These are never answered automatically, and are labelled without an LLM call.
    """
    auto = h.get("auto-submitted", "no").lower()
    prec = h.get("precedence", "").lower()
    sender = parseaddr(h.get("from", ""))[1].lower()
    return (auto != "no" or prec in ("bulk", "list", "junk", "auto_reply")
            or "list-id" in h or "list-unsubscribe" in h
            or any(m in sender for m in NOREPLY))


def get_message(svc, msg_id):
    msg = svc.users().messages().get(userId="me", id=msg_id, format="full").execute()
    h = {x["name"].lower(): x["value"] for x in msg["payload"]["headers"]}
    return {
        "email_id": msg["id"],
        "sender": h.get("from", ""),
        "subject": h.get("subject", ""),
        "body": (_body(msg["payload"]) or msg.get("snippet", ""))[:4000],
        "snippet": unescape(msg.get("snippet", "")),
        "gmail_thread_id": msg["threadId"],
        "message_id": h.get("message-id", ""),
        "received_at": datetime.fromtimestamp(int(msg["internalDate"]) / 1000, tz=timezone.utc),
        "is_unread": "UNREAD" in msg.get("labelIds", []),
        "automated": _automated(h),
    }


def _reply_message(state, text, auto=False):
    msg = EmailMessage()
    if auto:
        msg["Auto-Submitted"] = "auto-replied"  # RFC 3834: tells other systems not to answer back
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
    body = _reply_message(state, state["draft"], auto=True)
    return svc.users().messages().send(userId="me", body=body).execute()["id"]
