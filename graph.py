from langgraph.graph import StateGraph, START, END
from state import EmailState
from nodes import classify, draft_support, draft_invoice, draft_lead, no_action


def route(state: EmailState) -> str:
    cat = state["category"]
    return cat if cat in ("support", "invoice", "lead") else "no_action"


def build_graph():
    g = StateGraph(EmailState)
    g.add_node("classify", classify)
    g.add_node("support", draft_support)
    g.add_node("invoice", draft_invoice)
    g.add_node("lead", draft_lead)
    g.add_node("no_action", no_action)

    g.add_edge(START, "classify")
    g.add_conditional_edges(
        "classify", route,
        {"support": "support", "invoice": "invoice", "lead": "lead", "no_action": "no_action"},
    )
    for n in ("support", "invoice", "lead", "no_action"):
        g.add_edge(n, END)
    return g.compile()
