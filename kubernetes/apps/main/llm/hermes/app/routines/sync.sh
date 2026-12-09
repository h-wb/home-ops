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
# Its `room` (bot, now, homelab, daily) picks where it is delivered. Daily is the home room,
# reached as plain "matrix" so the message joins that room's conversation (cron
# mirror_delivery); Hermes mirrors into an explicitly named room only on request.
# A `bot` routine is a model-free nudge into the Hermex Bot Chat: the assistant runs the
# routine there, as one turn of that conversation, so the user's reply has its context.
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
  model=$(sed -n 's/^  model: //p' "$file")
  room=$(sed -n 's/^  room: //p' "$file")
  [ -n "$schedule" ] || continue
  if [ "$room" = bot ]; then
    printf 'print("Run the %s routine.")\n' "$name" > "$HERMES_HOME/scripts/routine-$name.py" || failed=1
    $hermes cron remove "$name" >/dev/null 2>&1
    $hermes cron create "$schedule" --name "$name" --script "routine-$name.py" --no-agent \
      --timezone "$zone" --deliver bot-chat || failed=1
    echo "$name" >> "$mine"
    continue
  fi
  case "$room" in
    now) target=$MATRIX_ROOM_NOW ;;
    homelab) target=$MATRIX_ROOM_HOMELAB ;;
    *) target= ;;
  esac
  deliver=matrix
  if [ -n "$target" ]; then deliver="matrix:$target"; fi
  $hermes cron remove "$name" >/dev/null 2>&1
  $hermes cron create "$schedule" "Run the $name routine." --name "$name" --skill "$name" \
    --timezone "$zone" --deliver "$deliver" --provider litellm --model "$model" || failed=1
  echo "$name" >> "$mine"
done

# Reminders run with no model (scripts/task-reminders.py): the script is the job, and what it
# prints is the message to Now. Hermes runs only scripts from its own scripts folder. A failed
# run is reported to Homelab, which does not buzz.
mkdir -p "$HERMES_HOME/scripts" && cp "$src/task-reminders.py" "$HERMES_HOME/scripts/" || failed=1
deliver=matrix
if [ -n "$MATRIX_ROOM_NOW" ]; then deliver="matrix:$MATRIX_ROOM_NOW"; fi
$hermes cron remove task-reminders >/dev/null 2>&1
$hermes cron create "*/30 8-21 * * *" --name task-reminders --script task-reminders.py --no-agent \
  --timezone "$zone" --deliver "$deliver" --failure-deliver "matrix:$MATRIX_ROOM_HOMELAB" || failed=1
echo task-reminders >> "$mine"

$hermes cron list || failed=1
if [ "$failed" = 1 ]; then echo "ROUTINES SYNC FAILED: see the errors above"; fi
exit 0
