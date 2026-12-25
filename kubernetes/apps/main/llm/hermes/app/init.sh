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

# Hermes reads the skills block from its own config file only, so copy it from the managed one
# (upstream #90040). Drops any stt block an older version of this script copied there.
# Plain awk: the image's Python has no YAML module outside the hermes command.
own="$HERMES_HOME/config.yaml"
touch "$own"
{
  awk '/^(skills|stt):/ {skip = 1; next} skip && /^[^ \t]/ {skip = 0} !skip' "$own"
  awk '/^skills:/ {keep = 1; print; next} keep && /^[^ \t]/ {keep = 0} keep' /etc/hermes/config.yaml
} > "$own.new" && cat "$own.new" > "$own" && rm "$own.new" || failed=1

# Without a speech-to-text choice in its own config, Hermes ignores the managed stt block and asks
# for a Nous sign-in (upstream #171794). One unlocked key; the settings stay managed.
$hermes config set stt.backend openai || failed=1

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
