---
name: weekly-review
description: Send the weekly review (wins, hours per area against the budget, inbox, overdue, carried over, waiting, each active project's next step, the next seven days, one idea from the vault, one saved bookmark to try, tasks that could be parked). Use when the weekly-review routine runs or when asked for the weekly review.
metadata:
  room: bot
  schedule: "0 18 * * 0"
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
5. Hours. `mcp__tools__opentodo_search_notes` with `query: "Week numbers"`,
   then `mcp__tools__opentodo_get_note` with its `id`: OpenTodo's Week numbers
   routine writes the minutes per area and the carried-over count there on
   Sunday at 17:50. If its first line carries today's date, take the numbers
   from it as written, in hours to one decimal, and skip the rest of this
   step. Otherwise count them yourself:
   `mcp__tools__opentodo_list_time_entries` with `from` this Monday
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

One message, in the voice of `SOUL.md` ("Routine messages"): a few
sentences on how the week went, then the numbered decisions, then the
optional bits.

```
Week of December 7. You got 14 things done, among them "Renew the passport"
and "Book the flights".

Most of the time went to Homelab, 7.2 h against 6, a bit over. Growth 2.5 of
4, Health 4 of 6. No time with people this week; a call or a dinner in the
coming one? Admin, Home and Play had none.

Coming up: the dentist Tuesday at 10:30, "Pay the rent" Friday.

A few to settle. Answer with numbers, like "1 ok, 2 drop, 5 Friday":
1. "Buy filters" in the Inbox: Home?
2. "Call the bank", overdue since the 2nd: do, date or drop?
3. "Clean the garage", planned for last week: this week, a date, park or
   delete?
4. Still waiting on "Lawyer's reply"? Done, or follow up?
5. Japan trip: no dated next step. What is it?
6. An idea since March, "Weekly film night": task, project, or leave it?
7. A saved reel, "Hip mobility" (Mobility & Training): ten minutes of its
   first flow. Try, later or done?

If you want to park something, "park 8": 8. "Learn Rust" (Growth, since
June, deep energy).

Your vault inbox has 6 unfiled notes, the oldest "Gift ideas" from October.

I couldn't read the bookmarks.
```

- Done: the count, then at most three titles, the most recent first.
- Hours, in two or three sentences: the area with the most time against its
  budget, any area over budget ("a bit over"), then the others as "Growth
  2.5 of 4", the ones with none together at the end, then "Other" if it has
  time. People is a floor, not a ceiling: with no People hours, say so and
  suggest some for the coming week. Leave the hours out only when the call
  failed, and say so at the end.
- Coming up: the next seven days' events and dated tasks in one or two
  sentences, at most five, then "and N more".
- Number only what needs an answer, in one sequence, in this order: the
  Inbox (with the place you suggest, as the evening check-in does), overdue,
  carried over (oldest period first), waiting, each active project, the
  idea, the saved thing. At most five of each kind, then "and N more".
- Carried over: "this week" plans it for the coming week, "a date" gives it
  a day, "park" parks it, "delete" drops it.
- A project with a dated next step needs no answer: say it in a sentence
  before the numbers ("Japan trip: next, "Book the flights" on Friday."). A
  project with a `url` and neither `opentodo` nor `ticktick` keeps its steps
  in a repo: say so, without a number. More than three active: add "More
  than three are active: which goes back to the backlog?" as its own
  number.
- The saved thing: `try` makes an OpenTodo task in that area's project,
  titled with the first step, the bookmark's link in its description; `done`
  archives the bookmark (`update_bookmark`, `archived: true`); `later`
  changes nothing.
- Could park needs no answer: at most three, numbered after the rest, each
  with its area, when it was added and its `energy` when it has one. A task
  is parked only on `park` and its number.
- The vault inbox: one sentence. A source that failed: one plain sentence at
  the end.
- Nothing else: no advice, no summary.

## In Paseo

The same review as one card (`SOUL.md`, "Paseo cards"), titled "Week of
<date>":

- The done, hours and coming-up sentences, the projects with a dated next
  step and the vault inbox line are `Text`.
- One `Form`, submit `Send`, an input per numbered item, its label starting
  with the item's number so the reply maps as the text version's does:
  - Inbox: `Select` of the places (as in the evening check-in), the state the
    place you suggest.
  - Overdue: `Choice` of "Do", "A date", "Drop". Carried over: "This week",
    "A date", "Park", "Delete". Waiting: "Still waiting", "Done", "Follow
    up". The idea: "Task", "Project", "Leave it". The saved thing: "Try",
    "Later", "Done". Each state `""`.
  - A project with no dated next step: `Input(…, label: "<n>. <project>,
    next step")`.
  - More than three active: `Choice` of their names, label "<n>. Back to the
    backlog".
  - Could park: `Checklist($park, …, label: "Park")`, its options "<n>.
    <title>", the state `[]`.
- A source that failed: a last `Text` line.

## Check

Each line comes from a tool result of this run.
