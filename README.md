---
area: "[[Homelab]]"
categories:
  - "[[Resources]]"
summary: The public face of the repo, with the cluster stack, the layout, the cloud services it relies on and the hardware.
topics:
  - "[[Cluster]]"
  - "[[NAS]]"
created: 2022-01-24T21:06
---

<div align="center">

<img src="https://github.com/user-attachments/assets/ff2077be-4375-4ecb-8f17-cb4e47e5e4ae" align="center" width="144px" height="144px"/>

### My Homelab Repository

_... automated via [Flux](https://fluxcd.io), [Renovate](https://github.com/renovatebot/renovate) and [GitHub Actions](https://github.com/features/actions)_ 🤖

</div>

---

## Overview

This is a monorepository for my home Kubernetes cluster and NAS. I try to adhere to Infrastructure as Code (IaC) and GitOps practices using tools like [Kubernetes](https://kubernetes.io/), [Flux](https://github.com/fluxcd/flux2), [Renovate](https://github.com/renovatebot/renovate), and [GitHub Actions](https://github.com/features/actions).

This was built with the purpose of learning Kubernetes and GitOps while serving my various self-hosted applications. How it fits with the other repos and systems is in the [handbook](https://github.com/h-wb/handbook); how to work in this repo is in [AGENTS.md](AGENTS.md).

---

## Kubernetes

There is a template over at [onedr0p/cluster-template](https://github.com/onedr0p/cluster-template) if you want to try and follow along with some of the practices I use here.

I would recommend looking at [onedr0p/home-ops](https://github.com/onedr0p/home-ops) or [joryirving/home-ops](https://github.com/joryirving/home-ops) for more polished repositories.

You could find this one useful if you're looking for information about:

- Rook-Ceph
- OVH (_archived_)
- [Bitwarden Secrets Manager](https://external-secrets.io/latest/provider/bitwarden-secrets-manager/)

### Installation

My Kubernetes cluster is deployed with [Talos](https://www.talos.dev). The `main` cluster is semi-hyper-converged - workloads and block storage share the same three control-plane nodes with NVMe storage, while I have a separate [TrueNAS SCALE](https://www.truenas.com/truenas-scale/) server with ZFS for NFS/SMB shares, bulk file storage and backups. A second site, `edge`, is a single Talos node without Kubernetes that runs the home hub (Home Assistant, Zigbee2MQTT, Mosquitto) as Talos Containers.

### Core components

- [actions-runner-controller](https://github.com/actions/actions-runner-controller): Self-hosted Github runners.
- [cert-manager](https://github.com/cert-manager/cert-manager): Creates SSL certificates for services in my cluster.
- [cilium](https://github.com/cilium/cilium): Internal Kubernetes container networking interface.
- [cloudflared](https://github.com/cloudflare/cloudflared): Enables Cloudflare secure access to services through Envoy Gateway.
- [external-dns](https://github.com/kubernetes-sigs/external-dns): Syncs HTTPRoute DNS records to Cloudflare and k8s_gateway.
- [external-secrets](https://github.com/external-secrets/external-secrets/): Managed Kubernetes secrets using [Bitwarden](https://bitwarden.com/).
- [Envoy Gateway](https://github.com/envoyproxy/gateway): Routes traffic via HTTPRoutes attached to `envoy-internal` or `envoy-external` in the `network` namespace.
- [Rook-Ceph](https://github.com/rook/rook): Distributed storage (`ceph-block`, `ceph-filesystem` and `ceph-bucket`).
- [sops](https://github.com/getsops/sops): Encrypts the few secrets committed to Git; the rest come from Bitwarden or Proton Pass.
- kopiur: Backup and recovery of persistent volume claims using a Kopia repository on Garage S3. CloudNativePG backs up separately via plugin-barman-cloud to [Garage on the NAS](docker/truenas/README.md#garage). The whole picture is in [docs/backups.md](docs/backups.md). What protects what: [docs/security.md](docs/security.md). What notifies you, and how: [docs/notifications.md](docs/notifications.md).
- [Dragonfly](https://github.com/dragonflydb/dragonfly): Redis-compatible cache and key-value store.
- [Spegel](https://github.com/spegel-org/spegel): Local OCI image cache on each node.

### GitOps

[Flux](https://github.com/fluxcd/flux2) watches the cluster in my [kubernetes](./kubernetes/) folder (see Directories below) and makes the changes to my cluster based on the state of my Git repository.

The way Flux works for me here is it will recursively search the `kubernetes/apps/${CLUSTER}` folder until it finds the most top level `kustomization.yaml` per directory and then apply all the resources listed in it. That `kustomization.yaml` will generally only have a namespace resource and one or many Flux kustomizations (`ks.yaml`). Under the control of those Flux kustomizations there will be a `HelmRelease` or other resources related to the application which will be applied.

[Renovate](https://github.com/renovatebot/renovate) watches my **entire** repository through the rules in [`.renovaterc.json5`](.renovaterc.json5), looking for dependency updates. When they are found a PR is automatically created. When some PRs are merged Flux applies the changes to my cluster.

### Directories

This Git repository contains the following directories under [Kubernetes](./kubernetes/).

```sh
📁 kubernetes
├── 📁 apps               # applications by cluster and namespace
│   └── 📁 main
├── 📁 clusters           # Flux entry points
│   └── 📁 main
└── 📁 components         # reusable Kustomize components
```

---

## Cloud Dependencies

While most of my infrastructure and workloads are self-hosted I do rely upon the cloud for certain key parts of my setup. This saves me from having to worry about two things. (1) Dealing with chicken/egg scenarios and (2) services I critically need whether my cluster is online or not.

The alternative solution to these two problems would be to host a Kubernetes cluster in the cloud and deploy applications like [HCVault](https://www.vaultproject.io/), [Vaultwarden](https://github.com/dani-garcia/vaultwarden), [ntfy](https://ntfy.sh/), and [Gatus](https://gatus.io/). However, maintaining another cluster and monitoring another group of workloads is a lot more time and effort than I am willing to put in.

| Service                                     | Use                                                                     | Cost             |
| ------------------------------------------- | ----------------------------------------------------------------------- | ---------------- |
| [Bitwarden](https://bitwarden.com/)         | Secrets with [External Secrets](https://external-secrets.io/)           | Free             |
| [OVH](https://www.ovhcloud.com)             | Domain registrar                                                        | 3.58€/yr         |
| [Cloudflare](https://www.cloudflare.com/)   | Domain and Tunnels                                                      | Free             |
| [GitHub](https://github.com/)               | Hosting this repository and continuous integration/deployments          | Free             |
| [Hetzner](https://www.hetzner.com/)         | Backup with [Storage box](https://www.hetzner.com/storage/storage-box/) | 46.08€/yr        |
| [Healthchecks.io](https://healthchecks.io/) | Monitoring internet connectivity and external facing applications       | Free             |
|                                             |                                                                         | Total: 49.66€/yr |

---

## DNS

### Home DNS

[k8s_gateway](https://github.com/ori-edge/k8s_gateway) acts as a single external DNS interface into the cluster to any Kubernetes resources. A home DNS server can be configured to forward DNS queries from a domain to the gateway, but as I'm connecting to my clusters remotely I'm just adding the `k8s_gateway` address as DNS server to my VPN configuration.

### Public DNS

[external-dns](https://github.com/kubernetes-sigs/external-dns) syncs DNS records to [Cloudflare](https://www.cloudflare.com/) from HTTPRoutes attached to the `envoy-external` Gateway and from `DNSEndpoint` resources.

---

## 🔧 Hardware

### Main Kubernetes Cluster

| Name  | Device           | CPU      | OS Disk   | Data Disk  | RAM  | OS    | Purpose                  |
| ----- | ---------------- | -------- | --------- | ---------- | ---- | ----- | ------------------------ |
| k8s-1 | Intel NUC13ANHI7 | i7-1360P | 128GB SSD | 500GB NVME | 64GB | Talos | Kubernetes Control-plane |
| k8s-2 | Intel NUC12WSHI7 | i7-1260P | 128GB SSD | 500GB NVME | 64GB | Talos | Kubernetes Control-plane |
| k8s-3 | Intel NUC12WSHI7 | i7-1260P | 128GB SSD | 500GB NVME | 64GB | Talos | Kubernetes Control-plane |

### Edge Node

A single Talos VM runs in UTM on an [Intel Mac](hosts/edge-mac/README.md), with no Kubernetes: its apps are Talos Containers, applied from Git by a CronJob on `main`. See [talos/edge](talos/edge/README.md).

### Supporting Hardware

| Name  | Device        | CPU        | OS Disk  | Data Disk | RAM  | OS            | Purpose        |
| ----- | ------------- | ---------- | -------- | --------- | ---- | ------------- | -------------- |
| NAS   | Supermicro 4U | **?**      | **?**    | 60B       | 32GB | TrueNAS Scale | NAS/NFS/Backup |
| PiKVM | Raspberry Pi4 | Cortex A72 | 64GB mSD | -         | 4GB  | PiKVM (Arch)  | KVM            |

---

## 🤝 Thanks

A big thanks to [onedr0p](https://github.com/onedr0p) and his [cluster-template](https://github.com/onedr0p/cluster-template), [joryirving](https://github.com/joryirving), and the whole [Home Operations](https://discord.gg/home-operations) Discord community to have helped me build this repository.

## 📜 Changelog

See my _awful_ [commit history](https://github.com/h-wb/home-ops/commits/main)

---

## 🔏 License

See [LICENSE](./LICENSE)
