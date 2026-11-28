from state import EmailState
from gmail_client import create_draft


def save_draft(state: EmailState) -> dict:
    if not state.get("gmail_thread_id"):
        return {"draft_id": ""}  # fake email from emails.json, nothing to save
    return {"draft_id": create_draft(state)}
