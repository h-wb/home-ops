---
name: now
description: Give a snapshot of right now (where the user is, the next event, what is open today, any workshop agent waiting on them). Use when the user asks "now", "what now", "what's next", "where am I" or "anything waiting", and whenever another routine needs the present before it suggests something.
---

# Now

Read, then write a few lines. Change nothing: no task, event, place or agent
is touched here.

Call tools by their exact names with `tool_call`. If a name is not found,
search for the part after `mcp__tools__`. The user's clock is
`America/Toronto`, whatever the clock here says; "now" is the time of this
run there. Make the calls of steps 1 to 4 in parallel when you can: the
answer should come fast.

## Read

1. Where.
   - `mcp__tools__dawarich_get_latest_location`: the newest point and its
     `recorded_at`.
   - `mcp__tools__dawarich_get_timeline` with `start_at` and `end_at` both
     today's date (`YYYY-MM-DD`). Do not pass a time zone: the account's
     own is right. The last entry of today says where the user is: a visit
     names the place, a journey means on the way.
   - If the newest point is more than 30 minutes old, the user is "last
     seen" at that time, not "at" a place now.
2. Next. `mcp__tools__opentodo_list_calendar_events` with `from` today and
   `to` tomorrow. A `start.time` with a `start.tz` is in that zone: compare
   and give it in Toronto time; without `tz` it is already the user's. Keep
   the first event that has not ended (`end`), up to tomorrow at 12:00, and
   say if it is happening now.
3. Open. `mcp__tools__opentodo_today_summary` with
   `timezone: "America/Toronto"`. From this one result:
   - Due today: `due_today`, timed ones first by time.
   - Overdue: `overdue`. Only their count.
   - Focus: `focus`, the ids of today's focus. A focus task that is not in
     `due_today` gets its title from `mcp__tools__opentodo_get_task`.
   - Leave out habits (`habit` true), chores (`untrusted_text.section`
     `Chores` in `Home`) and tasks labelled `waiting`.
4. Waiting on the user. `mcp__general_workshop_status__list_agents` and
   `mcp__private_workshop_status__list_agents`: the agents with
   `requiresAttention` true, by `title` and `attentionReason`. Skip a
   workshop whose call fails without saying more than its name under
   Missing.

What is on the user's screen cannot be read yet; do not guess it.

## Write

Plain text for a phone, at most six lines, in this shape. Leave a line out
when it has nothing.

```
Now, <HH:MM>
Where: <place> since <HH:MM> | on the way | last seen <HH:MM> at <place>
Next: <HH:MM> <event> (or: now until <HH:MM>, <event>)
Today: 1. <HH:MM> <task>, 2. <task> · <N> overdue
Focus: 3. <task>
Waiting on you: <agent title> (<general|private> workshop, <reason>)
Missing: <source that failed>
```

- Number the tasks in one sequence, Today then Focus, so the user can answer
  with numbers; the `task-followup` skill acts on the answer. A task in both
  is listed once, under Today.
- At most three tasks under Today and three under Focus, then "and N more".
- Name a place as Dawarich names it. Never write coordinates, an address or a
  country unless the user asks.
- If nothing is next today, say "Next: nothing else today", or name
  tomorrow's first event before noon.
- No advice and no question unless the user asked for one: this is a
  snapshot, and other routines decide what to do with it.

## Check

Each line comes from a tool result of this run. Do not add items from memory
or from earlier conversations.
