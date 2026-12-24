#!/bin/sh
# Writes the Memini, Vory push and Hermes Mobile plugins, all pinned, to the shared volume
# that each Hermes pod mounts read-only ($HERMES_HOME/plugins/<name>). The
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

# hermes-mobile-app-connector, the official Hermes Mobile app's pairing and push: every file
# listed in mobile-connector.sha256 (the plugin without its tests), checked, then swapped in.
base="https://raw.githubusercontent.com/NousResearch/hermes-official-plugins/$MOBILE_CONNECTOR_REF/hermes-mobile-app-connector"
mkdir /tmp/mobile
while read -r _sum path; do
  mkdir -p "/tmp/mobile/$(dirname "$path")"
  curl -fsSLo "/tmp/mobile/$path" "$base/$path"
done < /scripts/mobile-connector.sha256
(cd /tmp/mobile && sha256sum -c /scripts/mobile-connector.sha256)
mkdir -p /plugins/hermes-mobile-app-connector
find /plugins/hermes-mobile-app-connector -mindepth 1 -delete
cp -R /tmp/mobile/. /plugins/hermes-mobile-app-connector/
chmod -R a+rX,go-w /plugins/hermes-mobile-app-connector
echo "hermes-mobile-app-connector $MOBILE_CONNECTOR_REF written"

# Plugins no longer shipped (hermex-push, and vibe-acp, 450 MB), cleared from the volume.
rm -rf /plugins/hermex-push /plugins/vibe-acp
