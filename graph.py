from langchain_core.runnables import RunnableConfig
from langgraph.graph import StateGraph, START, END
from state import EmailState
from nodes import classify, draft_support, draft_invoice, draft_lead, no_action
from approval import approval
from save_draft import save_draft
from send_reply import send_reply


def route(state: EmailState) -> str:
    cat = state["category"]
    return cat if cat in ("support", "invoice", "lead") else "no_action"


def after_draft(state: EmailState, config: RunnableConfig) -> str:
    """Per-user settings arrive via config, so they never land in checkpoints."""
    conf = config.get("configurable", {})
    if conf.get("auto_reply") and state["category"] in conf.get("auto_categories", ()):
        return "send_reply"
    return "approval"


def after_approval(state: EmailState) -> str:
    return "save_draft" if state["status"] in ("approved", "edited") else "done"


def build_graph(checkpointer=None):
    g = StateGraph(EmailState)
    g.add_node("classify", classify)
    g.add_node("support", draft_support)
    g.add_node("invoice", draft_invoice)
    g.add_node("lead", draft_lead)
    g.add_node("no_action", no_action)
    g.add_node("approval", approval)
    g.add_node("save_draft", save_draft)
    g.add_node("send_reply", send_reply)

    g.add_edge(START, "classify")
    g.add_conditional_edges(
        "classify", route,
        {"support": "support", "invoice": "invoice", "lead": "lead", "no_action": "no_action"},
    )
    for n in ("support", "invoice", "lead"):
        g.add_conditional_edges(n, after_draft, {"send_reply": "send_reply", "approval": "approval"})
    g.add_conditional_edges("approval", after_approval, {"save_draft": "save_draft", "done": END})
    g.add_edge("save_draft", END)
    g.add_edge("send_reply", END)
    g.add_edge("no_action", END)
    return g.compile(checkpointer=checkpointer)
