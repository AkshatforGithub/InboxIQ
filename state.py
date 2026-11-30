from typing import TypedDict, Literal

Category = Literal["support", "invoice", "lead", "spam", "other"]


class EmailState(TypedDict, total=False):
    email_id: str
    sender: str
    subject: str
    body: str
    gmail_thread_id: str
    message_id: str
    category: str
    reason: str
    draft: str
    status: str
    final_draft: str
    draft_id: str
    sent_message_id: str
    requested: bool  # user asked for a reply (selected it, or monitors the thread)
