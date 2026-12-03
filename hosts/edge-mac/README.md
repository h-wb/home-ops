---
area: "[[Homelab]]"
categories:
  - "[[Resources]]"
reviewed: 2026-12-04
summary: How the Mac that hosts the edge node's VM is set up from this directory, reached over ssh, checked and upgraded.
topics:
  - "[[Cluster]]"
  - "[[Home hub]]"
created: 2026-11-16T22:05
---

# Edge Mac

The Intel Mac that hosts the [edge node](../../talos/edge/README.md): Talos runs as a UTM VM with the
Zigbee dongle passed through, next to the BlueBubbles server. This directory
makes the Mac come back on its own after a restart.

It is a [mise bootstrap](https://mise.jdx.dev/bootstrap.html) project pushed
over ssh: `mise run //hosts/edge-mac:apply` packs the directory, stages mise on
the Mac for the run and applies `mise.edge-mac.toml`. The Mac needs no checkout
and no mise of its own. `diff` shows what `apply` would change.

| In `mise.edge-mac.toml` | What it does                                                                                                         |
| ----------------------- | -------------------------------------------------------------------------------------------------------------------- |
| packages                | UTM and BlueBubbles, pinned to a GitHub release                                                                      |
| macOS power settings    | No idle sleep, display off after five minutes, wake for network access and restart after power loss                  |
| macOS defaults          | UTM stays open, keeps the Mac awake and powers the VM down on quit; lock after a minute; no automatic macOS installs |
| macOS host checks       | FileVault is off and the desktop user is set to log in automatically                                                 |
| agent `edge-vm`         | Every minute: start the VM if it is not running (UTM reconnects the dongle it has saved)                             |
| agent `edge-reboot`     | On demand, kickstarted over ssh: stop the VM cleanly, then restart the Mac                                           |
| agent `bluebubbles`     | Keeps BlueBubbles open                                                                                               |
| sshd drop-in            | Key-only login                                                                                                       |
| `final` hook            | Keep the Mac awake with the lid closed; install a validated sudoers rule for `reboot`                                |
| `[doctor.checks]`       | Check the lid-closed override, SSH, the reboot rule and the running services                                         |

`files/vm.sh` is installed to `/usr/local/libexec/edge-mac`; the VM name is a
`[var]`. `utmctl` works over ssh once macOS allows ssh to control UTM (Once by
hand, step 7), so `vm:stop` runs it directly. Restarting the Mac stays a
LaunchAgent that ssh only kickstarts: from the tailnet the ssh session drops
with the VM, and a detached process does not outlive an ssh session.

| Task        | What it does                                                                     |
| ----------- | -------------------------------------------------------------------------------- |
| `check`     | Reports macOS settings and host checks, then runs the service checks             |
| `logs`      | The end of the Mac's log of VM starts, stops and restarts                        |
| `diff`      | What `apply` would change                                                        |
| `apply`     | Applies `mise.edge-mac.toml`; asks for sudo on the Mac                           |
| `vm:stop`   | Stops the VM cleanly; `apply` or a login starts it again                         |
| `reboot`    | Stops the VM cleanly, then restarts the Mac; returns at once, allow five minutes |
| `ssh`       | A shell on the Mac, or `mise run //hosts/edge-mac:ssh -- <command>`              |
| `ssh:setup` | Installs the ssh key on a Mac that does not have it yet                          |

From the tailnet (a Paseo pod), the route to this Mac is the subnet router
inside the VM: while the VM is down, only a machine on the Mac's own LAN
reaches it. The machine running the tasks needs mise 2026.11.16 or newer for
[native power settings and host checks](https://mise.jdx.dev/bootstrap/macos-host.html).
Remote bootstrap stages the caller's mise version on the Mac.

## ssh

The tasks get the Mac from the Proton Pass item `edge-mac` (vault
`Automation General`): its `destination` field (`user@host`) as the mise secret
`EDGE_MAC`, and its ssh key from the Proton Pass ssh agent. A workstation
already runs that agent; on a pod the hidden `ssh:agent` task starts one. No
`~/.ssh/config` entry and no key file anywhere.

`apply` leaves the Mac's sshd key-only and depends on `ssh:verify`, so it never
runs before a key login works. On a Mac that does not have the key yet,
`ssh:setup` copies it with `ssh-copy-id`, the one time the account password is
typed over ssh. `sudo` on the Mac still asks for the password.

## Once, by hand

`apply` and `check` report the FileVault and auto-login requirements but do
not set them. The steps here still need a person.

1. FileVault off, then Users & Groups → automatically log in. UTM and
   BlueBubbles are GUI apps, so both only start inside a login session.
2. Sharing → Remote Login, and Screen Sharing for the prompt below. Then
   `ssh:setup` from the workstation.
3. Lock Screen → require password immediately after the screen saver starts.
4. A firmware password (`sudo firmwarepasswd -setpasswd`), so the unencrypted
   disk cannot be read from Recovery or Target Disk Mode.
5. BlueBubbles: sign Messages in, grant the app Full Disk Access and
   Accessibility.
6. Turn off BlueBubbles' own auto-update: the pin here is its only updater.
7. Let ssh and the agents control UTM: run
   `mise run //hosts/edge-mac:ssh -- "osascript -e 'tell application \"UTM\" to get name of virtual machines'"`
   and, after the first `apply`, approve each "control UTM" prompt on the
   Mac's screen. A prompt denied once does not come back: allow it under
   Privacy & Security → Automation. Without it `utmctl` fails with error
   -1743. `apply` has to run while that user is logged in at the desktop:
   LaunchAgents only load into a live login session.

## First apply

mise takes over a manually installed app only when it is identical to the
pinned release; otherwise `apply` stops at the packages step with `cannot
adopt`. A hand-installed UTM 4.7.5 will not match the 5.0.9 pin. A BlueBubbles
that has updated itself also differs: its updater uses another archive than
the release's `.dmg`. If adoption fails, quit the app, move it out of
`/Applications` under a name not ending in `.app`, and apply again (for UTM,
shut the VM down first). The VMs
(`~/Library/Containers/com.utmapp.UTM`) and the BlueBubbles data
(`~/Library/Application Support/bluebubbles-server`) are not in the bundle.
A replaced app may need its permissions granted again.

The power settings and lid-closed override make Amphetamine redundant. The
override stays in the `final` hook because `SleepDisabled` is reported by
`pmset -g`, not by `pmset -g custom` (the output mise compares).

## Upgrading an app

Change `version` and `sha256`, and verify that `url` resolves to the intended
release tag. UTM 5.0.9 uses the reissued `v5.0.9-2` DMG.

- UTM: run from the Mac's LAN, not through the VM's tailnet route. Run
  `mise run //hosts/edge-mac:vm:stop`, then
  `mise run //hosts/edge-mac:ssh -- killall UTM`, then
  `mise run //hosts/edge-mac:apply`. It reloads the agent, which opens the new
  UTM and starts the VM. Run `mise run //hosts/edge-mac:check` and confirm
  Zigbee2MQTT is back online. UTM 5's quit policy requests a clean Talos
  shutdown when UTM quits.
- BlueBubbles: `apply`, then `mise run //hosts/edge-mac:ssh -- killall BlueBubbles`.
  The agent reopens it within a minute.
