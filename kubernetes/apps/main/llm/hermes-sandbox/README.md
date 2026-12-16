# Hermes sandbox

The pod Hermes's terminal and file tools run in, over SSH (`terminal.backend: ssh` in
[hermes](../hermes/app/config.yaml)). It holds no keys, no mail, no memory: just sshd, a
scratch disk and no internet egress. If a crafted email tricks Hermes into running a
command, the command lands here, not in the assistant's pod.

- A `Sandbox` CR (`app/sandbox.yaml`) reconciled by the [agent-sandbox
  controller](../../operators/agent-sandbox/), running under the `gvisor` RuntimeClass
  (`siderolabs/gvisor` Talos extension), so untrusted commands execute against gVisor's
  user-space kernel, not the host kernel. The controller owns the pod and a Service named
  after the Sandbox, so `hermes-sandbox.llm.svc.cluster.local` is stable across pod
  replacement, suspend/resume and node moves.
- Image: `linuxserver/openssh-server` (pinned by digest), user `abc` (uid 1000), port
  2222, password auth off. The only accepted key is the assistant's public key.
- Host key: a read-only secret mount at `/config/ssh_host_keys` from the Bitwarden item — no
  seeding script. (The image runs sshd as the login user, so the key is 0644 root-owned; what
  makes it safe is that Hermes pins it in `known_hosts` and the assistant's client key never
  leaves the hermes pod.) Don't rotate `HOST_KEY` without also updating `KNOWN_HOSTS` — the
  same item feeds both.
- Network: ingress only from the private assistant pod on 2222; egress DNS only. Tool
  calls made from scripts inside the sandbox ride the SSH channel back to Hermes, which
  still asks for approval on them, so the network policy needs no extra holes.

The gVisor RuntimeClass needs nodes running the `siderolabs/gvisor` extension
(`talos/main/schematic.yaml.j2`); until the nodes are re-imaged, the Sandbox pod stays
pending and Hermes's terminal/file tools are unavailable (the assistant itself is fine).

## Credentials

One Bitwarden Secrets Manager item, `hermes-sandbox`:

```
ssh-keygen -t ed25519 -f hermes-sandbox-client   # PRIVATE_KEY, PUBLIC_KEY
ssh-keygen -t ed25519 -f hermes-sandbox-host     # HOST_KEY, HOST_KEY_PUB
```

Store the private keys in the fields of the same names (multiline text is fine).
`app/externalsecret.yaml` maps them into the `hermes-sandbox-ssh` Secret; the sandbox pod
takes `PUBLIC_KEY` and the host key, the hermes pod takes the client key and a
`known_hosts` line built from `HOST_KEY_PUB`.

## Limits

`code_execution` stays disabled in Hermes for now: the image ships no python3, which
sandbox scripts need. The terminal and file tools only need sshd, bash and scp.
