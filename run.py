import json
from dotenv import load_dotenv

load_dotenv()

from langfuse import get_client
from langfuse.langchain import CallbackHandler
from graph import build_graph

langfuse = get_client()
if not langfuse.auth_check():
    raise SystemExit("Langfuse auth failed: check the keys and host in .env")

app = build_graph()
emails = json.load(open("emails.json"))

SESSION_ID = "inbox-demo"   # later: one per inbox or client
CLIENT_TAG = "client:demo"

for e in emails:
    handler = CallbackHandler()
    out = app.invoke(
        e,
        config={
            "callbacks": [handler],
            "run_name": "email-triage",
            "metadata": {
                "langfuse_session_id": SESSION_ID,
                "langfuse_tags": [CLIENT_TAG, "stage-2"],
                "email_id": e["email_id"],
            },
        },
    )
    print("=" * 70)
    print(f"{out['email_id']} | {out['subject']}")
    print(f"category: {out['category']}  ({out['reason']})")
    print(f"draft:\n{out['draft'] or '(no action)'}")

langfuse.flush()
