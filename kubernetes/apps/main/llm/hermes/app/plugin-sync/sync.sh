#!/bin/sh
# Writes the Memini Hermes plugin and Mistral's vibe-acp, both pinned, to the shared volume
# that each Hermes pod mounts read-only ($HERMES_HOME/plugins/memini, /opt/vibe-acp). The agent
# pods never fetch them themselves: their egress has no GitHub.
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

# vibe-acp, the Vibe provider's agent (../vibe/): Mistral's own build, a directory of about
# 450 MB. Replaced in place, as the pods mount this directory by subPath; skipped when current.
vibe=/plugins/vibe-acp
mkdir -p "$vibe"
if [ "$(cat "$vibe/.version" 2>/dev/null)" = "$VIBE_ACP_VERSION" ]; then
  echo "vibe-acp $VIBE_ACP_VERSION already in place"
  exit 0
fi
curl -fsSLo /tmp/vibe-acp.tar.gz \
  "https://github.com/mistralai/mistral-vibe/releases/download/v$VIBE_ACP_VERSION/vibe-acp-linux-x86_64-$VIBE_ACP_VERSION.tar.gz"
echo "$VIBE_ACP_SHA256  /tmp/vibe-acp.tar.gz" | sha256sum -c -
rm -rf /plugins/.vibe-acp-new
mkdir /plugins/.vibe-acp-new
tar -xzf /tmp/vibe-acp.tar.gz -C /plugins/.vibe-acp-new
rm -f /tmp/vibe-acp.tar.gz
test -x /plugins/.vibe-acp-new/vibe-acp
find "$vibe" -mindepth 1 -maxdepth 1 -exec rm -rf {} +
mv /plugins/.vibe-acp-new/* "$vibe"/
rmdir /plugins/.vibe-acp-new
# Contents only: kubelet may have made the directory itself (see above).
chmod -R a+rX,go-w "$vibe"/*
echo "$VIBE_ACP_VERSION" > "$vibe/.version"
echo "vibe-acp $VIBE_ACP_VERSION written"
