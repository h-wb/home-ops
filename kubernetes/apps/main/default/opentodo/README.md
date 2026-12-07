# OpenTodo

Tasks, on trial against [Vikunja](../vikunja/README.md) as a self-hosted replacement for
[Personal tasks](https://github.com/h-wb/handbook/blob/main/Systems/Personal%20tasks.md).

## First start

The owner account is created once, on the setup screen, with the setup code from the
`opentodo-secret` Secret (`OPENTODO_SETUP_TOKEN`). The owner is never signed in through
Kanidm by email alone: link it under **Settings → Account → Security → Linked accounts**.
Others sign in with Kanidm once **Allow new accounts via SSO** is on, or by invitation.

`OPENTODO_MCP` and `OPENTODO_CALDAV` only preset their switches on the first start;
Settings wins after that. Calendar sync with Google needs a Google OAuth client, set in
**Settings → Integrations → Calendar sync**.

The image has no shell. Back up with the volume snapshots (kopiur) or OpenTodo's own
scheduled backups.
