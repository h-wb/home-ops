---
name: evening-checkin
description: Close the day (today's wins, where each unfinished task goes, the tasks that keep slipping, where each inbox task goes, the habits). Use when the evening-checkin routine runs or when the user asks to close the day.
metadata:
  room: bot
  schedule: "30 21 * * *"
---

# Evening check-in

Read, then ask. Change nothing here: the user answers, and the `task-followup`
skill acts on the answer.

This is the close of the day. It does the work of the app's Close the day:
what got done, and where each unfinished task of today goes. Tomorrow's focus
is chosen in the morning briefing, not here.

## Read

Call these tools by their exact names with `tool_call`. If a name is not
found, search for the part after `mcp__tools__`. Pass
`timezone: "America/Toronto"` to each.

1. Wins. `mcp__tools__opentodo_list_tasks` with `completed_after` today
   (`YYYY-MM-DD`): count what got done today, leaving out habit records
   (`habit` true). Then `mcp__tools__opentodo_list_time_entries` with `from`
   and `to` both today: add up `minutes`, following `next_cursor` until it
   is null.
2. `mcp__tools__opentodo_today_summary`: `due_today` and `overdue`, both
   still open. Leave out habits (`habit` true) and chores
   (`untrusted_text.section` `Chores` in `Home`).
3. Unfinished. The tasks of step 2, oldest due first, at most eight. For
   each, `mcp__tools__opentodo_get_task`: a comment whose
   `untrusted_text.body` starts with `Postponed` counts one move. A task
   moved twice or more is slipping. If the call fails, go on without the
   counts.
4. `mcp__tools__opentodo_list_tasks` with `view: "inbox"`: the Inbox.
5. `mcp__tools__opentodo_list_habits`: the habits with `at_risk` true, and
   the target habits (a `target`) not `met` this period.
6. Today's location: the `location-review` skill, "Today, before it
   settles". Read-only here, like the rest.

If a call fails, go on with the others and say which source is missing.

## Write

Short paragraphs, in the voice of `SOUL.md` ("Routine messages"), in this
order. Leave a paragraph out when it has nothing.

```
Four things done today, 1 h 20 tracked.

Still open: "Renew the passport" and "Fix the bike". Tomorrow for both, or
this week?

"Call the bank" has slipped three times now. Drop it, shrink it to a first
step, or give it a real time?

Two in the Inbox: "Buy furnace filters" looks like Home, and I'd drop the
article link. Okay?

"No phone in bed" is at risk this week. If you slipped on a free-day habit
today, say "untick" and which one, and tell me if you went for that run.
```

- The wins come first: the count and the time tracked. Leave out the part
  that is zero, and the sentence when both are: no blame.
- Unfinished: the tasks that are not slipping, in one question, proposing
  tomorrow. More than eight: "and N more, all to tomorrow unless you say".
- Slipping: at most two tasks, in one question, with how many times each
  moved.
- The Inbox: at most three tasks, each with the place you suggest, then "and
  N more in the Inbox". For each, one area from its title: Admin (money,
  papers, accounts), Health, Growth (learning, inner work), Home (the home,
  errands, chores), People (friends, family, partner, gifts), Play (fun,
  games, outings), Homelab (the user's own homelab time), or park, for an
  undated task worth keeping but not now. Build work (servers, software, the
  assistant) goes on the board, not in OpenTodo: say so. Suggest dropping a
  bare link or something already past.
- Habits: the ones at risk by their `list_habits` titles. Always ask about a
  slip: the free-day habits were ticked for the user at midnight. Name the
  unmet target habits in the same sentence; leave that half out when there
  are none.
- A source that failed: one plain sentence at the end.
- Today's location questions, when there are any: last, as the
  `location-review` skill sends them (outside Paseo, the MESSAGE block of
  `day_plan` after "Location today, saved for tomorrow morning:").
- Nothing else: no advice, no summary.

## In Paseo

The same message as one card (`SOUL.md`, "Paseo cards"), titled "Evening":

- The wins sentence is `Text`.
- One `Form`, submit `Send`, a question per item, in the order of the text
  version:
  - Each unfinished task: `Choice(…, ["Tomorrow", "This week", "Park",
    "Done"], label: "<title>")`, the state `"Tomorrow"`. More than eight:
    one more `Choice` of the same, label "The N others", state
    `"Tomorrow"`.
  - Each slipping task: `Choice(…, ["Shrink it", "Give it a time", "Drop
    it", "Tomorrow"], label: "<title>, moved N times")`, the state `""`.
  - Each Inbox task: `Select(…, ["Home", "Admin", "Health", "Growth",
    "People", "Play", "Homelab", "Park", "Drop", "Board"], label: "Inbox:
    <title>")`, the state the place you suggest.
  - Habits: `Checklist($slipped, …, label: "Slipped today (untick)")`, the
    options the daily free-day habits by their `list_habits` titles, the
    state `[]`; and, when a target habit is unmet,
    `Checklist($did, …, label: "Did today")` with those habits.
- After the form, `Text`: the at-risk habits in one sentence. A source that
  failed: a last `Text` line.
- Today's location questions are a card of their own after this one
  (`location-review`, "In Paseo"), only when there are any.

## Check

Each line comes from a tool result of this run.
