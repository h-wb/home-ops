#!/bin/sh
# Runs before the assistant starts: keeps Hermes's bundled skills out, lays out the
# skills in this folder and creates the scheduled jobs for those that have a schedule. Never fails the pod: a broken
# routine must not keep the assistant down, so read this container's log.
# Flux substitutes dollar-brace references in this file, so it uses only plain $VAR forms.
hermes=/opt/hermes/bin/hermes
failed=0

mkdir -p "$HERMES_HOME"
$hermes --version
touch "$HERMES_HOME/.no-bundled-skills"
$hermes skills opt-out --remove --yes || failed=1

# Hermes reads its skills settings from its own config file only, not from the
# managed one, so copy that block over. Without it no routine's skill is found.
# Plain awk: the image's Python has no YAML module outside the hermes command.
own="$HERMES_HOME/config.yaml"
touch "$own"
{
  awk '/^skills:/ {skip = 1; next} skip && /^[^ \t]/ {skip = 0} !skip' "$own"
  awk '/^skills:/ {keep = 1; print; next} keep && /^[^ \t]/ {keep = 0} keep' /etc/hermes/config.yaml
} > "$own.new" && cat "$own.new" > "$own" && rm "$own.new" || failed=1
grep -A4 '^skills:' "$own" || failed=1

# A routine is a skill in this folder, shipped as one flat file. Lay each out as
# <name>/SKILL.md, where Hermes looks for skills.
src=/opt/hermes-routines/src
skills=/opt/hermes-routines/skills
for file in "$src"/*.md; do
  name=$(basename "$file" .md)
  mkdir -p "$skills/$name" && cp "$file" "$skills/$name/SKILL.md" || failed=1
done

# A skill with a schedule in its front matter gets a job that loads it, on your
# clock. Jobs are rebuilt on every start; one whose skill is gone is removed.
# Everything scheduled is delivered to the Hermex Bot Chat, the one place that buzzes; Matrix
# only answers. A routine with a schedule is a model-free nudge there: the assistant runs the
# routine as one turn of that conversation, so the user's reply has its context.
zone=$(sed -n 's/^timezone: //p' /etc/hermes/config.yaml)
mkdir -p "$HERMES_HOME/scripts" || failed=1
mine="$HERMES_HOME/.routine-jobs"
if [ -f "$mine" ]; then
  while read -r name; do $hermes cron remove "$name" >/dev/null 2>&1 </dev/null; done < "$mine"
fi
: > "$mine"
for file in "$src"/*.md; do
  name=$(basename "$file" .md)
  schedule=$(sed -n 's/^  schedule: "\(.*\)"$/\1/p' "$file")
  [ -n "$schedule" ] || continue
  printf 'print("Run the %s routine.")\n' "$name" > "$HERMES_HOME/scripts/routine-$name.py" || failed=1
  $hermes cron remove "$name" >/dev/null 2>&1
  $hermes cron create "$schedule" --name "$name" --script "routine-$name.py" --no-agent \
    --timezone "$zone" --deliver bot-chat || failed=1
  echo "$name" >> "$mine"
done

# Reminders run with no model (scripts/task-reminders.py): what it prints reaches the Bot Chat,
# where the assistant passes it on in a line. Hermes runs only scripts from its own scripts
# folder. A failed run pushes on its own (hermex-push, notify_cron).
# The moment and hand-off routes' gates (scripts/moment-gate.py, scripts/handoff-gate.py)
# are scripts of that folder too.
cp "$src/task-reminders.py" "$src/moment-gate.py" "$src/handoff-gate.py" "$HERMES_HOME/scripts/" || failed=1
$hermes cron remove task-reminders >/dev/null 2>&1
$hermes cron create "*/30 8-21 * * *" --name task-reminders --script task-reminders.py --no-agent \
  --timezone "$zone" --deliver bot-chat || failed=1
echo task-reminders >> "$mine"

# Moments (README, Wake-up route): the webhook route fires this job with the moment as its
# context; it runs the moment skill, and its message reaches the Bot Chat. The yearly schedule
# is only there because a job needs one: with no moment in its context the skill says nothing.
$hermes cron remove moment >/dev/null 2>&1
$hermes cron create "0 3 1 1 *" "Run the moment routine on the moment below." --name moment \
  --skill moment --timezone "$zone" --deliver bot-chat || failed=1
echo moment >> "$mine"

# Hand-offs (README, Hand-off route): the same shape, for a task labelled `hermes`. The job
# runs the task-handoff skill, which only reads and asks; the start waits for a yes in chat.
$hermes cron remove task-handoff >/dev/null 2>&1
$hermes cron create "0 3 1 1 *" "Run the task-handoff routine on the hand-off below." --name task-handoff \
  --skill task-handoff --timezone "$zone" --deliver bot-chat || failed=1
echo task-handoff >> "$mine"

$hermes cron list || failed=1
if [ "$failed" = 1 ]; then echo "ROUTINES SYNC FAILED: see the errors above"; fi
exit 0
