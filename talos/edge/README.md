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

| Path                                                                                             | Holds                                                                                               |
| ------------------------------------------------------------------------------------------------ | --------------------------------------------------------------------------------------------------- |
| [`machineconfig.yaml`](machineconfig.yaml)                                                       | The machine: its addresses, where its logs go, the dongle's udev rule, the installer image          |
| [`containers/`](containers)                                                                      | One file per container, with its config file and its state volume when it has one                   |
| [`containers/volumes.yaml`](containers/volumes.yaml)                                             | The apps' data volumes, kept apart from the apps                                                    |
| [`schematic.yaml.j2`](schematic.yaml.j2)                                                         | The kernel arguments of the Talos image; its id is in the installer image                           |
| [`mise.toml`](mise.toml)                                                                         | The workstation tasks                                                                               |
| [`system-upgrade/talos-edge`](../../kubernetes/apps/main/system-upgrade/talos-edge/app)          | On main: the CronJob that applies all of the above, and the ExternalSecret with the secret patches  |
| [`components/tailscale/client`](../../kubernetes/components/tailscale/client/kustomization.yaml) | On main: the sidecar that gives a pod the route to the edge LAN (the CronJob, Gatus, the tool pods) |

The node has three addresses on the edge LAN, `192.168.18.0/24`, and every app
listens on all of them. Nothing resolves a name there, so everything uses the
address (HOMEL-183).

| Address         | For                                                         |
| --------------- | ----------------------------------------------------------- |
| `192.168.18.44` | The node: the Talos API, the Zigbee2MQTT frontend on `8080` |
| `192.168.18.77` | Home Assistant, on `8123`                                   |
| `192.168.18.78` | Mosquitto, on `1883`                                        |

The node's Tailscale container advertises that LAN to the tailnet, and accepts
the three addresses main advertises: Prometheus, VictoriaLogs and Garage
([main's router](../../kubernetes/apps/main/network/tailscale/ks.yaml)).

## How a change reaches the node

```mermaid
sequenceDiagram
    participant G as Git
    participant F as Flux on main
    participant C as CronJob talos-edge
    participant N as Edge node
    G->>F: merge
    F->>F: ConfigMap talos-edge-config (these files)
    F->>F: Secret talos-edge (patches rendered from Bitwarden)
    loop every 10 minutes
        C->>N: talosctl apply-config (config + patches)
        N->>N: restart the containers whose config changed
    end
```

- The CronJob's argument list is the list of what is on the node. A file that
  is not listed there is not applied, and a container taken off the list is
  removed from the node; its volume in `volumes.yaml` stays.
- An unchanged config changes nothing, so a merge, a rotated secret and drift
  all converge the same way.
- A failed run raises `KubeJobFailed`. To run it now:
  `kubectl -n system-upgrade create job --from=cronjob/talos-edge talos-edge-now`.
- A change to a config file (`EtcFileConfig`) does not reach a running
  container: it keeps the file it started with. Restart it:
  `mise run //talos/edge:restart vector`.

## Add a container

1. Write `containers/<name>.yaml`, with the image pinned to a digest. Renovate
   updates the images in this folder.
2. List the file in the
   [ConfigMap](../../kubernetes/apps/main/system-upgrade/talos-edge/app/kustomization.yaml)
   and in the
   [CronJob's arguments](../../kubernetes/apps/main/system-upgrade/talos-edge/app/helmrelease.yaml).
3. For secret environment, add a `<name>.yaml` key to the
   [ExternalSecret](../../kubernetes/apps/main/system-upgrade/talos-edge/app/externalsecret.yaml)
   and list it right after the container's file. Its values come from a
   Bitwarden item.
4. `mise run //talos/edge:apply --dry-run` shows what the node would change,
   before the merge.

What a Talos Container cannot do today: more than one group, a network of its
own (it is the host's or none), a schedule. A device needs the `privileged`
profile and a mount of its device node. A container that depends on `time`
never starts while the internet is down.

## Look at it

- Logs: VictoriaLogs, `host:edge`; a container's stream is
  `talos-service:taloscontainers-<name>`.
- Metrics: Prometheus, `cluster="edge"`, from node-exporter.
- Health: Gatus probes Home Assistant, Mosquitto and Zigbee2MQTT in its `edge`
  group; `GatusEndpointDown` fires when one stays down.
- From a workstation, with the talosconfig in this folder. The first of them
  issues it (`certs:gen`, skipped while the file lasts 30 more days). They do
  not go through main, so they work while main is down:

  | Task                                       | Shows or does                                     |
  | ------------------------------------------ | ------------------------------------------------- |
  | `mise run //talos/edge:status`             | The containers and their state                    |
  | `mise run //talos/edge:logs <name>`        | A container's logs; `-f` follows them             |
  | `mise run //talos/edge:restart <name>`     | Restarts a container                              |
  | `mise run //talos/edge:talosctl -- <args>` | Anything else, e.g. `-- dashboard`                |
  | `mise run //talos/edge:apply --dry-run`    | What the node would change if the CronJob ran now |

  The VM has no display, so `-- dashboard` is the only console.

## Backups and restore

The `backup` container snapshots the three data volumes every hour as
`edge@edge`, into the Garage bucket `kopiur-edge`: [backups](../../docs/backups.md).

Nothing restores by itself. To bring a volume back:

1. Take the app that owns the volume, and `backup.yaml`, off the CronJob's
   list. Keep `/secrets/kopia.yaml`.
2. Add a temporary container that runs once, and list it:

   ```yaml
   apiVersion: v1alpha1
   kind: ContainerConfig
   name: restore-mosquitto
   image: docker.io/kopia/kopia:<the tag and digest of backup.yaml>
   args: [restore, "edge@edge:/data/mosquitto", /data/mosquitto, --snapshot-time=latest]
   runAs: { uid: 0, gid: 0 }
   environment:
     - KOPIA_PERSIST_CREDENTIALS_ON_CONNECT=true
     - KOPIA_USE_KEYRING=false
   network: { mode: host }
   mounts:
     # Kopia removes a marker file next to the folder it restores.
     - tmpfs: { destination: /data, size: 1MiB }
     - volume: { name: mosquitto, destination: /data/mosquitto }
     - tmpfs: { destination: /app/config, size: 1MiB }
     - tmpfs: { destination: /app/logs, size: 32MiB }
     - tmpfs: { destination: /app/cache, size: 256MiB }
     - hostPath:
         source: /etc/kopia-repository.config
         destination: /app/config/repository.config
         options: [ro]
     - hostPath:
         source: /etc/kopia-repository.config.kopia-password
         destination: /app/config/repository.config.kopia-password
         options: [ro]
   security:
     profile: restricted
     capabilities:
       add: [CHOWN, DAC_OVERRIDE, FOWNER]
   lifecycle:
     dependsOn:
       network: [addresses, etcfiles]
       containers: [tailscale]
     restart: { policy: never }
   ```

3. When its log ends with the restore summary, remove it and put the app and
   the backup back. A run-once container runs again at every boot, so it must
   not stay.

A restore writes over what is there and removes nothing. Home Assistant's
history database did not survive that at the switch from the edge cluster: it
came back next to the journal files of an older copy and was unreadable.

## Rebuild the node

1. Get the Talos ISO of the node's image:
   `CLUSTER=edge mise run //talos:download-image v1.15.0-beta.1` (the version
   in `machineconfig.yaml`). On the Mac, create a UTM VM (4 GB, one QEMU disk,
   bridged network) booting from it. Name it as `vm_name` in
   [hosts/edge-mac](../../hosts/edge-mac/mise.edge-mac.toml).
2. From a workstation: `mise run //talos/edge:apply <the address it got> --insecure`.
   The node installs, restarts and takes its three addresses. Its keys are the
   same Bitwarden item, so the CronJob reaches it from then on.
3. Remove the ISO from the VM: a cold start boots it again, and it stops on a
   disk that already holds Talos.
4. Pass the dongle to the VM from UTM's USB menu.
5. Restore the three volumes as above. Zigbee2MQTT does not start on an empty
   volume: it would form a new Zigbee network.

## Keys and talosconfig

The node has its own Talos keys, apart from the main cluster's, in the
Bitwarden item `talos-edge`; they never touch the disk. The tasks read and
write it through fnox ([`fnox.toml`](fnox.toml)), with the Bitwarden token
from Proton Pass. A talosconfig issued
from them lives in two places: `talos/edge/talosconfig` on your workstation
(ignored by Git), and the same item, where the CronJob reads it. The CronJob
also sends the CA and token inside every config.

| Task                                                | When                                                                              |
| --------------------------------------------------- | --------------------------------------------------------------------------------- |
| `CLUSTER=edge mise run //talos:renew-certs`         | Any time: it does nothing while the CronJob's copy lasts 30 more days (HOMEL-186) |
| `CLUSTER=edge mise run --force //talos:renew-certs` | To replace a talosconfig before then                                              |
| `mise run //talos/edge:keys:create`                 | Only for a node built from nothing; it never replaces keys                        |

`renew-certs` is the same task as main's: each cluster's folder supplies its
`certs:valid`, `certs:gen` and `certs:save`. Main's checks the talosconfig and
kubeconfig on this workstation; the edge's checks the copy in Bitwarden, the
one the CronJob uses. When the talosconfig in Bitwarden expires, every
CronJob run fails with `KubeJobFailed`. These tasks need the Bitwarden token
from Proton Pass, so they run on a workstation only.

From the repository root, `CLUSTER=edge` points the other shared `//talos`
tasks at the node too (`node:reboot`, `node:shutdown`, `download-image`). They
use main's talosctl (1.14); the edge's own tasks, and a shell in this folder,
use 1.15. Upgrades of Talos and Kubernetes on main are tuppr's
(`system-upgrade/tuppr`); the edge node has no upgrade path yet (HOMEL-185).

## What it does not do yet

- Talos Containers are a beta feature: the node runs Talos v1.15.0-beta.1.
- A Talos upgrade has not been done on it. Merging a new version changes the
  installer image in its config, which only an install reads (HOMEL-185).
- A failed backup raises no alert (HOMEL-92).
