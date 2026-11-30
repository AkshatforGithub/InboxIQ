from langchain_core.runnables import RunnableConfig
from state import EmailState
from gmail_client import send_reply as gmail_send


def send_reply(state: EmailState, config: RunnableConfig) -> dict:
    """Auto-reply: send the draft without human review.

    A double send is worse than a duplicate draft, so the caller supplies claim_send(),
    an atomic DB claim. If the claim fails, someone already sent (or is sending) this reply.
    """
    conf = config["configurable"]
    if not conf["claim_send"](state["email_id"]):
        return {}
    svc = conf.get("gmail")
    if svc is None or not state.get("gmail_thread_id"):
        return {"status": "sent", "final_draft": state["draft"], "sent_message_id": ""}
    msg_id = gmail_send(svc, state)
    return {"status": "sent", "final_draft": state["draft"], "sent_message_id": msg_id}
