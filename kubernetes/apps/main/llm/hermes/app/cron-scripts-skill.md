---
name: cron-scripts
description: Use when adding or changing a script that a scheduled job runs.
---

Write scripts with `skill_manage`: use `action: write_file`, `name: cron-scripts`,
and `file_path: scripts/<name>.py`. Do not use the file tools: they write in the
sandbox, where cron cannot see the changes. The skill write waits for the owner's
yes. Once approved, use `script: <name>.py` in the scheduled job.

`task-reminders.py` and `moment-gate.py` are versioned in home-ops and overwritten
on every start. Do not edit them here.
