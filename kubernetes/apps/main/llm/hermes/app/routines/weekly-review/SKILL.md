---
name: weekly-review
description: Send the weekly review (wins, hours per area against the budget, inbox, overdue, carried over, waiting, each active project's next step, the next seven days, one idea from the vault, one saved bookmark to try, tasks that could be parked). Use when the weekly-review routine runs or when asked for the weekly review.
metadata:
  room: daily
  schedule: "0 18 * * 0"
  model: opencode-go/glm-5.3
---

# Weekly review

Read, then write one message. Change nothing here: the user answers, and the
`task-followup` and `vault-notes` skills act on the answer.

## Read

Call these tools by their exact names with `tool_call`. If a name is not
found, search for the part after `mcp__tools__`. The timezone is
`America/Toronto`; pass it as `timezone` to every OpenTodo tool that takes
one. The week is Monday to today. For a list, follow `next_cursor` until it
is null.

1. `mcp__tools__opentodo_list_tasks` with `completed_after` this Monday
   (`YYYY-MM-DD`): done this week. Leave out habit records (`habit` true).
2. `mcp__tools__opentodo_list_tasks` with `limit: 200`: every open task.
   Leave out habits (`habit` true). From it:
   - Overdue: `overdue` true, or a `deadline` before today.
   - Waiting: `waiting` in `untrusted_text.labels`.
   - Coming: a `due` from today to six days from now.
3. `mcp__tools__opentodo_list_tasks` with `view: "inbox"`: the Inbox.
4. `mcp__tools__opentodo_list_tasks` with `sector: "carried"`: tasks planned
   for a week (or month) that has ended.
5. Hours. `mcp__tools__opentodo_list_time_entries` with `from` this Monday
   and `to` today. Add up `minutes` per `task_id`. A task's area is its
   `untrusted_text.project`: take it from steps 1 to 4, or call
   `mcp__tools__opentodo_get_task` for a task they do not hold. Add up per
   area; time on a task with no project counts as "Other". The budget, in
   hours a week: Growth 4, Health 6, Admin 1.5, Home 3, People 2, Play 1,
   Homelab 6 (23.5 in all).
6. Events ahead: `mcp__tools__opentodo_list_calendar_events` with `from`
   today and `to` six days later. A `start.time` with a `start.tz` is in
   that zone: give it in Toronto time.
7. `mcp__tools__vault_ro_query_notes`: notes outside `Archives/` whose
   `categories` contains `Projects` and whose `status` contains `active`, with
   the fields `opentodo`, `ticktick` and `url`. For each, the last part of
   the `opentodo` link is its parent task's id. A note with a `ticktick` link
   and no `opentodo` one was linked before the move: its parent is the open
   task of step 2 with no `parent_id` whose title is the note's name, if
   there is one. The next step is the open task in step 2 with that
   `parent_id` and the earliest `due`.
8. `mcp__tools__vault_ro_query_notes`: notes in `Notes/` or `AI/` with no
   `categories` and no `area`: the vault inbox. Count them; take the oldest by
   `created`.
9. `mcp__tools__vault_ro_query_notes`: notes outside `Archives/` whose
   `categories` contains `Ideas` and whose `status` contains `seed`, oldest
   `modified` first. Take the one whose position, counted from 0, is this
   week's number modulo how many there are.
10. Could park: from step 2, the tasks with a `project_id` and no `due`,
    `deadline`, `start`, `sector`, `recurrence` or `parent_id`, not
    labelled `waiting`, not a project's parent or step from step 7, and a
    `created_at` more than 30 days ago. The three oldest. Nothing moves from
    here.
11. One saved thing: `mcp__tools__karakeep_search_bookmarks` with
    `query: "-is:archived (list:Health or list:Growth)"`, `sortOrder: "asc"`,
    `limit: 100`. If an active project from step 7 matches one of the
    bookmarks' topics, take the oldest bookmark of that topic; otherwise the
    one whose position, counted from 0, is this week's number modulo how
    many there are. From its summary, write the first step it suggests, ten
    minutes or less.

If a call fails, go on with the others and say which source is missing.

## Write

```
Weekly review, week of <date>.

Done this week: <N>
- <task>

Hours (tracked / budget)
- Growth 2.5 / 4
- People 0 / 2 (none)

Inbox
1. <task> -> <area>
- Vault inbox: <N> unfiled notes, oldest <title> (<date>).

Overdue
2. <task> (due <date>): do, date or drop?

Carried over
3. <task> (planned for <week>): do, date, park or delete?

Waiting on someone
4. <task>: still waiting, done, or follow up?

Projects (<N> active)
5. <project>: next step <task> (<date>)
6. <project>: no dated next step. What is it?

Next seven days
- <weekday> <time> <event or task>

One idea
7. <idea> (seed since <date>): task, project, or leave it?

One saved thing
8. <bookmark title, short> (<topic>): <first step>. Try, later, or done?

Could park
9. <task> (in <area>, added <date>, <energy> energy)

Missing: <source that failed>

Answer with numbers, for example "1 ok, 2 drop, 3 do, 6 book flights Friday, 7 leave, 8 try, park 9".
```

- Number only the items that need an answer, in one sequence. Done tasks,
  hours, the vault inbox line and the next seven days get a dash.
- Done this week: the count, then at most five titles, the most recent first.
- Hours: every area, in the order of the budget, in hours to one decimal,
  then "Other" if it has time. Mark an area at or over its budget with "(over)"
  and one with none tracked with "(none)". People is a floor, not a ceiling:
  with no People hours, add "No time with people this week." under the
  list. Leave the section out only when the call failed, and say so under
  Missing.
- For each inbox task, suggest where it goes as the evening check-in does.
- Carried over: oldest period first. "do" plans it for the coming week,
  "date" gives it a day, "park" parks it, "delete" drops it.
- Could park needs no answer: a task is parked only on `park` and its number.
  Name its `energy` when it has one.
- One saved thing: `try` makes an OpenTodo task in that area's project,
  titled with the first step, the bookmark's link in its description; `done`
  archives the bookmark (`update_bookmark`, `archived: true`); `later`
  changes nothing.
- A project with a `url` and neither `opentodo` nor `ticktick` keeps its
  steps in a repo: write "<project>: steps in the repo", without a number.
- More than three active projects: add "More than three active: which goes
  back to backlog?" as its own numbered item.
- At most ten items per section, then "and N more". Leave empty sections out.
- Nothing else: no advice, no summary.

## Check

Each line comes from a tool result of this run.
