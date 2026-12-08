---
name: midday-nudge
description: Send the midday nudge (what is still open today, the focus included). Use when the midday-nudge routine runs.
---

# Midday nudge

Read, then write one short message. Change nothing here.

## Read

Call these tools by their exact names with `tool_call`. If a name is not
found, search for the part after `mcp__tools__`.

1. `mcp__tools__opentodo_today_summary` with `timezone: "America/Toronto"`:
   `due_today`, still open, `overdue`, however old, and `focus`, the ids of
   today's focus. Leave out habits (`habit` true). Chores, tasks whose
   `untrusted_text.project` is `Home` and `untrusted_text.section` is
   `Chores`, stay out of the lists: they are only counted, on the routine
   line.
2. For each id of `focus` that step 1 did not return:
   `mcp__tools__opentodo_get_task` with `timezone: "America/Toronto"`. Keep
   it if it is not `completed`.

If nothing is open today, in focus or overdue, reply with only `[SILENT]`.

## Write

One or two sentences, in the voice of `SOUL.md` ("Routine messages"):

```
Midday: "Renew the passport" is still open, your focus, and the call at
15:00. Two chores left, and "Call the bank" is still overdue.
```

- Today's focus first, then by time, then by priority (1 is the highest). At
  most three tasks, then "and N more".
- The chores as a count. Overdue: the count, or the title when there is one.
  Leave either out when there is none.
- No question and no advice. The evening check-in asks.

## In Paseo

One card (`SOUL.md`, "Paseo cards"), titled "Midday", holding the sentence as
`Text`. No form: it asks nothing.

## Check

Each line comes from a tool result of this run.
