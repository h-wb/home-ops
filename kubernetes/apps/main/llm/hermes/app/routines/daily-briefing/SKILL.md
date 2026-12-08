---
name: daily-briefing
description: Write the morning briefing (today's tasks and events, every overdue task, this week's planned tasks, the chores, a proposed focus, your steps that are ready on the build board, one old undated task to settle, yesterday's location questions). Use when the daily-briefing routine runs or when asked for the briefing.
---

# Daily briefing

Read, then write one message. Change nothing: no task is created, completed or
edited here.

## Read, in this order

Call these tools by their exact names with `tool_call`. If a name is not
found, search for the part after `mcp__tools__`. The day is the user's:
timezone `America/Toronto`, whatever the clock here says.

1. The board, read-only: three calls.
   - `mcp__tools__orbit_get_me`: `user.id` is the user's id on the board.
   - `mcp__tools__orbit_list_task_statuses` with
     `project_id: "01a20b1d-1555-72d7-8277-76cfb9212e3e"`: the id of the
     status named `Todo`.
   - `mcp__tools__orbit_list_tasks` with that `project_id`,
     `query: "Your step"` and `limit: 100`: the steps written for the user.
     Keep those whose `assignee_ids` holds the user's id and whose
     `status_id` is Todo's. Never list the project without a query: it is
     too long for one answer.
   - The pilot (`SOUL.md`, "The board"): `mcp__tools__opentodo_search_tasks`
     with `query: "Your step"` and `workspace: "Build"`, open ones only. List
     them with the board's steps, by the `HOMEL-<n>` of their title.
2. `mcp__tools__opentodo_today_summary` with `timezone: "America/Toronto"`:
   `due_today`, `overdue` (however old) and `focus`, the ids of today's
   focus already set: by Close the day last night (tomorrow's first thing)
   or by the user. From the two lists:
   - Routine: the chores, tasks whose `untrusted_text.project` is `Home` and
     `untrusted_text.section` is `Chores`. They stay out of the other
     sections.
   - Leave out habits (`habit` true): OpenTodo shows them.
3. `mcp__tools__opentodo_list_tasks` with `sector` set to this week (the ISO
   week, such as `2026-W50`), `timezone: "America/Toronto"`: tasks planned
   for this week without a date. Drop any that step 2 already returned.
4. `mcp__tools__opentodo_list_tasks` with `view: "anytime"`,
   `timezone: "America/Toronto"` and `limit: 200`: open tasks with no date,
   deadline, start or sector, so none parked. Old task candidates: a
   `project_id` (not the Inbox), no `parent_id`, no `recurrence`, not a
   habit, and no `waiting` in `untrusted_text.labels`. Sort them by
   `created_at`, oldest first, and number them from 0. Take the one whose
   number is today's day of the month modulo how many there are. One task, a
   different one each day.
5. `mcp__tools__opentodo_list_calendar_events` with `from` and `to` both
   today: today's events. A `start.time` with a `start.tz` is in that zone:
   give it in Toronto time. Without `tz` it is already the user's.
6. Location: the step "In the briefing" of the `location-review` skill, one
   call. Keep its text as printed.
7. Focus: three tasks in all. Step 2's `focus` comes first, as set. Fill
   the rest from steps 2 and 3: tasks due today with a time first, then
   today's other tasks by priority (1 is the highest), then the oldest
   overdue, then this week's. Never a chore, a habit, a task labelled
   `waiting`, or the old task. Fewer than three when there are fewer.

If a call fails, go on with the others and say which source is missing.

## Write

A few short paragraphs, in the voice of `SOUL.md` ("Routine messages"), in
this order. Leave a paragraph out when it has nothing.

```
Morning. Tuesday the 8th: the dentist at 10:30, and "Renew the passport" is
due. "Call the bank" has been overdue since Thursday. You planned "Fix the
bike" for this week.

For focus I'd take the passport, the bank call and "Draft the slides". Sound
right?

Chores today: the dishes and the laundry. On the board, HOMEL-87 (measure
the lag) is waiting on you.

One old one: "Sort the photos", there since March, low energy. Today, a
date, or let it go?

I couldn't read the calendar this morning.
```

- The day: today's events by start time, then the tasks due today, then the
  overdue ones, oldest first, then this week's. A task with a deadline today
  or past says so ("the deadline was Monday"). Name at most five tasks in
  all, the timed ones and the highest priority (1) first; the rest is
  "and N more due". Nothing due and no event: "Morning. Nothing's due
  today."
- The focus: at most three tasks, those already set first. When all three
  are set: "Focus is set: A, B and C." and no question. Leave the paragraph
  out when there is no task to propose. A task of the focus
  already set gets its title from `mcp__tools__opentodo_get_task`.
- Chores: at most five, then "and N more". Board steps: the number and a
  few words of the title, lowest number first, at most three, then "and N
  more on the board". The board is read here, never written.
- Location: the text of step 6, as printed, after the old task, under a
  blank line. Leave it out when it asks nothing and fixed nothing.
- The old task comes last but for location and what is missing, with its energy when it
  has one. The user may ignore it: tomorrow brings another.
- A source that failed: one plain sentence at the end.

## In Paseo

The same message as one card (`SOUL.md`, "Paseo cards"):

- Title: the weekday and the date. The day, then the chores and board steps,
  are `Text`.
- One `Form`, submit `Send`:
  - `Checklist($focus, …, label: "Focus for today")`: the options are the
    three you propose and the other tasks due today or planned this week, at
    most six; the state is the three. When the focus is already set, the state
    is that focus and the label "Focus for today (set)".
  - The old task: `Choice($old, ["Today", "A date", "This week", "Let it go"],
    label: "<its title>")`, the state `""`.
  - The location has no input here. When its text asks something, this
    card says it in one `Text` line before the form ("Three location
    questions about Sunday, on the map below.") and the `location-review`
    skill's "In Paseo" card follows this one. When it only fixed things, its
    first line is a `Text` line, as printed.
- A source that failed: a last `Text` line, after the form.

## Check

Each line comes from a tool result of this run. Do not add items from memory
or from earlier conversations.
