import os
from dotenv import load_dotenv
from pydantic import BaseModel
from langchain_groq import ChatGroq
from state import Category, EmailState
from prompts import get_prompt_text

load_dotenv()
LLM_TIMEOUT = float(os.getenv("GROQ_TIMEOUT_SECONDS", "30"))


def _chat(model: str) -> ChatGroq:
    return ChatGroq(model=model, temperature=0, request_timeout=LLM_TIMEOUT, max_retries=1)


# Drafting model, with a smaller fallback if it errors, times out or is rate limited
# (Groq limits are per model, so the fallback usually still has budget).
primary_llm = _chat(os.getenv("GROQ_MODEL", "openai/gpt-oss-120b"))
fallback_llm = _chat(os.getenv("GROQ_FALLBACK_MODEL", "openai/gpt-oss-20b"))
llm = primary_llm.with_fallbacks([fallback_llm])


class Classification(BaseModel):
    category: Category
    reason: str


# Sorting into five categories doesn't need the big model. A separate model also gets its own
# Groq rate limit (limits are per model), so classifying doesn't eat the drafting budget.
classify_llm = _chat(os.getenv("GROQ_CLASSIFY_MODEL", "openai/gpt-oss-20b"))
classifier = classify_llm.with_structured_output(Classification)
CLASSIFY_CHARS = 1500  # the start of an email is enough to sort it; drafts still see the full body

CLASSIFY_PROMPT = (
    "You triage emails for a small business. Classify into exactly one category: "
    "support (customer has a problem or question about a product/service), "
    "invoice (bill, payment, receipt, or payment reminder), "
    "lead (a prospect asking about pricing, a quote, or working together), "
    "spam (unsolicited promotion or phishing), "
    "other (anything else). Rules: if a customer reports a billing problem or asks for a correction or refund (for example being charged twice), classify as support, not invoice. Invoice is only for bills or payment reminders sent to us. A payment confirmation or receipt that needs no reply is other. Give a one-sentence reason."
)


def email_text(state: EmailState) -> str:
    return f"From: {state['sender']}\nSubject: {state['subject']}\n\n{state['body']}"


def classify(state: EmailState, config=None) -> dict:
    short = {**state, "body": state["body"][:CLASSIFY_CHARS]}
    result = classifier.invoke([("system", get_prompt_text("classify", CLASSIFY_PROMPT)), ("human", email_text(short))],
                               config=config)
    return {"category": result.category, "reason": result.reason}


def clean_draft(text: str) -> str:
    """The model sometimes writes 'Subject: Re: ...' first; the reply's subject is set by
    gmail_client, so that line would only end up in the body."""
    text = text.strip()
    first, _, rest = text.partition("\n")
    if first.lower().startswith("subject:"):
        text = rest.lstrip()
    return text


def make_drafter(name: str, instruction: str):
    def node(state: EmailState) -> dict:
        msg = llm.invoke([("system", get_prompt_text(name, instruction)), ("human", email_text(state))])
        return {"draft": clean_draft(msg.content)}
    return node


draft_support = make_drafter("draft_support",
    "Draft a short, polite support reply. Acknowledge the problem, say we are "
    "looking into it, and ask for any missing details. Do not promise refunds or deadlines. "
    "Sign off as 'Support Team'."
)
draft_invoice = make_drafter("draft_invoice",
    "Draft a brief reply about this invoice or payment email. Confirm receipt and say "
    "it has been forwarded to accounts. Do not confirm any payment was made. "
    "Sign off as 'Accounts Team'."
)
draft_lead = make_drafter("draft_lead",
    "Draft a warm, short reply to this prospect. Thank them, ask one or two "
    "qualifying questions (needs, timeline), and offer a short call. Do not quote prices. "
    "Sign off as 'Sales Team'."
)

draft_general = make_drafter("draft_general",
    "Draft a short, polite reply to this email on the recipient's behalf. Answer only what "
    "is asked, keep the sender's tone, and do not invent facts, prices, dates or commitments; "
    "where details are missing, say you will follow up. Sign off with 'Best regards'."
)


REVISE_PROMPT = (
    "You revise a draft email reply. Apply the user's requested changes to the current draft and "
    "keep everything else as it is unless the change needs it. Do not invent facts, prices, dates "
    "or commitments. Return only the revised reply text, with no subject line or commentary."
)


def revise_draft(state: EmailState, draft: str, instruction: str, config=None) -> str:
    """Rewrite a pending draft from the user's instructions. Runs outside the graph, so a failed
    call leaves the pending draft untouched."""
    human = (f"{email_text(state)}\n\n--- Current draft ---\n{draft}"
             f"\n\n--- Requested changes ---\n{instruction}")
    msg = llm.invoke([("system", get_prompt_text("revise_draft", REVISE_PROMPT)), ("human", human)],
                     config=config)
    return clean_draft(msg.content)


def no_action(state: EmailState) -> dict:
    return {"draft": "", "status": "skipped"}
