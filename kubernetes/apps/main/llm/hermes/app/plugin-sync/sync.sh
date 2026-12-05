#!/bin/sh
# Writes the Memini Hermes plugin and Mistral's vibe-acp, both pinned, to the shared volume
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
