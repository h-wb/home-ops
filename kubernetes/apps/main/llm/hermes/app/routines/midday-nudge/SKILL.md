---
name: midday-nudge
description: Send the midday nudge (what is still open today, the focus included). Use when the midday-nudge routine runs.
metadata:
  room: daily
  schedule: "30 12 * * *"
  model: opencode-go/glm-5.3
---

# Midday nudge

Read, then write one short message. Change nothing here.

## Read

Call these tools by their exact names with `tool_call`.

1. `mcp__tools__ticktick_list_undone_tasks_by_time_query` with
   `query_command: "today"` and `client_timezone: "America/Toronto"`: what is
   still open today.
2. `mcp__tools__ticktick_filter_tasks` with `filter: {status: [0]}` and
   `client_timezone: "America/Toronto"`: every open task. Keep those with a
   `dueDate` before today, however old: what is overdue. Keep also those with
   priority 5 and no `dueDate`, not tagged `waiting`: the focus confirmed
   without a date. Drop any that step 1 already returned.

If nothing is open today, in focus or overdue, reply with only `[SILENT]`.

## Write

```
Still open today
- <time if it has one> <task>
- <undated focus task> (focus)

Overdue: <N>, oldest: <task> (due <date>)
```

- Highest priority first, then by time. At most five tasks, then "and N more".
- Leave the overdue line out when there is none.
- No questions and no advice. The evening check-in asks.

## Check

Each line comes from a tool result of this run.
