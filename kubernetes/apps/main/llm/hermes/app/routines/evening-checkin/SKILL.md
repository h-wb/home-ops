---
name: evening-checkin
description: Send the evening check-in (today's wins, the tasks that keep slipping, habits at risk, where each inbox task goes, then Close the day in the app). Use when the evening-checkin routine runs.
---

# Evening check-in

Read, then ask. Change nothing here: the user answers, and the `task-followup`
skill acts on the answer.

The app's own Close the day (at the end of Today) walks the user through what
got done, moves every unfinished task of Today and picks tomorrow's first
thing. This message sends them there and adds only what it does not do: the
time tracked, the tasks that keep slipping, the habits and the Inbox. Never
list today's open tasks or ask which got done.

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
3. Slipping. For each task of step 2 that has a `due`, at most ten, the
   oldest due first: `mcp__tools__opentodo_get_task`. A comment whose
   `untrusted_text.body` starts with `Postponed` counts one move. Keep the
   tasks moved twice or more. If the call fails, go on without them.
4. `mcp__tools__opentodo_list_tasks` with `view: "inbox"`: the Inbox.
5. `mcp__tools__opentodo_list_habits`: the habits with `at_risk` true, and
   the target habits (a `target`) not `met` this period.

If a call fails, go on with the others and say which source is missing.

## Write

Short paragraphs, in the voice of `SOUL.md` ("Routine messages"), in this
order. Leave a paragraph out when it has nothing.

```
Four things done today, 1 h 20 tracked.

"Call the bank" has slipped three times now. Drop it, shrink it to a first
step, or give it a real time?

Two in the Inbox: "Buy furnace filters" looks like Home, and I'd drop the
article link. Okay?

"No phone in bed" is at risk this week. If you slipped on a free-day habit
today, say "untick" and which one, and tell me if you went for that run.

When you're ready, close the day in OpenTodo.
```

- The wins come first: the count and the time tracked. Leave out the part
  that is zero, and the sentence when both are.
- Slipping: at most two tasks, in one question, with how many times each
  moved (the number of `Postponed` comments). The user's answer decides
  before the close moves the task again.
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
- The close sentence comes last, but for a source that failed: one plain
  sentence after it.
- Nothing else: no advice, no summary.

## In Paseo

The same message as one card (`SOUL.md`, "Paseo cards"), titled "Evening":

- The wins sentence is `Text`.
- One `Form`, submit `Send`, a question per item, in the order of the text
  version:
  - Each slipping task: `Choice(…, ["Drop it", "Shrink it", "Give it a
    time", "Leave it"], label: "<title>, moved N times")`, the state `""`.
  - Each Inbox task: `Select(…, ["Home", "Admin", "Health", "Growth",
    "People", "Play", "Homelab", "Park", "Drop", "Board"], label: "Inbox:
    <title>")`, the state the place you suggest.
  - Habits: `Checklist($slipped, …, label: "Slipped today (untick)")`, the
    options the daily free-day habits by their `list_habits` titles, the
    state `[]`; and, when a target habit is unmet,
    `Checklist($did, …, label: "Did today")` with those habits.
- After the form, `Text`: the at-risk habits in one sentence, then "Then
  close the day in OpenTodo." A source that failed: a last `Text` line.

## Check

Each line comes from a tool result of this run.
