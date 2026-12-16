#!/bin/sh
# Runs before the assistant starts. Hermes owns its routines, its SOUL.md and its schedules:
# they live on its data volume and are changed there, from chat, Vory or the dashboard, and
# its backups are their only copy. This only sets up what Hermes cannot read from the managed
# config, and refreshes the two scripts that stay versioned here.
# Never fails the pod: a broken step must not keep the assistant down, so read this log.
# Flux substitutes dollar-brace references in this file, so it uses only plain $VAR forms.
hermes=/opt/hermes/bin/hermes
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

# The sandbox SSH client key and pinned host key (Bitwarden `hermes-sandbox`, via the
# hermes-sandbox app's ExternalSecret, envFrom above). ssh refuses a group-readable
# identity file, so the key is materialized with 0600; Hermes's ssh reads ~/.ssh itself
# (HOME=$HERMES_HOME) with StrictHostKeyChecking=accept-new, which verifies the pinned
# known_hosts entry when present. Without the secret there is no ~/.ssh and the
# terminal/file tools stay off.
if [ -n "$SSH_PRIVATE_KEY" ]; then
  mkdir -p "$HERMES_HOME/.ssh" || failed=1
  printf '%s\n' "$SSH_PRIVATE_KEY" > "$HERMES_HOME/.ssh/id_ed25519" || failed=1
  chmod 600 "$HERMES_HOME/.ssh/id_ed25519" || failed=1
  if [ -n "$SSH_KNOWN_HOSTS" ]; then
    printf '%s\n' "$SSH_KNOWN_HOSTS" > "$HERMES_HOME/.ssh/known_hosts" || failed=1
    chmod 644 "$HERMES_HOME/.ssh/known_hosts" || failed=1
  fi
fi

# Code, not routines: the reminders script and the moment route's gate, run by the
# task-reminders and moment jobs. Hermes runs only scripts from its own scripts folder.
src=/opt/hermes-init
mkdir -p "$HERMES_HOME/scripts" || failed=1
cp "$src/task-reminders.py" "$src/moment-gate.py" "$HERMES_HOME/scripts/" || failed=1

# The Firecrawl client for web_extract: not in the image, and lazy installs are off. Built
# into a package generation on the data volume from PyPI (the only internet this pod
# reaches, networkpolicy.yaml); a no-op once current, rebuilt after an image upgrade.
$hermes pm install --extra firecrawl || failed=1

# The markers of the one-time install that used to live here; nothing reads them.
rm -f "$HERMES_HOME/.seeded-files" "$HERMES_HOME/.seeded-jobs"

$hermes cron list || failed=1
if [ "$failed" = 1 ]; then echo "HERMES INIT FAILED: see the errors above"; fi
exit 0
