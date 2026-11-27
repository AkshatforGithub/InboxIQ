import json
from graph import build_graph

app = build_graph()
emails = json.load(open("emails.json"))

for e in emails:
    out = app.invoke(e)
    print("=" * 70)
    print(f"{out['email_id']} | {out['subject']}")
    print(f"category: {out['category']}  ({out['reason']})")
    print(f"draft:\n{out['draft'] or '(no action)'}")
