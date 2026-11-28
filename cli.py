import sys, json, sqlite3
from dotenv import load_dotenv

load_dotenv()

from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.types import Command
from langfuse import get_client
from langfuse.langchain import CallbackHandler
from graph import build_graph
import gmail_client

conn = sqlite3.connect("triage.db", check_same_thread=False)
app = build_graph(SqliteSaver(conn))
emails = {e["email_id"]: e for e in json.load(open("emails.json"))}


def thread_ids():
    return [r[0] for r in conn.execute("select distinct thread_id from checkpoints")]


def source():
    if "--gmail" in sys.argv:
        return {e["email_id"]: e for e in gmail_client.fetch_unread(10)}
    return emails


def tid(eid):
    return {"configurable": {"thread_id": eid}}


def cfg(eid):
    return {
        "configurable": {"thread_id": eid},
        "callbacks": [CallbackHandler()],
        "run_name": "email-triage",
        "metadata": {
            "langfuse_session_id": "inbox-demo",
            "langfuse_tags": ["client:demo", "stage-3"],
            "email_id": eid,
        },
    }


def ingest():
    for eid, e in source().items():
        if app.get_state(tid(eid)).values:
            continue  # already processed: never run the same email twice
        app.invoke(e, cfg(eid))
        print("processed", eid)


def status():
    for eid in thread_ids():
        s = app.get_state(tid(eid))
        if not s.values:
            label = "new"
        elif s.next:
            label = "PENDING APPROVAL"
        else:
            label = s.values.get("status", "done")
        print(f"{eid:4} {label:17} {s.values.get('category', '-'):8} {s.values.get('subject', '')}")


def review():
    for eid in thread_ids():
        s = app.get_state(tid(eid))
        if not s.next:
            continue
        v = s.values
        print("=" * 70)
        print(f"{eid} | {v['subject']} | {v['category']}\n")
        print(v["body"][:400], "\n---")
        print(v["draft"])
        choice = input("\n[a]approve  [e]edit  [r]reject  [s]skip > ").strip().lower()
        action = {"a": "approve", "e": "edit", "r": "reject"}.get(choice)
        if not action:
            continue
        decision = {"action": action}
        if action == "edit":
            decision["draft"] = input("new draft (one line) > ")
        app.invoke(Command(resume=decision), cfg(eid))
        print("->", action)


cmds = {"ingest": ingest, "status": status, "review": review}
cmd = sys.argv[1] if len(sys.argv) > 1 else "status"
cmds[cmd]()
get_client().flush()
