#!/bin/sh
# The Talos VM in UTM. utmctl only works inside the desktop session, never over
# ssh, so `up`, `stop`, `reboot` and `dongle-guard` are LaunchAgent bodies that
# ssh only kickstarts; `request-stop` is the ssh side of `stop`.
set -eu

here=$(cd "$(dirname "$0")" && pwd)
# Rendered from [vars] in mise.edge-mac.toml.
# shellcheck source=/dev/null
. "$here/config.env"
utmctl=/Applications/UTM.app/Contents/MacOS/utmctl
domain="gui/$(id -u)"
keepalive="$HOME/Library/LaunchAgents/dev.mise.edge-vm.plist"

status() { "$utmctl" status "$VM_NAME" 2>/dev/null || true; }
running() { pgrep -qf QEMULauncher; }

wait_for() {
	want=$1 tries=$2
	while [ "$tries" -gt 0 ]; do
		[ "$(status)" = "$want" ] && return 0
		sleep 2
		tries=$((tries - 1))
	done
	return 1
}

up() {
	pgrep -xq UTM || { open -gja UTM; sleep 10; }
	case "$(status)" in
	started | starting) return 0 ;;
	esac
	"$utmctl" start "$VM_NAME"
	wait_for started 60 || { echo "$VM_NAME did not start: $(status)" >&2; return 1; }
	echo "$(date '+%F %T') started $VM_NAME"
	# UTM reconnects the devices it has saved; this covers the case where it
	# does not, and fails harmlessly when it already has.
	sleep 5
	"$utmctl" usb connect "$VM_NAME" "$USB_DEVICE" || true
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

request_stop() {
	running || return 0
	launchctl kickstart "$domain/dev.mise.edge-vm-stop"
	tries=75
	while running && [ "$tries" -gt 0 ]; do
		sleep 2
		tries=$((tries - 1))
	done
	! running || { echo "$VM_NAME is still running: see ~/Library/Logs/edge-mac.log" >&2; return 1; }
}

# An agent, not ssh: a detached process does not outlive an ssh session with a
# terminal, and from the tailnet the route here drops with the VM. `shutdown`
# rather than asking System Events: that waits for an unlocked session and any
# app (FaceTime) can veto it. The sudoers rule comes from the final hook.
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

# While the dongle is moved to another VM, production Zigbee is down and only
# a replug brings it back by hand. Armed by `dongle:guard`: at the deadline in
# $guard, unless `dongle:unguard` removed it, restart the Mac when production's
# Zigbee2MQTT bridge is not online. A restart is the one way back that needs
# no replug: at boot `up` starts the VM and connects the dongle.
guard="$HOME/Library/Application Support/edge-mac/dongle-guard"
dongle_guard() {
	[ -f "$guard" ] || return 0
	echo "$(date '+%F %T') dongle guard armed until $(date -r "$(cat "$guard")" '+%T')"
	while [ -f "$guard" ] && [ "$(date +%s)" -lt "$(cat "$guard")" ]; do
		sleep 30
	done
	[ -f "$guard" ] || { echo "$(date '+%F %T') dongle guard disarmed"; return 0; }
	for _ in 1 2; do
		if /usr/bin/python3 "$here/zigbee-online.py" "$MQTT_HOST"; then
			rm -f "$guard"
			echo "$(date '+%F %T') dongle guard: production Zigbee is online, nothing to do"
			return 0
		fi
		sleep 60
	done
	rm -f "$guard"
	echo "$(date '+%F %T') dongle guard: production Zigbee still offline, restarting the Mac"
	reboot
}

case "${1:-}" in
up | stop | reboot) "$1" ;;
request-stop) request_stop ;;
dongle-guard) dongle_guard ;;
*) echo "usage: $0 up|stop|reboot|request-stop|dongle-guard" >&2; exit 2 ;;
esac
