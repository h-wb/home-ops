---
area: "[[Homelab]]"
categories:
  - "[[Resources]]"
summary: Run Proton Mail Bridge and the read-only mail server private Hermes reads through the tool gateway.
topics:
  - "[[Assistant]]"
created: 2026-12-16T15:59
---

# Proton Mail for Hermes

Proton Mail Bridge runs in `llm-private` and serves STARTTLS IMAP on pod loopback
(`127.0.0.1:1143`). Its bundled forwarder listens on pod port `1144`, behind the
`proton-mail` Service on port `1143`. Only the mail MCP pod can connect. Bridge needs
a Proton plan that includes Bridge and can reach Proton's API.

ToolHive runs [imap-mcp](https://github.com/ni-c/imap-mcp) as a stdio `MCPServer` in
`llm-private`. It connects to Bridge over required STARTTLS, accepting Bridge's self-signed
certificate. Only the private gateways can reach the ToolHive HTTP proxy on `8080`.
The assistant gateway exposes five `proton-mail` tools (`get_message`, `get_attachments`,
`list_mailboxes`, `list_messages`, `get_server_info`); the workshop gateway hides them.

The `local-hostpath` PVC holds the Bridge login, its GPG and `pass` keyring, the mail cache
and Bridge's own logs. Treat it as sensitive; it is not backed up. If it is lost, sign in again.

## Sign in

The image creates the keyring on first start and runs the Bridge CLI on the container's
terminal. Use a private, unrecorded terminal:

```sh
kubectl -n llm-private attach -it proton-mail-0 -c bridge
```

1. Run `login` and answer the prompts. Keep the account details out of command arguments,
   Git and chat.
2. Run `info`. Check that the IMAP port is `1143` and security is `STARTTLS`; change them
   with `change imap-port` or `change imap-security` if not.
3. Run `updates autoupdates disable`, so Git sets the Bridge version.
4. Note the IMAP username and the generated password `info` shows. They are Bridge's,
   not your Proton password.
5. Leave with `exit`. Bridge stops, Kubernetes restarts it, and it comes back signed in.

Then put them in the Bitwarden item `proton-mail` as `BRIDGE_USERNAME` and
`BRIDGE_PASSWORD`. The ExternalSecret supplies `IMAP_USER` and `IMAP_PASSWORD` to
the ToolHive mail server. It trims surrounding whitespace from the username and
preserves the password exactly.

To change account later, attach again and use `list`, `logout` and `login`.

## Risks and limits

- **Mail is untrusted input.** Anyone can put text in front of Hermes by emailing you.
  Mail tools, opening pages, `firecrawl_firecrawl_scrape` and web search run without
  asking, so a crafted message could get Hermes to put mail contents (a sign-in code,
  a reset link) into a URL or query. Approvals cover only clicks, typing and the
  other tools that ask.
- **Mail reaches the chat model**, OpenCode Go's zero-retention models, which the
  [trusted list](../../llm/README.md) admits for private data. Hermes's Paseo sessions
  see the mail tools too: the gateway is one server to Hermes.
- **Read-only lives in imap-mcp.** It registers no write tools. The empty seen keyword
  also disables `list_new_messages`, which marks messages. Renovate never auto-merges
  this app's images (`.renovaterc.json5`); review each bump.
- **Message bodies are fenced as untrusted.** `get_attachments` extracts text from
  supported PDF and Office attachments up to 10 MiB. Scanned PDFs have no text to
  extract; there is no OCR.

## When it goes wrong

Bridge runs as a StatefulSet so a replacement pod waits for the old one to stop. Two pods
sharing the PVC share one Proton session: Proton rejects the older token
(`Invalid refresh token`, code 10013 in the logs) and Bridge signs the account out.

The liveness check restarts Bridge if it stops serving IMAP on `1143` for three minutes.
Bridge's logs are under `/data/.local/share/protonmail/bridge/logs` on the PVC.
`no such user` means no loaded Bridge account accepted the supplied credentials.
In the Bridge CLI, check `list` first: if the account is signed out, run `login`.
Then check `info` for the IMAP username. Compare it to `BRIDGE_USERNAME` and check that
`BRIDGE_PASSWORD` is present and nonempty. If the stored credentials are stale, update the
Bitwarden item with the current credentials from `info` in a private terminal.

After changing the Bitwarden item, wait for the `proton-mail` ExternalSecret to
report `SecretSynced` with a refresh time after the change (it refreshes every 15
minutes). Restart the IMAP workload so it reads the refreshed Secret into its
environment:

```sh
kubectl -n llm-private rollout restart statefulset/imap-mcp
kubectl -n llm-private rollout status statefulset/imap-mcp
```

## Smoke test

In Hermes Bot Chat, start a new chat (`/new`) and ask it to list one Inbox message
and report only whether the call returned an entry. Check that the tool trace shows
`proton-mail_list_messages` and that the call succeeds.
