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

Proton Mail Bridge runs in `llm-private` and serves IMAP on pod loopback (`127.0.0.1:1143`,
STARTTLS). It needs a Proton plan that includes Bridge. Its only network path is Proton's API.

The pod's second container, [imap-mcp](https://github.com/edmundlimboen/imap-mcp), reads
that IMAP in read-only mode (folders opened read-only, nothing marked read, no SMTP) and
serves MCP on `:8080` behind a bearer token. It is the `proton-mail` entry of the private
tool gateway (`../mcp/app/tools.yaml`). The assistant gateway lists its five read tools
(`list_accounts`, `list_folders`, `list_messages`, `search`, `read_message`); the
private workshop gateway hides it (`excludeAll`). Only those gateways can connect.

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

Then put them in the Bitwarden item `proton-mail` as `BRIDGE_USERNAME` and
`BRIDGE_PASSWORD`, with `MCP_TOKEN` (32 random characters) for the gateway. The mail
server and the gateway both read that item, and both fail to start without it: a
missing gateway secret stops the whole private gateway. Reloader restarts the pod
when the item changes.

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
- **Read-only lives in imap-mcp.** The Bridge login could delete mail or send through
  Bridge SMTP on pod loopback; only the server's code prevents it. Renovate never
  auto-merges this app's two images (`.renovaterc.json5`); review each bump.
- **1 MiB per message.** `read_message` refuses a message larger than 1 MiB,
  attachments included, so most mail with a PDF cannot be read. `list_messages`
  and `search` still show its sender, subject and date. The limit is fixed in imap-mcp.

## When it goes wrong

The liveness check restarts Bridge if it stops serving IMAP on `1143` for three minutes.
Bridge's logs are under `/data/.local/share/protonmail/bridge/logs` on the PVC.
A wrong Bridge password shows as `backend_error` in Hermes:
check `info` in the Bridge CLI against the Bitwarden item.

## Smoke test

In Hermes Bot Chat, start a new chat (`/new`) and ask it to list one recent Inbox
message, search for it by subject and read it. The tool trace shows
`proton-mail_list_messages`, `proton-mail_search` and `proton-mail_read_message`.
