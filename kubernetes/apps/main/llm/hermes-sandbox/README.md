# Hermes sandbox

The pod Hermes's terminal and file tools run in, over SSH (`terminal.backend: ssh` in
[hermes](../hermes/app/config.yaml)). It holds no keys, no mail, no memory: just sshd, a
scratch disk and no internet egress. If a crafted email tricks Hermes into running a
command, the command lands here, not in the assistant's pod.

- Image: `ghcr.io/h-wb/hermes-sandbox`, built from
  [h-wb/containers](https://github.com/h-wb/containers/tree/main/apps/hermes-sandbox):
  Debian slim with python3, git, jq, ripgrep and poppler-utils (`pdftotext`, `pdfinfo`, `pdftoppm`). sshd runs as `agent` (uid 1000) on 2222,
  never root, so it can only log in as that one user; key auth only, no forwarding. The
  root filesystem is read-only; `/home/agent` (a 2Gi local disk) and `/tmp` are writable.
- Keys: the host key and `authorized_keys` (exactly the assistant's public key) are a
  read-only secret mount at `/etc/hermes-sandbox/ssh`, so a sandboxed command cannot add
  its own key. Reloader restarts the pod when the Secret changes, because sshd loads its
  host key once. sshd runs as `agent`, so every sandboxed command can read the host private
  key; that only matters if the key leaves the pod, and the pod has no egress.
- Network: ingress only from the private assistant pod on 2222; no egress at all, not even
  DNS, which a script could use to send files out in lookups. Hermes's `code_execution` stays
  off, because its scripts could call `web_extract` back through Hermes and send data out.
- Files: Hermes pushes its skills, its media and attachment cache into `~/.hermes` here
  before commands run. It never pulls them back (`terminal.sync_back_max_bytes: 0` in
  Hermes), so a change made here cannot reach Hermes's own skills. It still downloads the
  whole tree on teardown before discarding it, so the disk stays small.
- Long tool results: Hermes saves them in its cache and gives the model the path. Before the
  chat has used the sandbox, that is the path in Hermes's own pod, so `~/.hermes/cache` is
  also mounted at `/data/hermes/cache`, read-only.
- NAS folders: `~/files` is `Hermes/` on the owner's share, read and write, for files to and
  from the owner. Each `~/outbox/<app>` is a folder that app imports from:

  | Folder               | NAS path                                 | Imported by                                     |
  | -------------------- | ---------------------------------------- | ----------------------------------------------- |
  | `~/outbox/paperless` | hwe `Documents/Paperless/consume/hermes` | Paperless, within a minute, tagged `hermes`     |
  | `~/outbox/books`     | shared `Literature/Calibre/Watch`        | Calibre-Web-Automated's ingest                  |
  | `~/outbox/photos`    | hwe `Images/Hermes`                      | Immich, as an external library at `/mnt/hermes` |

  Hermes's own files skill, on its data volume, says how to use them. With no egress these
  are ways in, not out; a crafted command could still change or delete files in `~/files`.

## Credentials

One Bitwarden Secrets Manager item, `hermes-sandbox`:

```
ssh-keygen -t ed25519 -N '' -C hermes-sandbox -f hermes-sandbox-client
ssh-keygen -t ed25519 -N '' -C hermes-sandbox-host -f hermes-sandbox-host
jq -n --rawfile PRIVATE_KEY hermes-sandbox-client --rawfile PUBLIC_KEY hermes-sandbox-client.pub \
  --rawfile HOST_KEY hermes-sandbox-host --rawfile HOST_KEY_PUB hermes-sandbox-host.pub \
  '{$PRIVATE_KEY, $PUBLIC_KEY, $HOST_KEY, $HOST_KEY_PUB}'
rm hermes-sandbox-client* hermes-sandbox-host*
```

No passphrase (`-N ''`): Hermes's ssh runs in batch mode. The item's value is the JSON from
`jq`, which escapes the keys' line breaks.
`app/externalsecret.yaml` maps them into the `hermes-sandbox-ssh` Secret; the sandbox pod
mounts `PUBLIC_KEY` and the host key, the hermes pod mounts the client key and a
`known_hosts` line built from `HOST_KEY_PUB`. Rotate `HOST_KEY` and `HOST_KEY_PUB` together.

## Limits

No egress means no `pip install` or downloads: a script gets the Python standard library
and the tools in the image. Add a tool by changing the image in h-wb/containers.
