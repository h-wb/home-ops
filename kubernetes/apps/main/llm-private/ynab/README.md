---
area: "[[Homelab]]"
categories:
  - "[[Resources]]"
summary: Run the read-only YNAB MCP server that private Hermes and private Paseo reach through the tool gateways.
topics:
  - "[[Assistant]]"
created: 2026-12-21T12:00
---

# YNAB for Hermes

ToolHive runs [auzroz/ynab-mcp](https://github.com/auzroz/ynab-mcp) as a stdio `MCPServer`
in `llm-private`, with `YNAB_READ_ONLY=true`. Both private gateways list it: Hermes through
the assistant gateway, private Paseo through the workshop one. The general gateway does not.
Only the private gateways reach the ToolHive proxy on `8080`. The server pod reaches only
`api.ynab.com`, which the YNAB SDK calls, and its old name `api.youneedabudget.com`.

```mermaid
flowchart LR
  H[Hermes] --> A[assistant gateway]
  P[private Paseo] --> M[workshop gateway]
  A --> X[mcp-ynab-proxy :8080]
  M --> X
  X -->|stdio| S[ynab-mcp, read-only]
  S -->|HTTPS| Y[api.ynab.com]
```

## Why not YNAB's own MCP

YNAB's hosted server (`https://api.ynab.com/mcp`) admits only clients it has vetted:
Claude, ChatGPT and Gemini. Its client registration rejects loopback and custom callbacks
(`Redirect URI is not an allowed MCP client`), so neither Hermes nor ToolHive can sign in.
YNAB also does not approve OAuth apps that connect AI assistants. That leaves a personal
access token.

## Token

In YNAB, open **Account Settings → Developer Settings → New Token**. Put the token in the
Bitwarden item `ynab` as `YNAB_ACCESS_TOKEN`; the ExternalSecret supplies it to the server.
Revoke it in the same place.

## Risks and limits

- **The token can write.** YNAB personal access tokens have no read-only scope. Read-only
  lives in ynab-mcp: it hides the write tools and refuses them when called by name.
  Renovate never auto-merges its image (`.renovaterc.json5`); review each bump.
- **Budget data reaches the chat model**, the zero-retention models the
  [trusted list](../../llm/README.md) admits for private data.
- **The `ynab_*` tools run in Hermes without asking**, as the mail tools do. Payee names
  and memos are text others can influence, like mail.
- **YNAB allows 200 requests an hour per token.** The server stops itself at 180 and
  caches reads for five minutes.

## Smoke test

In Hermes Bot Chat, start a new chat (`/new`) and ask for this month's spending by
category. The tool trace shows `ynab_ynab_*` tools, and asking it to add a transaction
finds no tool to do it.
