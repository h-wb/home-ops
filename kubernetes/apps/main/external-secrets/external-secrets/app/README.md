---
area: "[[Homelab]]"
categories:
  - "[[Resources]]"
reviewed: 2026-11-24
summary: How an app turns a Bitwarden Secrets Manager item into a Kubernetes Secret, and which local tools hold the bootstrap secrets.
topics:
  - "[[Cluster]]"
created: 2025-06-08T21:28
---

# External Secrets

External Secrets Operator syncs Bitwarden Secrets Manager items into Kubernetes Secrets through the ClusterSecretStore `bitwarden-secrets-manager` (`clustersecretstore.yaml`). An app's ExternalSecret usually lives in its `app/externalsecret.yaml` and names a Bitwarden item by its key. Most items hold JSON (`{"KEY1": "value1", "KEY2": "value2"}`), or `key: value` lines.

## Every field of an item

```yaml
---
# yaml-language-server: $schema=https://k8s-schemas.home-operations.com/external-secrets.io/externalsecret_v1.json
apiVersion: external-secrets.io/v1
kind: ExternalSecret
metadata:
  name: &name myapp-secret
spec:
  secretStoreRef:
    kind: ClusterSecretStore
    name: bitwarden-secrets-manager
  refreshInterval: 15m
  target:
    name: *name
  dataFrom:
    - extract:
        key: myapp
```

## Selected fields, renamed

```yaml
spec:
  secretStoreRef:
    kind: ClusterSecretStore
    name: bitwarden-secrets-manager
  target:
    name: myapp-secret
    template:
      engineVersion: v2
      data:
        DB_PASSWORD: "{{ .KEY1 }}"
        API_KEY: "{{ .KEY2 }}"
  dataFrom:
    - extract:
        key: myapp
```

The whole item as one value, without parsing it: `data: [{secretKey: env, remoteRef: {key: myapp}}]` instead of `dataFrom`.

## Bootstrap and local secret tools

SOPS uses the locally managed root `age.key`; never commit it. `mise run encrypt` and `mise run decrypt` handle `*.sops.yaml`. Bootstrap inputs (the Bitwarden machine token, Talos CAs and the age key) come from Proton Pass via [`fnox.toml`](../../../../../../fnox.toml) so they are available while the cluster is down.

Tasks get secrets from fnox (`secrets = [...]`), which reads Proton Pass through a logged-in `pass-cli` session. This repo does not log in: it names its session, the machine's when the machine names one (a Paseo pod's `paseo-<scope>`), else `home-ops` (`PROTON_PASS_SESSION_DIR` in [`.mise.toml`](../../../../../../.mise.toml)), and the machine logs that session in when dotfiles is applied ([dotfiles' proton-pass page](https://github.com/h-wb/dotfiles/blob/master/conf.d/proton-pass/README.md)). On the MacBook the token is the `pass-cli-home-ops` Keychain item, which needs viewer access to the `Machines` vault (not checked). `fnox provider test protonpass` checks whether the session is alive (it runs `pass-cli info`); when it is not, for example after the token was rotated (it expires 2027-10, not checked; `pass-cli agent renew` outside the repo), apply dotfiles again or run `mise -C ~ run proton:login home-ops`. fnox's daemon keeps resolved values for the session, so tasks run in a terminal do not read Proton Pass each time; this needs fnox 1.51 or later. In the workshop pod the token has no `Machines` grant, so bootstrap and Talos tasks fail there by design.

Workstation tasks read Bitwarden through fnox too: [`talos/edge/fnox.toml`](../../../../../../talos/edge/fnox.toml) declares the edge node's item, and its Bitwarden token comes from the root `fnox.toml`. For manual Bitwarden CLI use, run `mise run //docker/truenas:bws -- <args>`. The task reads `BWS_ACCESS_TOKEN` through fnox from the `Machines/bws-cli` Proton Pass item. Never put the token in `.mise.local.toml`.

## When every ExternalSecret fails with an expired certificate

Seen once, on 2025-09-28. Every ExternalSecret reports `UpdateFailed` with `x509: certificate has expired or is not yet valid` on `https://bitwarden-sdk-server.external-secrets.svc.cluster.local:9998`, while `kubectl -n external-secrets describe certificate bitwarden-tls-certs` shows a valid, renewed certificate.

The store talks to the SDK server over TLS with `bitwarden-tls-certs` ([`certificate.yaml`](./certificate.yaml)), issued by the `home-ca-issuer` ClusterIssuer. cert-manager had renewed the Certificate, but the Secret still held the old CA. Check what the Secret really holds:

```sh
kubectl -n external-secrets get secret bitwarden-tls-certs -o jsonpath='{.data.ca\.crt}' | base64 -d | openssl x509 -enddate -noout
```

If that date is in the past, delete the Secret and let cert-manager write it again:

```sh
kubectl -n external-secrets delete secret bitwarden-tls-certs
kubectl -n external-secrets rollout restart deployment bitwarden-sdk-server
```

The restart is a safeguard: the SDK server carries a Reloader annotation for this Secret and should restart by itself. It worked when the same `openssl` command shows a date in the future and the ExternalSecrets report `SecretSynced` again. Why cert-manager left the Secret stale was not found.
