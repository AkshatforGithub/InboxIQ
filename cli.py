"""Terminal front end over triage_service. Defaults to the local dev user (inbox = emails.json).

python cli.py ingest | status | review
python cli.py draft e1 e3                      # write drafts for chosen inbox emails
python cli.py --user you@gmail.com status     # act as a signed-up user
"""
import argparse
from sqlalchemy import select
from api.db import session_scope
from api.models import User
import triage_service as ts

p = argparse.ArgumentParser()
p.add_argument("cmd", nargs="?", default="status", choices=["ingest", "status", "review", "draft"])
p.add_argument("ids", nargs="*", help="email ids for draft")
p.add_argument("--user", default="dev@localhost")
args = p.parse_args()

with session_scope() as db:
    user = db.scalar(select(User).where(User.email == args.user))
    if user is None:
        if args.user != "dev@localhost":
            raise SystemExit(f"no user {args.user}: sign in through the web app first")
        user = User(email="dev@localhost", name="Dev User")
        db.add(user)
        db.commit()

    if args.cmd == "ingest":
        print("new emails:", ts.sync_inbox(db, user))

    elif args.cmd == "draft":
        claimed = ts.mark_drafting(db, user, args.ids)
        ts.draft_emails(user.id, claimed)
        print("drafted:", ", ".join(claimed) or "nothing (ids must be in the Inbox view)")

    elif args.cmd == "status":
        for tab in ts.TABS:
            for e in ts.list_emails(db, user, tab):
                print(f"{e['email_id']:17} {e['status']:10} {e['category'] or '-':8} {e['subject']}")

    else:
        for e in ts.list_emails(db, user, "pending"):
            d = ts.get_email(db, user, e["email_id"])
            print("=" * 70)
            print(f"{d['email_id']} | {d['subject']} | {d['category']}\n")
            print(d["body"][:400], "\n---")
            print(d["draft"])
            choice = input("\n[a]pprove  [e]dit  [r]eject  [s]kip > ").strip().lower()
            action = {"a": "approve", "e": "edit", "r": "reject"}.get(choice)
            if not action:
                continue
            draft = input("new draft (one line) > ") if action == "edit" else None
            ts.decide(db, user, e["email_id"], action, draft)
            print("->", action)
