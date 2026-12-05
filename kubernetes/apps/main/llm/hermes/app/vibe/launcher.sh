#!/bin/sh
# Starts vibe-acp for the Vibe provider (__init__.py) with an empty environment: Hermes hands
# its children its LLM keys and the pod's closed proxy, and Vibe needs neither. Vibe reads its
# key from $VIBE_HOME/.env, linked to the hermes-vibe Secret, and gets config.toml afresh on
# each start, so nothing it writes back outlives the call.
# Flux substitutes dollar-brace references in this file, so it uses only plain $VAR forms.
set -eu
vibe_home=/data/hermes/vibe/home
mkdir -p "$vibe_home"
cp /data/hermes/plugins/model-providers/vibe/config.toml "$vibe_home/config.toml"
ln -sf /run/secrets/vibe/.env "$vibe_home/.env"
# Session copies Vibe kept before config.toml turned its logging off.
rm -rf "$vibe_home/logs/session"
exec env -i HOME=/data/hermes/vibe VIBE_HOME="$vibe_home" PATH=/usr/bin:/bin LANG=C.UTF-8 \
  /opt/vibe-acp/vibe-acp "$@"
