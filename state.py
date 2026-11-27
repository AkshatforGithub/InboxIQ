from typing import TypedDict, Literal

Category = Literal["support", "invoice", "lead", "spam", "other"]


class EmailState(TypedDict, total=False):
    email_id: str
    sender: str
    subject: str
    body: str
    category: str
    reason: str
    draft: str
    status: str
    final_draft: str
