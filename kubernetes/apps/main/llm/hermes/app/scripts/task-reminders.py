"""Reminders for the Now room, with no model: what starts in the next half hour.

Hermes runs this every half hour (routines/sync.sh, a no-agent job) and posts what it prints;
printing nothing sends nothing. It reads OpenTodo through the assistant's tool gateway, the
same tools the routines use. Plain rules decide (README, Messaging): timed tasks and events
that start in the window, each once, and at most BUDGET messages a day; over budget, the rest
wait for the briefing and the evening check-in. A failure exits non-zero, which Hermes reports
to the Homelab room, not to Now.

Standard library only: it runs under the Hermes image's Python.
"""

import json
import os
import sys
import urllib.request
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

GATEWAY = "http://vmcp-mcp-assistant.llm.svc.cluster.local:4483/mcp"
ZONE_NAME = "America/Toronto"
ZONE = ZoneInfo(ZONE_NAME)
WINDOW = timedelta(minutes=30)
# Messages a day in Now, the one room that buzzes.
BUDGET = 3
STATE = Path(os.environ.get("HERMES_HOME", "/data/hermes")) / "reminders.json"
# In-cluster: no proxy, whatever the environment says.
OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))


class Gateway:
    """The few MCP calls this needs, over streamable HTTP."""

    def __init__(self):
        self.session, self.ids = None, 0
        self.rpc("initialize", {"protocolVersion": "2025-06-18", "capabilities": {},
                                "clientInfo": {"name": "hermes-reminders", "version": "1"}})
        self.rpc("notifications/initialized", None)

    def rpc(self, method, params):
        message = {"jsonrpc": "2.0", "method": method}
        if params is not None:
            self.ids += 1
            message.update(id=self.ids, params=params)
        headers = {"Content-Type": "application/json", "Accept": "application/json, text/event-stream"}
        if self.session:
            headers["Mcp-Session-Id"] = self.session
        request = urllib.request.Request(GATEWAY, json.dumps(message).encode(), headers)
        with OPENER.open(request, timeout=60) as response:
            self.session = response.headers.get("Mcp-Session-Id") or self.session
            body = response.read().decode()
        if params is None:
            return None
        if body.lstrip().startswith("{"):
            replies = [json.loads(body)]
        else:  # an event stream: one JSON message per data line
            replies = [json.loads(line[5:]) for line in body.splitlines() if line.startswith("data:")]
        reply = next(r for r in replies if r.get("id") == self.ids)
        if "error" in reply:
            raise RuntimeError(f"{method}: {reply['error']}")
        return reply["result"]

    def call(self, tool, arguments):
        result = self.rpc("tools/call", {"name": tool, "arguments": arguments})
        if result.get("isError"):
            raise RuntimeError(f"{tool}: {result.get('content')}")
        data = result.get("structuredContent")
        if data is None:
            data = json.loads(next(c["text"] for c in result["content"] if c.get("type") == "text"))
        return data.get("result", data) if isinstance(data, dict) and set(data) == {"result"} else data


def when(moment, day):
    """A task's due or an event's start as a Toronto time, or None for a whole day."""
    if not moment or not moment.get("time"):
        return None
    if moment.get("local_date") and moment.get("local_time"):
        return datetime.fromisoformat(f"{moment['local_date']}T{moment['local_time']}").replace(tzinfo=ZONE)
    # Without a zone a time is floating: the user's wall clock.
    zone = ZoneInfo(moment["tz"]) if moment.get("tz") else ZONE
    return datetime.fromisoformat(f"{moment.get('date') or day}T{moment['time']}").replace(tzinfo=zone).astimezone(ZONE)


def upcoming(gateway, start, end):
    """(time, title, key) for each timed task and event that starts in [start, end)."""
    day = start.date().isoformat()
    # A time pinned to another zone can fall on another date there.
    after = (start.date() + timedelta(days=1)).isoformat()
    cursor = None
    while True:
        query = {"due_from": day, "due_to": after, "timezone": ZONE_NAME, "limit": 200}
        if cursor:
            query["cursor"] = cursor
        page = gateway.call("opentodo_list_tasks", query)
        # Habits remind on their own, in OpenTodo.
        for task in page.get("tasks") or []:
            at = when(task.get("due"), day)
            if not task.get("habit") and at and start <= at < end:
                title = (task.get("untrusted_text") or {}).get("title") or "(untitled task)"
                yield at, title, f"task:{task.get('id')}:{at.isoformat()}"
        cursor = page.get("next_cursor")
        if not cursor:
            break
    found = gateway.call("opentodo_list_calendar_events", {"from": day, "to": after})
    for event in found.get("events") or []:
        at = when(event.get("start"), day)
        if not event.get("all_day") and at and start <= at < end:
            title = (event.get("untrusted_text") or {}).get("summary") or "(untitled event)"
            yield at, title, f"event:{event.get('id')}:{at.isoformat()}"


def main():
    now = datetime.now(ZONE)
    start = now.replace(minute=now.minute - now.minute % 30, second=0, microsecond=0)
    end = start + WINDOW
    today = now.date().isoformat()
    state = json.loads(STATE.read_text()) if STATE.exists() else {}
    if state.get("day") != today:
        state = {"day": today, "sent": 0, "keys": []}

    items = sorted({key: (at, title) for at, title, key in upcoming(Gateway(), start, end)
                    if key not in state["keys"]}.items(), key=lambda item: item[1])
    if not items:
        return
    if state["sent"] >= BUDGET:
        print(f"Over the Now budget ({BUDGET} a day): {len(items)} reminder(s) held.", file=sys.stderr)
        return
    state["sent"] += 1
    state["keys"] += [key for key, _ in items]
    STATE.write_text(json.dumps(state))
    print("Coming up")
    for _, (at, title) in items:
        print(f"- {at:%H:%M} {title}")


if __name__ == "__main__":
    main()
