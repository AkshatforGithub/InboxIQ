from langchain_core.runnables import RunnableConfig
from langgraph.graph import StateGraph, START, END
from state import EmailState
from nodes import classify, draft_support, draft_invoice, draft_lead, draft_general, no_action
from approval import approval
from save_draft import save_draft
from send_reply import send_reply


DRAFTERS = ("support", "invoice", "lead")


def start(state: EmailState) -> str:
    """Emails already classified for the Inbox view skip the classifier."""
    return route(state) if state.get("category") else "classify"


def route(state: EmailState) -> str:
    cat = state["category"]
    if cat in DRAFTERS:
        return cat
    # spam / other: draft only when the user explicitly asked for a reply
    return "general" if state.get("requested") else "no_action"


def after_draft(state: EmailState, config: RunnableConfig) -> str:
    """auto_send comes from the monitored thread's mode via config, never from state."""
    return "send_reply" if config.get("configurable", {}).get("auto_send") else "approval"


def after_approval(state: EmailState) -> str:
    if state["status"] == "revised":
        return "approval"
    return "save_draft" if state["status"] in ("approved", "edited") else "done"


def build_graph(checkpointer=None):
    g = StateGraph(EmailState)
    g.add_node("classify", classify)
    g.add_node("support", draft_support)
    g.add_node("invoice", draft_invoice)
    g.add_node("lead", draft_lead)
    g.add_node("general", draft_general)
    g.add_node("no_action", no_action)
    g.add_node("approval", approval)
    g.add_node("save_draft", save_draft)
    g.add_node("send_reply", send_reply)

    branches = {"support": "support", "invoice": "invoice", "lead": "lead",
                "general": "general", "no_action": "no_action"}
    g.add_conditional_edges(START, start, {**branches, "classify": "classify"})
    g.add_conditional_edges("classify", route, branches)
    for n in ("support", "invoice", "lead", "general"):
        g.add_conditional_edges(n, after_draft, {"send_reply": "send_reply", "approval": "approval"})
    g.add_conditional_edges("approval", after_approval, {"save_draft": "save_draft", "approval": "approval",
                                                     "done": END})
    g.add_edge("save_draft", END)
    g.add_edge("send_reply", END)
    g.add_edge("no_action", END)
    return g.compile(checkpointer=checkpointer)
