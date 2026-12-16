---
area: "[[Homelab]]"
categories:
  - "[[Resources]]"
summary: Run and sign in to the Proton Mail Bridge that gives private Hermes read-only mail.
topics:
  - "[[Assistant]]"
created: 2026-12-16T15:59
---

# Proton Mail for Hermes

Proton Mail Bridge runs in `llm-private` and serves IMAP on pod loopback (`127.0.0.1:1143`,
STARTTLS). It needs a Proton plan that includes Bridge. Its only network path is Proton's
API; nothing can connect to the pod.

The `local-hostpath` PVC holds the Bridge login, its GPG and `pass` keyring, the mail cache
and Bridge's own logs. Treat it as sensitive; it is not backed up. If it is lost, sign in again.

## Sign in

The image creates the keyring on first start and runs the Bridge CLI on the container's
terminal. Use a private, unrecorded terminal:

```sh
kubectl -n llm-private attach -it deploy/proton-mail -c bridge
```

1. Run `login` and answer the prompts. Keep the account details out of command arguments,
   Git and chat.
2. Run `info`. Check that the IMAP port is `1143` and security is `STARTTLS`; change them
   with `change imap-port` or `change imap-security` if not.
3. Run `updates autoupdates disable`, so Git sets the Bridge version.
4. Note the IMAP username and the generated password `info` shows. They are Bridge's,
   not your Proton password.
5. Leave with `exit`. Bridge stops, Kubernetes restarts it, and it comes back signed in.

Then create the Bitwarden item `proton-mail` with `BRIDGE_USERNAME`, `BRIDGE_PASSWORD`
and `MCP_TOKEN` (32 random characters). The mail server that Hermes reads through
the tool gateway is added once that item exists.

To change account later, attach again and use `list`, `logout` and `login`.

## When it goes wrong

The liveness check restarts Bridge if it stops serving IMAP on `1143` for three minutes.
Bridge's logs are under `/data/.local/share/protonmail/bridge/logs` on the PVC.
