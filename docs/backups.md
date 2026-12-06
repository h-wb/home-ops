---
area: "[[Homelab]]"
categories:
  - "[[Resources]]"
reviewed: 2026-11-24
summary: What is backed up, where each copy lives, how it comes back, and what is not covered.
topics:
  - "[[Cluster]]"
  - "[[NAS]]"
created: 2026-11-24T19:30
---

# Backups

Everything the cluster and the edge node back up goes to [Garage](../docker/truenas/README.md#garage), the S3 store on the NAS, and the NAS copies Garage offsite. The edge site sends its volumes there over the tailnet.

```mermaid
flowchart LR
    pvc[App volumes] -->|kopiur, hourly| g[(Garage on the NAS)]
    edge[Edge app volumes] -->|Kopia, hourly| g
    pg[Postgres clusters] -->|Barman, daily and WAL| g
    g -->|Cloud Sync| off[(Offsite storage)]
    git[This repo] --> gh[GitHub]
```

## What is kept

| What                        | Tool                                                                      | Where                                        | How often                             | Kept                                   |
| --------------------------- | ------------------------------------------------------------------------- | -------------------------------------------- | ------------------------------------- | -------------------------------------- |
| App volumes                 | kopiur, a Kopia repository (`components/kopiur/backup`)                   | Bucket `kopiur`, encrypted, zstd             | Hourly by default (`KOPIUR_SCHEDULE`) | Latest 3, 24 hourly, 7 daily, 4 weekly |
| Edge app volumes            | Kopia: a container on the edge node (`talos/edge/containers/backup.yaml`) | Bucket `kopiur-edge`, encrypted, its own key | Hourly                                | Kopia's defaults                       |
| Postgres                    | CloudNativePG with plugin-barman-cloud (`components/cnpg`)                | Bucket `postgresql`, one prefix per app      | A base backup daily, WAL continuously | 30 days (`CNPG_RETENTION_POLICY`)      |
| Garage itself               | TrueNAS Cloud Sync                                                        | Offsite storage (not checked)                | Not checked                           | Not checked                            |
| Manifests and configuration | Git                                                                       | GitHub                                       | On every merge                        | For good                               |

Secrets are not in these backups: they live in Bitwarden Secrets Manager and Proton Pass, and the SOPS age key is kept locally ([secrets](../kubernetes/apps/main/external-secrets/external-secrets/app/README.md#bootstrap-and-local-secret-tools)).

## How it comes back

- An app volume: nothing to do. The Component creates the PVC from a kopiur `Restore`, so when Flux recreates an app its volume is filled from the latest snapshot. With no snapshot it starts empty (`onMissingSnapshot: Continue`), which is what a new app needs.
- A Postgres cluster: nothing to do. Every running cluster is on `cnpg/restore` and recovers from the latest backup when recreated; a cluster on `cnpg/initdb` would come back empty. To go back to a moment in time: [recover a CNPG database](../kubernetes/components/cnpg/RECOVERY.md).
- Garage: [restore with contents, or a fresh node](../docker/truenas/README.md#restore-with-contents). On a fresh node the buckets are empty, so the two rows above are lost with it: the offsite copy is what protects them.

## When a backup fails

Each alert goes to Alertmanager. None of them proves that a restore works.

| Alert                                                                               | Fires when                                                               | Rule                                                     |
| ----------------------------------------------------------------------------------- | ------------------------------------------------------------------------ | -------------------------------------------------------- |
| `KopiurSnapshotFailed`, `KopiurLastBackupFailed`, `KopiurBackupConsecutiveFailures` | An app volume's latest snapshot failed, or three in a row                | kopiur's chart                                           |
| `KopiurBackupStale`                                                                 | An app volume has no successful snapshot in two days                     | kopiur's chart                                           |
| `KopiurRepositoryNotReady`, `KopiurControllerScaledToZero`                          | The repository is unusable, or the controller is stopped                 | kopiur's chart, `storage/kopiur/app/prometheusrule.yaml` |
| `EdgeBackupStale`                                                                   | The edge node logged no snapshot in four hours                           | `observability/vmalert`, on the node's logs              |
| `CNPGLastBackupFailed`, `CNPGBackupStale`                                           | A Postgres cluster's latest backup failed, or none completed in two days | `database/cloudnative-pg/app/prometheusrule.yaml`        |
| `CNPGWALArchivingFailing`                                                           | A primary has failed to archive its WAL for 15 minutes                   | `database/cloudnative-pg/app/prometheusrule.yaml`        |

## What is not covered today

- The bulk data on the NAS's `tank` pool (media, personal files), and the details of the offsite copy: this repo does not describe them (HOMEL-93).
- An edge volume comes back only by hand: [a temporary `kopia restore` container on the node](../talos/edge/README.md#restore-a-volume), with the app that owns the volume taken off the node first. Done once, when the node replaced the edge cluster (#5365): the app folders came back, and Home Assistant's history database did not and was started new. The Home Assistant database is copied while it runs.
- No restore has been tested with these tools (HOMEL-94).
