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
over ssh: `mise run //hosts/edge-mac:apply` packs the directory, installs the
caller's mise as `~/.local/bin/mise` for the collector, and applies
`mise.edge-mac.toml`. The Mac needs no checkout. `diff` shows what `apply`
would change.

| In `mise.edge-mac.toml`  | What it does                                                                                                               |
| ------------------------ | -------------------------------------------------------------------------------------------------------------------------- |
| packages                 | UTM and BlueBubbles, pinned to a GitHub release                                                                            |
| macOS power settings     | No idle sleep, display off after five minutes, wake for network access                                                     |
| macOS defaults           | UTM stays open, keeps the Mac awake and powers the VM down on quit; lock after a minute; no automatic macOS installs       |
| macOS host checks        | FileVault is off, the desktop user logs in automatically, and the screen locks with a password                             |
| agent `edge-vm`          | Every minute: start the VM if it is not running (UTM reconnects the dongle it has saved)                                   |
| agent `edge-reboot`      | On demand, kickstarted over ssh: quit UTM (powers the VMs down), then restart the Mac                                      |
| `~/bluebubbles.yml`      | BlueBubbles settings: headless, no updater, Private API; applied at its next start                                         |
| agent `bluebubbles`      | Keeps BlueBubbles open                                                                                                     |
| agent `miroir-collector` | Every five minutes: send new messages and attachments to [Miroir](#miroir-collector)                                       |
| `/etc/hosts` block       | Miroir and its bucket resolve to main's internal gateway, without changing the Mac's DNS                                   |
| authorized key           | The Proton Pass key, and no other                                                                                          |
| sshd drop-in             | Key-only login                                                                                                             |
| `final` hook             | Keep the Mac awake with the lid closed; install a validated sudoers rule for `reboot`; route Miroir; install the collector |
| `[doctor.checks]`        | Check the lid-closed override, the reboot rule and the running services                                                    |

No script is installed: the agents and `vm:stop` call `utmctl` and
`osascript` directly. Both work over ssh once macOS allows ssh to control UTM
(Once by hand, step 6). Quitting UTM is the clean stop: its quit policy powers
the VMs down first, and cancels the quit with an alert on the Mac if they are
still up after 45 seconds. Restarting the Mac stays an agent that ssh only
kickstarts: from the tailnet the ssh session drops with the VM, and a detached
process does not outlive an ssh session.

| Task      | What it does                                                                     |
| --------- | -------------------------------------------------------------------------------- |
| `check`   | Reports macOS settings and host checks, then runs the service checks             |
| `logs`    | The end of the Mac's log of VM starts and agent errors                           |
| `diff`    | What `apply` would change                                                        |
| `apply`   | Applies `mise.edge-mac.toml`, unattended                                         |
| `vm:stop` | Quits UTM, which stops the VMs cleanly; `apply` or a login starts them again     |
| `reboot`  | Stops the VM cleanly, then restarts the Mac; returns at once, allow five minutes |
| `ssh`     | A shell on the Mac, or `mise run //hosts/edge-mac:ssh -- <command>`              |

From the tailnet (a Paseo pod), the route to this Mac is the subnet router
inside the VM: while the VM is down, only a machine on the Mac's own LAN
reaches it. The machine running the tasks needs mise 2026.11.16 or newer for
[native power settings and host checks](https://mise.jdx.dev/bootstrap/macos-host.html).
Remote bootstrap stages the caller's mise version on the Mac.

## ssh

The tasks get the Mac from the Proton Pass item `edge-mac` (vault
`Automation General`): its `destination` field (`user@host`) as the mise secret
`EDGE_MAC`, its `sudo-password` field as `EDGE_MAC_SUDO_PASSWORD`, and its ssh
key from the Proton Pass ssh agent. `apply` hands the password to sudo on the
Mac (`--sudo-askpass`), so it needs no terminal. Whoever can read that vault,
a Paseo pod included, can run anything as root on the Mac. A workstation
already runs that agent; on a pod the hidden `ssh:agent` task starts one. No
`~/.ssh/config` entry and no key file anywhere.

`apply` makes the Proton Pass key the only one in the user's
`authorized_keys` (`[bootstrap.ssh.authorized_keys]`, exact mode) and turns
password login off, in the same run. On a Mac that does not have the key yet,
the first `apply` asks for the account password on each ssh connection it
opens; after it, the key works. To change keys, declare both, `apply`, switch
the agent to the new key, then drop the old one and `apply` again: mise refuses
to remove the key the session logged in with.

## Once, by hand

`apply` and `check` report the FileVault, auto-login and screen lock
requirements but do not set them. The steps here still need a person.

1. FileVault off, then Users & Groups → automatically log in. UTM and
   BlueBubbles are GUI apps, so both only start inside a login session.
2. Sharing → Remote Login, and Screen Sharing for the prompt below. Put the
   account password in the `edge-mac` item's hidden field `sudo-password`.
3. Lock Screen → require password immediately after the screen saver starts.
4. A firmware password (`sudo firmwarepasswd -setpasswd`), so the unencrypted
   disk cannot be read from Recovery or Target Disk Mode.
5. BlueBubbles: sign Messages in, grant the app Full Disk Access and
   Accessibility.
6. Let ssh and the agents control UTM: run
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

## Miroir collector

The [collector](https://github.com/h-wb/miroir/tree/main/collector) reads
Messages and delivers to the connection `messages`, the one the MacBook used
before. Its token and
Miroir's zone are fields `miroir-token` and `miroir-zone` of the `edge-mac`
item. `apply` forwards them to the Mac (`[bootstrap.remote.forward]`), which
writes them only into `~/.config/miroir-collector`, readable by its owner. The
pin is in that folder's `mise.toml`, written by `apply`; the agent runs the
collector with `mise x` there.

The Mac reaches Miroir's gateway, `192.168.1.202`, through the edge node: the
`final` hook adds it as an additional route of the `Wi-Fi` service, which macOS
keeps across restarts. Main's subnet router advertises that address and accepts
the edge LAN's route; the tailnet policy lets only this Mac (`192.168.18.5`;
keep it with a DHCP reservation) reach it, on `443`. A router whose state
predates `--accept-routes` needs it once by hand, since containerboot passes
`TS_EXTRA_ARGS` only at first login:

```sh
kubectl exec -n network deploy/tailscale -- tailscale --socket=/tmp/tailscaled.sock set --accept-routes
```

Once:

1. Put the `messages` connection's delivery token (Settings → Data delivery)
   in the `edge-mac` item's field `miroir-token`, with the zone in
   `miroir-zone`.
2. `mise run //hosts/edge-mac:apply`.
3. Only if the log shows the Messages database unreadable: on the Mac,
   Privacy & Security → Full Disk Access, add `~/.local/bin/mise`
   (Cmd-Shift-G). The collector inherits it. Add it again if a mise upgrade
   drops the grant.
4. `mise run //hosts/edge-mac:check` after five minutes; the log is
   `~/Library/Logs/miroir-collector.log`.

To upgrade the collector, change the pin in the `mise.toml` content and
`apply`.

## Upgrading an app

Change `version` and `sha256`, and verify that `url` resolves to the intended
release tag. UTM 5.0.9 uses the reissued `v5.0.9-2` DMG.

- UTM: run from the Mac's LAN, not through the VM's tailnet route. Run
  `mise run //hosts/edge-mac:vm:stop`, then
  `mise run //hosts/edge-mac:apply`. It reloads the agent, which opens the new
  UTM and starts the VM. Run `mise run //hosts/edge-mac:check` and confirm
  Zigbee2MQTT is back online.
- BlueBubbles, or a change to `~/bluebubbles.yml`: `apply`, then
  `mise run //hosts/edge-mac:ssh -- killall BlueBubbles`.
  The agent reopens it within a minute.
