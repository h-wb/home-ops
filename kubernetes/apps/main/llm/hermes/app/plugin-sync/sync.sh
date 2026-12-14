#!/bin/sh
# Writes the Memini, Hermex push and Vory push Hermes plugins and Mistral's vibe-acp, all pinned, to the shared volume
# that each Hermes pod mounts read-only ($HERMES_HOME/plugins/memini, /opt/vibe-acp). The
# agent pods never fetch them themselves: their egress has no GitHub.
# Flux substitutes dollar-brace references in this file, so it uses only plain $VAR forms.
set -eu
base="https://raw.githubusercontent.com/eleboucher/memini-hermes/$MEMINI_PLUGIN_REF"
curl -fsSLo /tmp/plugin.py "$base/__init__.py"
curl -fsSLo /tmp/plugin.yaml "$base/plugin.yaml"
echo "$MEMINI_PLUGIN_SHA256  /tmp/plugin.py" | sha256sum -c -
echo "$MEMINI_PLUGIN_YAML_SHA256  /tmp/plugin.yaml" | sha256sum -c -
mkdir -p /plugins/memini
cp /tmp/plugin.py /plugins/memini/__init__.py
cp /tmp/plugin.yaml /plugins/memini/plugin.yaml
# The directory may predate this Job (kubelet creates subPath mount points), so set files only.
chmod a+r,go-w /plugins/memini/__init__.py /plugins/memini/plugin.yaml
echo "memini plugin $MEMINI_PLUGIN_REF written"

# hermex-push, the Hermex app's push plugin: its plugin/ folder, emptied and refilled in place.
curl -fsSLo /tmp/hermex-push.tar.gz "https://codeload.github.com/uzairansaruzi/hermex-push/tar.gz/$HERMEX_PUSH_REF"
echo "$HERMEX_PUSH_SHA256  /tmp/hermex-push.tar.gz" | sha256sum -c -
mkdir /tmp/hermex-push
tar -xzf /tmp/hermex-push.tar.gz -C /tmp/hermex-push
push="/tmp/hermex-push/hermex-push-$HERMEX_PUSH_REF/plugin"
rm -rf "$push/hermex_push_tests"
mkdir -p /plugins/hermex-push
find /plugins/hermex-push -mindepth 1 -delete
cp -R "$push/." /plugins/hermex-push/
chmod -R a+rX,go-w /plugins/hermex-push
echo "hermex-push plugin $HERMEX_PUSH_REF written"

# vory-push, the Vory app's push plugin: three files, emptied and refilled in place. The
# app can push a newer copy over the dashboard; the read-only mount keeps this pin instead.
base="https://raw.githubusercontent.com/vory-dev/vory/$VORY_PUSH_REF/server/hermes-push/plugin/vory-push"
mkdir /tmp/vory-push
curl -fsSLo /tmp/vory-push/__init__.py "$base/__init__.py"
curl -fsSLo /tmp/vory-push/hermes_push.py "$base/hermes_push.py"
curl -fsSLo /tmp/vory-push/plugin.yaml "$base/plugin.yaml"
echo "$VORY_PUSH_INIT_SHA256  /tmp/vory-push/__init__.py" | sha256sum -c -
echo "$VORY_PUSH_SHA256  /tmp/vory-push/hermes_push.py" | sha256sum -c -
echo "$VORY_PUSH_YAML_SHA256  /tmp/vory-push/plugin.yaml" | sha256sum -c -
mkdir -p /plugins/vory-push
find /plugins/vory-push -mindepth 1 -delete
cp /tmp/vory-push/__init__.py /tmp/vory-push/hermes_push.py /tmp/vory-push/plugin.yaml /plugins/vory-push/
chmod -R a+rX,go-w /plugins/vory-push
echo "vory-push plugin $VORY_PUSH_REF written"

# vibe-acp, the Vibe provider's agent (../vibe/): Mistral's build, a 450 MB directory. Hermes
# mounts it by subPath, so it is emptied and refilled in place; skipped when already current.
vibe=/plugins/vibe-acp
if [ "$(cat "$vibe/.version" 2>/dev/null)" != "$VIBE_ACP_VERSION" ]; then
  curl -fsSLo /tmp/vibe-acp.tar.gz "https://github.com/mistralai/mistral-vibe/releases/download/v$VIBE_ACP_VERSION/vibe-acp-linux-x86_64-$VIBE_ACP_VERSION.tar.gz"
  echo "$VIBE_ACP_SHA256  /tmp/vibe-acp.tar.gz" | sha256sum -c -
  mkdir /tmp/vibe-acp
  tar -xzf /tmp/vibe-acp.tar.gz -C /tmp/vibe-acp
  mkdir -p "$vibe"
  find "$vibe" -mindepth 1 -delete
  cp -R /tmp/vibe-acp/. "$vibe"/
  echo "$VIBE_ACP_VERSION" > "$vibe/.version"
fi
echo "vibe-acp $VIBE_ACP_VERSION in place"
