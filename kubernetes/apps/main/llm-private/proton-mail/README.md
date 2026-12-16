---
area: "[[Homelab]]"
categories:
  - "[[Resources]]"
summary: Operate the Proton Mail Bridge and read-only IMAP MCP service used by private Hermes.
topics:
  - "[[Assistant]]"
created: 2026-12-16T15:59
---

# Proton Mail for Hermes

Private Hermes connects to `http://proton-mail.llm-private.svc.cluster.local:8080/mcp`.
The IMAP MCP server serves HTTP directly and requires a bearer token. Only private
Hermes can reach the Service; there is no ToolHive entry or public route. The MCP
container talks to Bridge on pod loopback (`127.0.0.1:1143`) using STARTTLS and
accepts Bridge's self-signed certificate on that local connection. The server
runs in read-only mode with SMTP disabled. Hermes uses `list_accounts` to find
the account alias, then `list_messages`, `search` and `read_message` for mail.

Bridge requires a Proton Mail plan that includes Bridge. Its local-hostpath PVC
holds the Bridge login, GPG and `pass` state, encrypted mail cache and local
diagnostics. Treat the PVC as sensitive. Only the Bridge container mounts it,
and the app does not configure backups. Bridge protocol logging is off.

## First login

Without `/data/.configured`, the Bridge container waits. The pod can start
before enrollment so an operator can open the Bridge CLI. The MCP endpoint
starts after the generated IMAP credentials and bearer token are synced.

Before adding the Bitwarden fields, wait for the initial ExternalSecret sync:

```sh
kubectl -n llm-private wait --for=condition=Ready externalsecret/proton-mail-bridge --timeout=2m
kubectl -n llm wait --for=condition=Ready externalsecret/hermes-proton-mail --timeout=2m
```

External Secrets creates the target Secrets from the existing `hermes` item with
empty defaults for the missing fields. Adding credentials later updates them.

1. Use a private, unrecorded operator terminal. Open a shell in the waiting
   container and initialize the keyring on a new PVC:

   ```sh
   kubectl -n llm-private exec -it deploy/proton-mail -c bridge -- /bin/sh
   umask 077
   gpg --generate-key --batch /protonmail/gpgparams
   pass init proton-bridge
   /usr/bin/bridge --cli
   ```

2. At the Bridge prompt, run `login` with no arguments, then enter the Proton
   account details at the prompts. Run `info` and select the account by index
   if asked. Confirm that the IMAP port is `1143` and security is `STARTTLS`.
   If needed, use `change imap-port` or `change imap-security`, then check `info`
   again. Its IMAP username and generated password are the **Bridge** credentials.
   Keep all credentials out of command arguments, captured terminal output, Git
   and chat.
3. In the CLI, run `updates autoupdates disable` so Git controls the Bridge
   version, then run `exit`. The network policy also blocks Bridge update checks.
   Only after login and setup succeed and the CLI has
   returned to the shell, run `touch /data/.configured` and leave the shell.
   The waiting container starts Bridge in noninteractive mode.
4. Put the IMAP username and generated password directly in the trusted
   Bitwarden `hermes` item as `PROTON_MAIL_BRIDGE_USERNAME` and
   `PROTON_MAIL_BRIDGE_PASSWORD`. Do not put the Proton account password there.
   In the same item, generate a random 32-character `PROTON_MAIL_MCP_TOKEN` for
   Hermes to authenticate to the MCP endpoint. Save after creating the marker so
   a restart cannot interrupt enrollment. External Secrets syncs within 15
   minutes and Reloader restarts the workloads when the Secrets change.
   If the values were set before the Secrets first existed, Reloader does not
   restart workloads on Secret creation. After the first sync, run
   `kubectl -n llm-private rollout restart deployment/proton-mail` and
   `kubectl -n llm rollout restart statefulset/hermes-private`.

## Resume or change a login

If enrollment was interrupted before the marker was created, reconnect to the
waiting container. Reuse an existing GPG key and `pass` store; complete only the
initialization steps that did not succeed. If the account is already connected,
resume from `info`.

To re-enroll a running service, move `/data/.configured` to
`/data/.configured.previous` in the Bridge container, then replace the pod with
`kubectl -n llm-private rollout restart deployment/proton-mail`. Wait for the
replacement to report `Bridge startup paused for operator enrollment.` before
opening the CLI; moving the marker alone does not stop the running Bridge.
Skip keyring initialization on this PVC. Use `login` to reconnect or add an
account; if switching accounts, use `list` and `logout` by index to disconnect
the old one. Follow the first-login steps from `info` onward. Keep the PVC and
keyring in place. If setup is interrupted, leave the service paused and resume
in the CLI before creating the marker again.

If the pod log reports `Bridge exited`, the Bridge container will stay available
for recovery. In a private operator terminal, open a shell as in step 1 and
inspect Bridge's logs in `/data/.local/share/protonmail/bridge/logs`; treat them as
sensitive. For a transient failure, restart the deployment with the marker in
place. To reconnect the account, move the marker as above, wait for the enrollment
message, then use the CLI in the same container. Replace the marker only after
exiting the CLI.

## Smoke test

From private Hermes Bot Chat, ask: "Use Proton Mail to list one recent Inbox
message, search for it by subject, then read the matching message. Report only
whether all three calls succeeded." Verify the three tool calls in the chat's
tool trace. See [Hermes: Proton Mail](../../llm/hermes/README.md#proton-mail).
