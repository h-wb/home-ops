---
name: daily-briefing
description: Write the morning briefing (today's tasks and events, every overdue task, this week's planned tasks, the chores, a proposed focus, your steps that are ready on the build board, one old undated task to settle). Use when the daily-briefing routine runs or when asked for the briefing.
metadata:
  room: daily
  schedule: "0 7 * * *"
  model: opencode-go/glm-5.3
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
6. Focus: three tasks in all. Step 2's `focus` comes first, as set. Fill
   the rest from steps 2 and 3: tasks due today with a time first, then
   today's other tasks by priority (1 is the highest), then the oldest
   overdue, then this week's. Never a chore, a habit, a task labelled
   `waiting`, or the old task. Fewer than three when there are fewer.

If a call fails, go on with the others and say which source is missing.

## Write

Plain text for a phone, in this shape. Leave a section out when it is empty.

```
Good morning. <weekday>, <date>.

Today
- <time> <event>
1. <task>

Overdue
2. <task> (due <date>)

This week
3. <task>

In focus
4. <task>

Routine: 5. <chore>, 6. <chore>

Board, your steps
- HOMEL-<n> <title>

Focus: 4 (set), 1, 2. Reply ok, or other numbers.

Old task: 7. <task> (added <date>, <energy> energy). Add it to the focus, give it a date, or drop it?

Missing: <source that failed>
```

- Number every OpenTodo task, Today, Overdue, This week, In focus, Routine
  and the old task, in one sequence, so the user can answer with numbers.
  Events and board steps get a dash.
- In focus: the tasks of the focus already set that no other section lists.
  Get each one's title with `mcp__tools__opentodo_get_task`.
- The focus line names at most three numbers, those already set first and
  marked `(set)`. When all three are set it reads "Focus: 4, 1, 2 (set)."
  and asks nothing. Leave it out when there is no task.
- Name a task's energy (`energy`: deep, medium or low) on the old task line
  only, when it has one.
- Routine: one line, the chores due today or overdue, at most five, then
  "and N more".
- Events first, by start time, then tasks.
- Board steps: the number and the title only, lowest number first, at most
  five, then "and N more on the board". The board is read here, never
  written.
- Overdue: oldest due date first. A task with a deadline today or past says
  so: "(deadline <date>)".
- One line per item, no notes or descriptions, at most ten per section; then
  "and N more".
- The old task line comes last. The user may ignore it: tomorrow brings
  another one.
- If every section is empty, say that nothing is due today.

## Check

Each line comes from a tool result of this run. Do not add items from memory
or from earlier conversations.
