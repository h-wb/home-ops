#!/bin/sh
# Runs before the assistant starts. Hermes owns its routines, SOUL.md, schedules and plugins on
# its data volume; this only sets up what it cannot read from the managed config.
# Never fails the pod: a broken step must not keep the assistant down, so read this log.
# Flux substitutes dollar-brace references in this file, so it uses only plain $VAR forms.
hermes=/opt/hermes/bin/hermes
failed=0
mkdir -p "$HERMES_HOME/scripts"

# No bundled skills: writes the marker that stops seeding and removes the untouched ones.
$hermes skills opt-out --remove --yes || failed=1

# Hermes reads the skills and stt blocks from its own config file only (stt since v1.1: without
# it, speech-to-text asks for a Nous sign-in), so copy them from the managed one.
# Plain awk: the image's Python has no YAML module outside the hermes command.
own="$HERMES_HOME/config.yaml"
touch "$own"
{
  awk '/^(skills|stt):/ {skip = 1; next} skip && /^[^ \t]/ {skip = 0} !skip' "$own"
  awk '/^(skills|stt):/ {keep = 1; print; next} keep && /^[^ \t]/ {keep = 0} keep' /etc/hermes/config.yaml
} > "$own.new" && cat "$own.new" > "$own" && rm "$own.new" || failed=1

# The task-reminders and moment jobs' scripts, versioned here: Hermes runs scripts only from
# its own scripts folder.
cp /opt/hermes-init/task-reminders.py /opt/hermes-init/moment-gate.py "$HERMES_HOME/scripts/" || failed=1

# On an empty volume, the plugins Hermes needs before its first start. Memini with
# --no-enable: the managed memory.provider selects it and --enable would write that locked key.
seed() {
  [ -f "$HERMES_HOME/plugins/$1/plugin.yaml" ] && return 0
  $hermes plugins install "$2" "$3" --yes-deps || failed=1
}
seed memini https://github.com/eleboucher/memini-hermes --no-enable
seed hermes-mobile-app-connector hermes-mobile-app-connector --enable
seed hermes-mobile-voice hermes-mobile-voice --no-enable

if [ "$failed" = 1 ]; then echo "HERMES INIT FAILED: see the errors above"; fi
exit 0
