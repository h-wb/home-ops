# OpenTodo

Tasks: the self-hosted replacement for TickTick in
[Personal tasks](https://github.com/h-wb/handbook/blob/main/Systems/Personal%20tasks.md),
tried against [Vikunja](../vikunja/README.md). The assistant reads and writes it through its
tool gateway ([wiring](../../llm/docs/wiring.md#the-assistant)).

## First start

The owner account is created once, on the setup screen, with the setup code from the
`opentodo-secret` Secret (`OPENTODO_SETUP_TOKEN`). The owner is never signed in through
Kanidm by email alone: link it under **Settings → Account → Security → Linked accounts**.
Others sign in with Kanidm once **Allow new accounts via SSO** is on, or by invitation.

`OPENTODO_MCP`, `OPENTODO_CALDAV` and `OPENTODO_CALENDAR_FEEDS` only preset their switches on
the first start; Settings wins after that. Calendar sync with Google needs a Google OAuth
client, set in **Settings → Integrations → Calendar sync**.

The image has no shell. Back up with the volume snapshots (kopiur) or OpenTodo's own
scheduled backups.

## Calendars

The assistant reads your calendars from OpenTodo (`list_calendar_events`), so subscribe each
one in **Settings → Integrations → Calendar feeds** with its private iCal address. On an
instance that started before `OPENTODO_CALENDAR_FEEDS` was set, turn the switch on there
first. The server fetches the feeds itself, through the internet egress its pod label
allows.

## The assistant

The assistant's token is `OPENTODO_API_TOKEN` in the Bitwarden item `toolhive`, created with
the `agent` scope; its writes also need assistant changes turned on in OpenTodo's settings.
The assistant writes the briefing, the evening check-in and the weekly review; OpenTodo's own
routines stay silent (the 00:05 habit ticks, the 05:00 clean-up of overdue undated tasks, the
Sunday "Week numbers" note the weekly review reads, and "Leftovers to tomorrow" and "Bad day",
which the assistant runs), so no routine of OpenTodo's sends what the assistant already says. Its push
notifications are off on the phone for the same reason: the assistant is the one voice.

## The alerts board

The Build workspace's **Alerts** project is the homelab alert board
([flow G](../../llm/docs/flows.md#g-a-homelab-alert)): Alertmanager creates a card in
Firing through Chaski, and a card moved to In progress starts an investigating agent, a chat in
Paseo's Alerts workspace that the card links to. That
second half needs two owner settings, both under **Settings → Integrations → Webhooks**:
**Allow private network targets** on, and a webhook to
`http://chaski.default.svc.cluster.local:8080/hooks/alert-start` for `task.updated` on the
Alerts project. `networkpolicy.yaml` lets the pod reach Chaski.

## Reminders on the phone

Reminders reach Pushover through Chaski ([notifications](../../../../../docs/notifications.md)): a **Webhook** delivery channel (Settings → Notifications → Delivery channels) to `http://chaski.default.svc.cluster.local:8080/hooks/opentodo`, with the events you want on the phone.

## Hand tasks to agents

[Flow I](../../llm/docs/flows.md#i-a-task-handed-to-an-agent-from-opentodo). Two webhooks, set by hand:

- **Board steps.** Signed in as the build account (bot-tintin), **Settings → Integrations →
  Webhooks**: a webhook to `http://chaski.default.svc.cluster.local:8080/hooks/task-start` for
  `task.updated`, no project. Assigning a step to bot-tintin then starts an agent.
- **Personal tasks.** In your own account, a webhook to
  `http://chaski.default.svc.cluster.local:8080/hooks/hermes-task` with no events ticked, and
  a routine (**More → Routines**): when the label `hermes` is added, send a webhook, that one.
  The assistant then asks in the Bot Chat. Needs the Bitwarden item `hermes-handoff` first
  ([Hand-off route](../../llm/hermes/README.md#hand-off-route)).
