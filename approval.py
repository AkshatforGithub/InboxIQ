from langgraph.types import interrupt
from state import EmailState


def approval(state: EmailState) -> dict:
    # Nothing with side effects may happen before this line: on resume,
    # this node restarts from the top.
    decision = interrupt({
        "email_id": state["email_id"],
        "category": state["category"],
        "draft": state["draft"],
    })
    action = decision["action"]
    if action == "approve":
        return {"status": "approved", "final_draft": state["draft"]}
    if action == "revise":  # new draft already written by the caller; ask again
        return {"status": "revised", "draft": decision["draft"],
                "revisions": state.get("revisions", 0) + 1}
    if action == "edit":
        return {"status": "edited", "final_draft": decision["draft"]}
    return {"status": "rejected", "final_draft": ""}
