from langchain_core.runnables import RunnableConfig
from state import EmailState
from gmail_client import create_draft


def save_draft(state: EmailState, config: RunnableConfig) -> dict:
    svc = config["configurable"].get("gmail")
    if svc is None or not state.get("gmail_thread_id"):
        return {"draft_id": ""}  # sample email (emails.json) or no Gmail: nothing to save
    return {"draft_id": create_draft(svc, state)}
