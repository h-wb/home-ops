"""The hand-off route's gate in Hermes: pass a task id, nothing else, with no model.

Chaski calls the route when an OpenTodo rule sees the label `hermes` added to a task, with
{task_id}. This keeps only a well-formed id, lets the same task through once an hour (a label
removed and added again, a retried delivery) and at most LIMIT a day, and prints [SILENT]
otherwise. It does not use the reminders' budget: you asked for this message.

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
LIMIT = 10
COOLDOWN = timedelta(hours=1)
STATE = Path(os.environ.get("HERMES_HOME", "/data/hermes")) / "handoffs.json"
UUID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")


def main():
    try:
        task_id = str(json.load(sys.stdin).get("task_id") or "").strip().lower()
    except (ValueError, AttributeError):
        task_id = ""
    now = datetime.now(ZONE)
    state = json.loads(STATE.read_text()) if STATE.exists() else {}
    if state.get("day") != now.date().isoformat():
        state = {"day": now.date().isoformat(), "sent": 0, "last": state.get("last", {})}
    last = state["last"].get(task_id, "2000-01-01T00:00+00:00")
    if (not UUID.fullmatch(task_id) or state["sent"] >= LIMIT
            or now - datetime.fromisoformat(last) < COOLDOWN):
        print("[SILENT]")
        return
    state["sent"] += 1
    state["last"] = {k: v for k, v in state["last"].items()
                     if now - datetime.fromisoformat(v) < COOLDOWN} | {task_id: now.isoformat()}
    STATE.write_text(json.dumps(state))
    print(json.dumps({"task_id": task_id}))


if __name__ == "__main__":
    main()
