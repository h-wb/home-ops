---
name: evening-checkin
description: Send the evening check-in (today's wins, the tasks that keep slipping, habits at risk, where each inbox task goes, then Close the day in the app). Use when the evening-checkin routine runs.
metadata:
  room: daily
  schedule: "30 21 * * *"
  model: opencode-go/glm-5.3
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

```
Today: 4 done, 1 h 20 min tracked.

Slipping
1. <task> has slipped 3 times: drop it, make it smaller, or block a time?

Inbox, where do these go?
2. <task> -> <area>
3. <task> -> drop

Habits
- At risk: <habit>, <habit>
- Slipped on one ticked today? Say "untick <habit>". Did <target habit> today? Say so and I tick it.

Then close the day in OpenTodo, at the end of Today.

Missing: <source that failed>
```

- The wins line comes first: the count and the time tracked. Leave out the
  part that is zero, and the line when both are: no blame.
- Slipping: N is the number of `Postponed` comments. The user's answer
  decides before the close moves the task again.
- One numbering across all sections, so the user can answer "1 smaller,
  inbox ok".
- At most five slipping tasks and five inbox tasks, then "and N more".
- For each inbox task, suggest one area from its title: Admin (money,
  papers, accounts), Health, Growth (learning, inner work), Home (the home,
  errands, chores), People (friends, family, partner, gifts), Play (fun,
  games, outings), Homelab (the user's own homelab time), or `park` for an
  undated task worth keeping but not now. Build work (servers, software, the
  assistant) gets `board`: it goes on the build board, not in OpenTodo.
  Suggest `drop` for a bare link or something already past.
- Habits: name the habits at risk as `list_habits` titles them. Always add
  the untick line: the free-day habits were ticked for the user at midnight.
  Name the unmet target habits in it; leave that half out when there are
  none.
- The close line is always last but for Missing.
- Leave a section out when it is empty. Nothing else: no advice, no summary.

## Check

Each line comes from a tool result of this run.
