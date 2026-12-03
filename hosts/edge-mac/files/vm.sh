#!/bin/sh
# The Talos VM in UTM. `up` and `reboot` are LaunchAgent bodies; `stop` also
# runs over ssh (utmctl works there once ssh may control UTM, README).
set -eu

here=$(cd "$(dirname "$0")" && pwd)
# Rendered from [vars] in mise.edge-mac.toml.
# shellcheck source=/dev/null
. "$here/config.env"
utmctl=/Applications/UTM.app/Contents/MacOS/utmctl
domain="gui/$(id -u)"
keepalive="$HOME/Library/LaunchAgents/dev.mise.edge-vm.plist"

status() { "$utmctl" status "$VM_NAME" 2>/dev/null || true; }

wait_for() {
	want=$1 tries=$2
	while [ "$tries" -gt 0 ]; do
		[ "$(status)" = "$want" ] && return 0
		sleep 2
		tries=$((tries - 1))
	done
	return 1
}

# utmctl opens UTM when it is closed. `start` fails on a running VM, so check
# first; UTM reconnects the dongle it has saved for the VM.
up() {
	case "$(status)" in
	started | starting) return 0 ;;
	esac
	"$utmctl" start "$VM_NAME"
	echo "$(date '+%F %T') started $VM_NAME"
}

# Boots out the keep-alive agent first or it would start the VM again; apply
# or the next login loads it back.
stop() {
	launchctl bootout "$domain/dev.mise.edge-vm" 2>/dev/null || true
	[ "$(status)" = stopped ] && return 0
	"$utmctl" stop "$VM_NAME" --request
	wait_for stopped 90 && return 0
	echo "$VM_NAME ignored the shutdown request, forcing" >&2
	"$utmctl" stop "$VM_NAME"
	wait_for stopped 30
}

# An agent, not ssh: from the tailnet the route here drops with the VM, and a
# detached process does not outlive an ssh session. `shutdown` rather than
# asking System Events: that waits for an unlocked session and any app
# (FaceTime) can veto it. The sudoers rule comes from the final hook.
reboot() {
	# Without the rule this must fail here, while the VM is still up.
	sudo -n -l /sbin/shutdown -r now >/dev/null
	echo "$(date '+%F %T') restarting: stopping $VM_NAME first"
	stop
	sudo -n /sbin/shutdown -r now || {
		launchctl bootstrap "$domain" "$keepalive"
		return 1
	}
}

case "${1:-}" in
up | stop | reboot) "$1" ;;
*) echo "usage: $0 up|stop|reboot" >&2; exit 2 ;;
esac
