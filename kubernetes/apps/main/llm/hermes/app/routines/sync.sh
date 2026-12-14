#!/bin/sh
# Runs before the assistant starts. Hermes owns its routines, its SOUL.md and its schedules:
# they live on its data volume and are changed there, from chat, Vory or the dashboard. This
# installs the versions in this folder once, on a volume that has never had them, and then
# leaves them alone, so an edit made here reaches only a fresh volume.
# Never fails the pod: a broken step must not keep the assistant down, so read this log.
# Flux substitutes dollar-brace references in this file, so it uses only plain $VAR forms.
hermes=/opt/hermes/bin/hermes
py=/opt/hermes/.venv/bin/python
failed=0

mkdir -p "$HERMES_HOME"
$hermes --version
touch "$HERMES_HOME/.no-bundled-skills"
$hermes skills opt-out --remove --yes || failed=1

# Hermes reads its skills settings from its own config file only, not from the
# managed one, so copy that block over. Without it the shared skills are not found.
# Plain awk: the image's Python has no YAML module outside the hermes command.
own="$HERMES_HOME/config.yaml"
touch "$own"
{
  awk '/^skills:/ {skip = 1; next} skip && /^[^ \t]/ {skip = 0} !skip' "$own"
  awk '/^skills:/ {keep = 1; print; next} keep && /^[^ \t]/ {keep = 0} keep' /etc/hermes/config.yaml
} > "$own.new" && cat "$own.new" > "$own" && rm "$own.new" || failed=1
grep -A4 '^skills:' "$own" || failed=1

# Code, not routines: the reminders script and the moment route's gate stay versioned here and
# are refreshed on every start. Hermes runs only scripts from its own scripts folder.
src=/opt/hermes-routines/src
mkdir -p "$HERMES_HOME/scripts" || failed=1
cp "$src/task-reminders.py" "$src/moment-gate.py" "$HERMES_HOME/scripts/" || failed=1

# Installed once each, with a marker set only when that step fully succeeded: the files (SOUL.md
# and the routines' skills), then the schedules. Until its marker exists a step runs again at
# the next start; once it does, nothing here touches what it installed.
files_done="$HERMES_HOME/.seeded-files"
jobs_done="$HERMES_HOME/.seeded-jobs"

if [ -f "$files_done" ]; then
  echo "SOUL.md and the routines' skills belong to Hermes since $(cat "$files_done")"
else
  ok=1
  # SOUL.md: replaces whatever lies on the volume (the old read-only mount covered it).
  cp "$src/SOUL.md" "$HERMES_HOME/SOUL.md" || ok=0
  # Each routine becomes a skill of Hermes's own, skills/routines/<name>/SKILL.md.
  for file in "$src"/*.md; do
    name=$(basename "$file" .md)
    [ "$name" = SOUL ] && continue
    { mkdir -p "$HERMES_HOME/skills/routines/$name" &&
      cp "$file" "$HERMES_HOME/skills/routines/$name/SKILL.md"; } || ok=0
  done
  if [ "$ok" = 1 ]; then date -u +%Y-%m-%dT%H:%M:%SZ > "$files_done"; else failed=1; fi
fi

if [ -f "$jobs_done" ]; then
  echo "the schedules belong to Hermes since $(cat "$jobs_done")"
else
  ok=1
  # A job is created only when none of that name exists: the ones made by the old
  # rebuild-on-every-start stay as they are.
  existing=$($py -c 'import json, sys
try:
    jobs = json.load(open(sys.argv[1])).get("jobs", [])
except FileNotFoundError:
    jobs = []
for job in jobs:
    print(job.get("name") or "")' "$HERMES_HOME/cron/jobs.json") || ok=0
  have() { printf '%s\n' "$existing" | grep -qx "$1"; }
  zone=$(sed -n 's/^timezone: //p' /etc/hermes/config.yaml)

  # A routine with metadata.schedule: a model-free nudge into the Bot Chat, where the
  # assistant runs the routine as one turn of that conversation.
  for file in "$src"/*.md; do
    name=$(basename "$file" .md)
    schedule=$(sed -n 's/^  schedule: "\(.*\)"$/\1/p' "$file")
    [ -n "$schedule" ] || continue
    have "$name" && continue
    { printf 'print("Run the %s routine.")\n' "$name" > "$HERMES_HOME/scripts/routine-$name.py" &&
      $hermes cron create "$schedule" --name "$name" --script "routine-$name.py" --no-agent \
        --timezone "$zone" --deliver bot-chat; } || ok=0
  done

  # Reminders (scripts/task-reminders.py), no model: what it prints reaches the Bot Chat.
  have task-reminders || $hermes cron create "*/30 8-21 * * *" --name task-reminders \
    --script task-reminders.py --no-agent --timezone "$zone" --deliver bot-chat || ok=0

  # Moments (README, Wake-up route): the webhook route fires this job by name with the moment
  # as its context. The yearly schedule is only there because a job needs one.
  have moment || $hermes cron create "0 3 1 1 *" "Run the moment routine on the moment below." \
    --name moment --skill moment --timezone "$zone" --deliver bot-chat || ok=0

  # The old rebuild's list of the jobs it owned: nothing removes jobs any more.
  rm -f "$HERMES_HOME/.routine-jobs"
  if [ "$ok" = 1 ]; then date -u +%Y-%m-%dT%H:%M:%SZ > "$jobs_done"; else failed=1; fi
fi

$hermes cron list || failed=1
if [ "$failed" = 1 ]; then echo "ROUTINES SYNC FAILED: see the errors above; a step without its marker runs again next start"; fi
exit 0
