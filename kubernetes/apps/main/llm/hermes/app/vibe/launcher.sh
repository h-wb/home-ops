#!/bin/sh
# Starts Mistral's vibe-acp for the Vibe provider (__init__.py), with an empty environment:
# Hermes passes its children its LLM keys and the pod's closed proxy, and Vibe needs neither.
# Vibe reads its key from $VIBE_HOME/.env, a link to the hermes-vibe Secret, so the key is
# never on a command line. Its config (config.toml here) is copied in each start, so a
# setting Vibe writes back does not outlive the call.
# Flux substitutes dollar-brace references in this file, so it uses only plain $VAR forms.
set -eu
vibe_home=/data/hermes/vibe/home
mkdir -p "$vibe_home"
cp /data/hermes/plugins/model-providers/vibe/config.toml "$vibe_home/config.toml"
ln -sf /run/secrets/vibe/.env "$vibe_home/.env"
exec env -i \
  HOME=/data/hermes/vibe \
  VIBE_HOME="$vibe_home" \
  PATH=/usr/bin:/bin \
  LANG=C.UTF-8 \
  /opt/vibe-acp/vibe-acp "$@"
