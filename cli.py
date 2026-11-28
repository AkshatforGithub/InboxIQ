import os, sys, json, sqlite3
from dotenv import load_dotenv

load_dotenv()

from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.types import Command
from langfuse import get_client
from langfuse.langchain import CallbackHandler
from graph import build_graph
import gmail_client

CLIENT = os.getenv("CLIENT_NAME", "demo")
conn = sqlite3.connect("triage.db", check_same_thread=False)
saver = SqliteSaver(conn)
saver.setup()
conn.execute("create table if not exists trace_map (email_id text primary key, trace_id text)")
conn.commit()
app = build_graph(saver)
emails = {e["email_id"]: e for e in json.load(open("emails.json"))}
lf = get_client()


def tid(eid):
    return {"configurable": {"thread_id": eid}}


def cfg(eid, handler):
    return {
        "configurable": {"thread_id": eid},
        "callbacks": [handler],
        "run_name": "email-triage",
        "metadata": {
            "langfuse_session_id": "inbox-" + CLIENT,
            "langfuse_tags": ["client:" + CLIENT, "stage-5"],
            "email_id": eid,
        },
    }


def thread_ids():
    return [r[0] for r in conn.execute("select distinct thread_id from checkpoints")]


def source():
    if "--gmail" in sys.argv:
        return {e["email_id"]: e for e in gmail_client.fetch_unread(10)}
    return emails


def ingest():
    for eid, e in source().items():
        if app.get_state(tid(eid)).values:
            continue  # already processed: never run the same email twice
        handler = CallbackHandler()
        app.invoke(e, cfg(eid, handler))
        trace_id = getattr(handler, "last_trace_id", None)
        if trace_id:
            conn.execute("insert or replace into trace_map values (?, ?)", (eid, trace_id))
            conn.commit()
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
        print(f"{eid:17} {label:17} {s.values.get('category', '-'):8} {s.values.get('subject', '')}")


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
        choice = input("\n[a]pprove  [e]dit  [r]eject  [s]kip > ").strip().lower()
        action = {"a": "approve", "e": "edit", "r": "reject"}.get(choice)
        if not action:
            continue
        decision = {"action": action}
        if action == "edit":
            decision["draft"] = input("new draft (one line) > ")
        app.invoke(Command(resume=decision), cfg(eid, CallbackHandler()))
        row = conn.execute("select trace_id from trace_map where email_id=?", (eid,)).fetchone()
        if row:
            lf.create_score(trace_id=row[0], name="human_decision", value=action,
                            data_type="CATEGORICAL", comment=v["category"])
        print("->", action)


cmds = {"ingest": ingest, "status": status, "review": review}
cmd = sys.argv[1] if len(sys.argv) > 1 else "status"
cmds[cmd]()
lf.flush()
