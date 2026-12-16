# Hermes sandbox

The pod Hermes's terminal and file tools run in, over SSH (`terminal.backend: ssh` in
[hermes](../hermes/app/config.yaml)). It holds no keys, no mail, no memory: just sshd, a
scratch disk and no internet egress. If a crafted email tricks Hermes into running a
command, the command lands here, not in the assistant's pod.

- Image: `linuxserver/openssh-server` (pinned by digest), user `abc` (uid 1000, kept by
  `USER_NAME: abc`; the image would rename it), port 2222, password auth off.
- Keys: the host key is a read-only secret mount at `/config/ssh_host_keys`; the image only
  generates host keys when that directory is absent. `authorized_keys` is a read-only file
  mount holding exactly the assistant's public key, so a rotated key stops working at once
  and a sandboxed command cannot add its own. Reloader restarts the pod when the Secret
  changes, because a file mount does not refresh.
- sshd runs as `abc`, so every sandboxed command can read the host private key. That only
  matters if the key leaves the pod, and the pod has no egress.
- Network: ingress only from the private assistant pod on 2222; no egress at all, not even
  DNS, which a script could use to send files out in lookups. Tool calls made from scripts
  inside the sandbox ride the SSH channel back to Hermes, which still asks for approval.
- Files: Hermes pushes its skills, its media and attachment cache into `~/.hermes` here
  before commands run. It never pulls them back (`terminal.sync_back_max_bytes: 0` in
  Hermes), so a change made here cannot reach Hermes's own skills.

## Credentials

One Bitwarden Secrets Manager item, `hermes-sandbox`:

```
ssh-keygen -t ed25519 -f hermes-sandbox-client   # PRIVATE_KEY, PUBLIC_KEY
ssh-keygen -t ed25519 -f hermes-sandbox-host     # HOST_KEY, HOST_KEY_PUB
```

Store the private keys in the fields of the same names (multiline text is fine).
`app/externalsecret.yaml` maps them into the `hermes-sandbox-ssh` Secret; the sandbox pod
mounts `PUBLIC_KEY` and the host key, the hermes pod mounts the client key and a
`known_hosts` line built from `HOST_KEY_PUB`. Rotate `HOST_KEY` and `HOST_KEY_PUB` together.

## Limits

`code_execution` stays disabled in Hermes for now: the image ships no python3, which
sandbox scripts need. The terminal and file tools only need sshd, bash and scp.
