#!/bin/sh
# Runs before the assistant starts. Hermes owns its routines, SOUL.md, schedules and plugins on
# its data volume; this only sets up what it cannot read from the managed config.
# Never fails the pod: a broken step must not keep the assistant down, so read this log.
# Flux substitutes dollar-brace references in this file, so it uses only plain $VAR forms.
# shellcheck disable=SC2329 # the step functions are called through step()
hermes=/opt/hermes/bin/hermes
own="$HERMES_HOME/config.yaml"
failed=0

# Runs one named step and records a failure without stopping the others.
step() {
  name=$1
  shift
  echo "init: $name"
  "$@" || { echo "init: $name FAILED"; failed=1; }
}

## Setup

# Writes the marker that stops seeding bundled skills and removes the untouched ones.
no_bundled_skills() {
  $hermes skills opt-out --remove --yes
}

# Hermes runs the versioned moment gate only from its own scripts folder.
copy_scripts() {
  mkdir -p "$HERMES_HOME/scripts" &&
    cp /opt/hermes-init/moment-gate.py "$HERMES_HOME/scripts/"
}

# Installs a plugin missing from the volume (a new volume); the apps install and update the rest.
seed() {
  [ -f "$HERMES_HOME/plugins/$1/plugin.yaml" ] && return 0
  $hermes plugins install "$2" "$3" --yes-deps
}

## Upstream workarounds
# Each starts with a "workaround:" line naming the upstream issue; the Renovate review of a
# Hermes upgrade looks for them (.kritika/renovate.md). Delete the step once a release fixes it.

# workaround: NousResearch/hermes-agent#90040
# Skill discovery reads only Hermes's own config.yaml, so copy the managed skills block there.
# Also drops the stt block an older version of this script copied. Plain awk: the image's Python
# has no YAML module outside the hermes command.
copy_skills_config() {
  touch "$own" &&
    {
      awk '/^(skills|stt):/ {skip = 1; next} skip && /^[^ \t]/ {skip = 0} !skip' "$own"
      awk '/^skills:/ {keep = 1; print; next} keep && /^[^ \t]/ {keep = 0} keep' /etc/hermes/config.yaml
    } >"$own.new" && cat "$own.new" >"$own" && rm "$own.new"
}

# workaround: NousResearch/hermes-agent#171794
# The speech-to-text choice is read only from Hermes's own config.yaml; without it Hermes ignores
# the managed stt block and asks for a Nous sign-in. stt.backend is not managed, so it is writable.
pick_stt() {
  $hermes config set stt.backend openai
}

step "no bundled skills" no_bundled_skills
step "copy skills config" copy_skills_config
step "pick speech-to-text" pick_stt
step "copy scripts" copy_scripts
# Free incomplete package generations before installing; lazy installs are disabled.
step "collect stale package environments" "$hermes" pm gc
step "Firecrawl extra" "$hermes" pm install --extra firecrawl
# Memini with --no-enable: the managed memory.provider selects it, and --enable would write that
# locked key.
step "plugin memini" seed memini https://github.com/eleboucher/memini-hermes --no-enable
step "plugin hermes-mobile-app-connector" seed hermes-mobile-app-connector hermes-mobile-app-connector --enable
step "plugin hermes-mobile-voice" seed hermes-mobile-voice hermes-mobile-voice --no-enable

if [ "$failed" = 1 ]; then echo "HERMES INIT FAILED: see the errors above"; fi
exit 0
