---
area: "[[Homelab]]"
categories:
  - "[[Resources]]"
reviewed: 2026-12-03
summary: How the edge node runs the home hub as Talos Containers, how a change reaches it from Git, and how to look at it, restore it and rebuild it.
topics:
  - "[[Cluster]]"
  - "[[Home hub]]"
created: 2026-12-03T08:30
---

# Edge node

One Talos machine with no Kubernetes, at the second site: a UTM VM on the
[edge Mac](../../hosts/edge-mac/README.md). It runs the home hub (Home
Assistant, Mosquitto, Zigbee2MQTT on the Zigbee dongle) as
[Talos Containers](https://docs.siderolabs.com/talos/v1.15/reference/configuration/container/containerconfig),
which start from the node's own config: the house keeps working with no
internet and with the main cluster down.

Main does three things for it, all over the tailnet: it applies the node's
config from Git, receives its logs and metrics, and gives it a path to the
backup store.

```mermaid
flowchart LR
    git[This repo] -->|Flux| cj
    subgraph main[Main cluster]
        cj[talos-edge CronJob]
        prom[Prometheus]
        vl[VictoriaLogs]
        gatus[Gatus]
    end
    subgraph mac[Edge Mac, UTM]
        dongle([Zigbee dongle]) --- z2m
        subgraph node[Edge node, Talos]
            z2m[Zigbee2MQTT] <--> mq[Mosquitto] <--> ha[Home Assistant]
            ne[node-exporter] --> vec[Vector]
            bk[backup]
            ts[Tailscale router]
        end
    end
    nas[(Garage on the NAS)]
    cj -->|talosctl apply-config, every 10 min| node
    vec -->|metrics| prom
    vec -->|logs| vl
    bk -->|Kopia, hourly| nas
    gatus -.->|probes| node
```

## What is where

| Path                                                                                    | Holds                                                                      |
| --------------------------------------------------------------------------------------- | -------------------------------------------------------------------------- |
| [`machineconfig.yaml`](machineconfig.yaml)                                              | The machine: addresses, log destination, the dongle's udev rule, its image |
| [`containers/`](containers)                                                             | One file per container; `volumes.yaml` holds the apps' data volumes        |
| [`mise.toml`](mise.toml), [`fnox.toml`](fnox.toml)                                      | The workstation tasks, and the Bitwarden item they read                    |
| [`system-upgrade/talos-edge`](../../kubernetes/apps/main/system-upgrade/talos-edge/app) | On main: the CronJob that applies all of it, and its secret patches        |

| Address         | For                                                         |
| --------------- | ----------------------------------------------------------- |
| `192.168.18.44` | The node: the Talos API, the Zigbee2MQTT frontend on `8080` |
| `192.168.18.77` | Home Assistant, on `8123`                                   |
| `192.168.18.78` | Mosquitto, on `1883`                                        |

Nothing resolves a name on the edge LAN, so everything uses these addresses
(HOMEL-183). The node's Tailscale container routes that LAN to the tailnet.
The edge Mac routes `192.168.1.202`, main's internal gateway, through the node
to send Messages to Miroir; the tailnet policy lets only the Mac reach it, on `443`.

## How a change reaches the node

```mermaid
sequenceDiagram
    participant G as Git
    participant F as Flux on main
    participant C as CronJob talos-edge
    participant N as Edge node
    G->>F: merge
    F->>F: ConfigMap (these files) and Secret (patches from Bitwarden)
    loop every 10 minutes
        C->>N: talosctl apply-config
        N->>N: replace the containers whose config changed
    end
```

- The CronJob's argument list is what is on the node: a container taken off it
  is removed, and its data in `volumes.yaml` stays.
- A failed run raises `KubeJobFailed`. To run now:
  `kubectl -n system-upgrade create job --from=cronjob/talos-edge talos-edge-now`.
- A running container keeps the config file it started with: after a change
  to one, `mise run //talos/edge:restart <name>`, or change its
  ContainerConfig in the same PR (Vector has `CONFIG_REV` for this).

To add a container: write `containers/<name>.yaml` with a pinned image, list
it in the [ConfigMap](../../kubernetes/apps/main/system-upgrade/talos-edge/app/kustomization.yaml)
and the [CronJob's arguments](../../kubernetes/apps/main/system-upgrade/talos-edge/app/helmrelease.yaml),
and for secrets add a key to the [ExternalSecret](../../kubernetes/apps/main/system-upgrade/talos-edge/app/externalsecret.yaml)
listed right after it. `mise run //talos/edge:apply --dry-run` shows the
change before the merge. A Talos Container has one group, the host's network
or none, and no schedule; it must not depend on `time`, which never syncs
offline.

## Look at it

| Where                                      | What                                                               |
| ------------------------------------------ | ------------------------------------------------------------------ |
| VictoriaLogs                               | `host:edge`; a container is `talos-service:taloscontainers-<name>` |
| Prometheus                                 | `cluster="edge"`                                                   |
| Gatus, group `edge`                        | Home Assistant, Mosquitto, Zigbee2MQTT; `GatusEndpointDown`        |
| `mise run //talos/edge:status`             | The containers and their state                                     |
| `mise run //talos/edge:logs <name> [-f]`   | A container's logs                                                 |
| `mise run //talos/edge:restart <name>`     | Restarts a container                                               |
| `mise run //talos/edge:talosctl -- <args>` | Anything else; `-- dashboard` is the only console                  |

The tasks use `talosconfig` in this folder, issued from the node's keys on
first use, and work while main is down.

## Restore a volume

The `backup` container snapshots the three data volumes every hour as
`edge@edge` ([backups](../../docs/backups.md)); `EdgeBackupStale` fires when
it has logged no snapshot in four hours. Nothing restores by itself:
take the app and `backup.yaml` off the CronJob's list, add a one-off container
running `kopia restore`, and remove it once its log shows the restore. The ones
used at the switch from the edge cluster are in Git history
(`talos/edge-next/containers/restore.yaml` at 89dff69c7). A restore writes over
what is there and removes nothing: a database next to journal files of an older
copy can come back unreadable, as Home Assistant's history did at the switch.

## Rebuild the node

1. `CLUSTER=edge mise run //talos:download-image v1.15.0-beta.1` (the version
   in `machineconfig.yaml`). On the Mac, a UTM VM (4 GB, one QEMU disk, bridged
   network) booting from that ISO, named as `vm_name` in
   [hosts/edge-mac](../../hosts/edge-mac/mise.edge-mac.toml).
2. `mise run //talos/edge:apply <the address it got> --insecure`. The node
   installs and takes its addresses; its keys are unchanged, so the CronJob
   reaches it from then on.
3. Remove the ISO from the VM (a cold start would boot it), and pass the
   dongle from UTM's USB menu.
4. Restore the three volumes. Zigbee2MQTT does not start on an empty one: it
   would form a new Zigbee network.

## Keys

The node has its own Talos keys, apart from main's, in the Bitwarden item
`talos-edge`, read through [`fnox.toml`](fnox.toml); they never touch the
disk. Its talosconfig, a login signed by them, lasts a year and exists twice:
in this folder for you, and in the item for the CronJob.

- `CLUSTER=edge mise run //talos:renew-certs`: the same task as main's. It
  does nothing while the CronJob's login lasts 30 more days, then issues a new
  one and saves it (HOMEL-186). `mise run --force` renews anyway.
- If the item were lost: `talosctl gen secrets`, store its `certs.os.crt`,
  `certs.os.key` and `trustdinfo.token` in the item as `MACHINE_CA_CRT`,
  `MACHINE_CA_KEY` and `MACHINE_TOKEN` (`fnox set TALOS_EDGE` here), renew
  with `--force`, and rebuild the node: new keys mean a new install.

## What it does not do yet

- Talos Containers are a beta feature: the node runs Talos v1.15.0-beta.1,
  and main's shared `//talos` tasks use main's talosctl (1.14).
- Talos upgrades: tuppr upgrades main only, and the edge has none (HOMEL-185).
