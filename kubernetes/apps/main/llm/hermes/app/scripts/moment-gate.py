"""The moment route's gate in Hermes: whether the phone may buzz for this moment, with no model.

Home Assistant decides that a moment happened ({kind, ...details}, e.g. {kind: scroll, app,
minutes}); this decides whether to tell the assistant. Each kind waits COOLDOWN after the
last one that passed. The day's count is the reminders' (task-reminders.py), so reminders and
moments together stay within BUDGET a day; a moment the assistant then finds nothing for
still counts. Over either, it prints [SILENT] and the route ignores the call. What passes
is cleaned: the kind, the time, and only the detail fields below, short.

Hermes runs it per call of the route (config.yaml, platforms.webhook), the payload on stdin.
Standard library only: it runs under the Hermes image's Python.
"""

import json
import os
import re
import sys
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

ZONE = ZoneInfo("America/Toronto")
BUDGET = 3
COOLDOWN = timedelta(minutes=90)
HOME = Path(os.environ.get("HERMES_HOME", "/data/hermes"))
BUDGET_STATE = HOME / "reminders.json"
COOLDOWN_STATE = HOME / "moments.json"
# The details a moment may carry: names, at most 40 characters, and minutes.
TEXT = ("app", "place", "mode")
NUMBERS = ("minutes",)


def text(value):
    return re.sub(r"[^\w .&'+-]", "", str(value))[:40].strip()


def clean(payload):
    """The kind and the known details, or None when the kind is not a short slug."""
    kind = str(payload.get("kind") or "").strip().lower()
    if not re.fullmatch(r"[a-z][a-z0-9-]{0,29}", kind):
        return None
    details = {key: text(payload[key]) for key in TEXT if text(payload.get(key) or "")}
    for key in NUMBERS:
        try:
            details[key] = max(0, min(int(float(payload[key])), 600))
        except (KeyError, TypeError, ValueError):
            pass
    return {"kind": kind, "details": details}


def load(path):
    return json.loads(path.read_text()) if path.exists() else {}


def main():
    moment = clean(json.load(sys.stdin))
    now = datetime.now(ZONE)
    last = load(COOLDOWN_STATE)
    budget = load(BUDGET_STATE)
    if budget.get("day") != now.date().isoformat():
        budget = {"day": now.date().isoformat(), "sent": 0, "keys": []}
    if (moment is None or budget["sent"] >= BUDGET
            or now - datetime.fromisoformat(last.get(moment["kind"], "2000-01-01T00:00+00:00")) < COOLDOWN):
        print("[SILENT]")
        return
    budget["sent"] += 1
    BUDGET_STATE.write_text(json.dumps(budget))
    last[moment["kind"]] = now.isoformat()
    COOLDOWN_STATE.write_text(json.dumps(last))
    print(json.dumps({**moment, "time": now.strftime("%H:%M")}))


if __name__ == "__main__":
    main()
