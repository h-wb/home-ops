---
area: "[[Homelab]]"
categories:
  - "[[Resources]]"
reviewed: 2026-11-24
summary: Shows how deployed clients reach models, tools and memory and where they differ from the design.
topics:
  - "[[Model gateway]]"
  - "[[Tool gateway]]"
  - "[[Agent memory]]"
created: 2026-11-09T22:07
---

# Wiring

How each agent is connected today: which path its model calls take, where its
tools come from, and where it remembers things. The design it should match is in the
handbook's [Decisions](https://github.com/h-wb/handbook/tree/main/Decisions); the flows are in
[flows.md](./flows.md).

Read a diagram left to right. Orange boxes are private, blue general, grey shared, white
outside. A solid arrow is as designed. A dotted red arrow differs from the design, and is
explained under [Differs from the design](#differs-from-the-design).

## At a glance

| Agent                       | Runs in          | Scope   | Models                                               | Tools                         | Memory                                             |
| --------------------------- | ---------------- | ------- | ---------------------------------------------------- | ----------------------------- | -------------------------------------------------- |
| Assistant (Hermes)          | Its own pod      | Private | Model gateway, own key                               | Its own gateway, in-cluster   | Private store; general, read-only                  |
| Claude Code                 | General workshop | General | Model gateway, which forwards its subscription login | General gateway, in-cluster   | General store                                      |
| OpenCode                    | General workshop | General | Model gateway                                        | General gateway, in-cluster   | General store, server + plugin                     |
| OpenCode                    | Private workshop | Private | Model gateway                                        | Private gateway, in-cluster   | Private store, server + plugin; general, read-only |
| Vibe                        | General workshop | General | Mistral directly, Vibe plan key                      | General gateway, in-cluster   | General store                                      |
| Vibe                        | Private workshop | Private | Mistral directly, Vibe plan key                      | Private gateway, in-cluster   | Private store                                      |
| Claude Code, Claude Desktop | Workstation      | General | Anthropic directly, own login                        | General gateway, from outside | General store, from outside                        |
| Codex                       | Workstation      | General | OpenAI directly, own login                           | General gateway, from outside | General store, from outside                        |
| Vibe                        | Workstation      | Private | Mistral directly, own key                            | Private gateway, from outside | Private store, from outside                        |

In the pods the tool gateways need no key: a network rule admits only that
scope's pods, and the tool servers behind them answer the gateways only. From a workstation they are reached through Envoy with a key per
scope. The general gateway lives in `llm-shared`, and the private and assistant
gateways live in `llm-private`. Both namespaces include `mcp-shared-tools` with
the same entry names. Every gateway uses inline outgoing auth; the operator
mounts the keys referenced by its scope's entries. Memory always needs the client's own key. The agents' tool and memory
servers are defined once, in dotfiles (`conf.d/agents/`), and rendered per scope.

## The assistant

Hermes, in its own pod, private scope. Its network rules allow the
destinations below and DNS, nothing else. You reach it in the messaging app,
or through its dashboard on the internal gateway. The private workshop can
also open a chat into it through an exec bridge (`hermes/app/rbac.yaml`, the
`hermes-private` provider in `paseo/private/config/paseo.json`), still deployed.

```mermaid
flowchart LR
    A["Assistant<br/>Hermes"]:::private
    L["Model gateway<br/>LiteLLM"]:::shared
    PK["Speech to text<br/>Parakeet"]:::shared
    MI["Mistral"]:::outside
    OG["OpenCode Go<br/>zero retention"]:::outside
    T["Assistant's tool gateway<br/>every tool, real names"]:::private
    M["Private memory<br/>Memini"]:::private
    G["General memory<br/>Memini"]:::general
    D["Dashboard and Hermes app<br/>LAN and tailnet"]:::private
    GW["General workshop<br/>Paseo"]:::general
    PW["Private workshop<br/>Paseo"]:::private
    A -->|"own key: trusted models only"| L
    L -->|"voice notes"| PK
    L -.->|"way back for voice"| MI
    L -->|"x-opencode-session"| OG
    A -->|"no key; writes ask first"| T
    A -->|"own client key, by plugin"| M
    A -->|"read-only key, lookups only"| G
    D -->|"password; envoy-internal only"| A
    HA["Home hub<br/>Home Assistant, edge"]:::private
    HA -->|"secret header; tailnet, envoy-internal, one path"| A
    T -->|"own token per daemon; every start asks"| GW
    T -->|"own token per daemon; every start asks"| PW
    classDef private fill:#fbe9cf,stroke:#9a5200,color:#17212b
    classDef general fill:#dde9fa,stroke:#1c58b0,color:#17212b
    classDef shared fill:#eef1f4,stroke:#5a6876,color:#17212b
    classDef outside fill:#fbfcfd,stroke:#17212b,color:#17212b
```

- Workshops: through its tool gateway (`paseo-general_*`, `paseo-private_*`), it
  can look at either daemon's profiles, workspaces and agents freely, and start an
  agent or send one a prompt after you approve that one call. The approval card
  shows the prompt's first 1200 characters; a longer prompt is cut off on your
  screen, not in what is sent. The gateway passes eight tools per daemon and
  nothing else: no terminal, no browser, no schedules. The private workshops' own
  gateway hides them, so agents cannot start agents.
- Messaging: the Bot Chat in the Hermes app receives scheduled messages. Matrix and Telegram
  are disabled. The pod's network rules allow no destination on the internet.
- Dashboard: `hermes.${SECRET_DOMAIN}` on `envoy-internal`, password sign-in. The iOS apps
  use the same address. Envoy-internal is the only way in the pod's rules allow.
- Wake-up route: one path of the same host, `/webhooks/moment`, goes to Hermes's webhook
  platform instead. Home Assistant on the edge calls it over the tailnet with a shared
  secret (`WEBHOOK_SECRET` in Bitwarden `hermes`) when one of its automations, kept by hand there,
  sees a moment (`{kind, ...details}`, such as ten minutes in a phone app). A no-model gate
  holds each kind for 90 minutes and keeps the daily budget; the route fires the `moment`
  job, which delivers to the Bot Chat ([hermes](../hermes/README.md#wake-up-route)).
- Key: `hermes-private`, trusted models only. Text is DeepSeek V4.1 Flash on OpenCode Go (zero
  retention, [Hermes](../hermes/README.md#model)); GLM 5.3 and Kimi K3.1 Pro on Go are the
  fallbacks, and Kimi reads images; Parakeet transcribes voice notes in-cluster, and
  Voxtral on Mistral's API is the way back.
- Its gateway serves the private catalogue without the search step: Hermes
  searches tools itself, and a call to any tool not marked read-only waits for
  your yes.
- The board (OpenTodo's Build workspace) is general: the gateway lists the
  build account's read tools only, and the assistant's own OpenTodo tools are
  told never to write there, so it reads your ready steps for the briefing and
  writes nothing on the board. Build work you tell it, it drafts for
  you to add.
- Some servers mark no tool read-only (arr, kubesearch and overseerr when last counted, not
  checked again), so even their lookups ask until you approve a tool for good. Tools approved
  for good are `command_allowlist` in `hermes/app/config.yaml`.
- Karakeep (`mcp-servers/karakeep`) is on the private and assistant gateways, not
  general. Saving a link runs without asking; edits, tags and deletes ask. A saved
  reel is transcribed and tagged by the same flow as one shared from the phone
  ([Karakeep](../../default/karakeep/README.md)).
- Paperless (`mcp-servers/paperless`) is available on the private and assistant gateways.
  It can update documents, create tags and make bulk edits with the API token's permissions.
- OpenTodo (in `llm-private`) holds the assistant's tasks, habits, tracked time and
  calendars, in place of TickTick. It is on the private and assistant gateways, not general.
  Its tools are read-only unless the token in `toolhive-opentodo` has the `agent` scope
  ([OpenTodo](../../default/opentodo/README.md)).
- AirTrail is on the private and assistant gateways in `llm-private`.
  Its key has full access, so logging, editing or deleting a flight asks like any write.
- Proton Mail is exposed only by the assistant gateway. ToolHive proxies `imap-mcp` in
  `llm-private`, which connects to Proton Mail Bridge over STARTTLS and registers no
  write tools. Message bodies are fenced as untrusted; supported PDF and Office attachments
  can be parsed for text up to 10 MiB, without OCR for scans
  ([Proton Mail](../../llm-private/proton-mail/README.md)).
- YNAB is on the private and assistant gateways, not general. ToolHive proxies
  `ynab-mcp` in `llm-private` in read-only mode; its personal access token could write,
  so the server's read-only mode is the guard ([YNAB](../../llm-private/ynab/README.md)).
- The video analyzer (`mcp-servers/video-analyzer`) is on every gateway, general included:
  it reads public videos by link (key frames, on-screen text, metadata) and no private data.
- Its memory plugin recalls before a turn and records after it, like the
  workshops' one. General memory it can only read.
- Routines: skills Hermes owns (`skills/routines/` on its volume), each with a
  scheduled job on Toronto time, delivered in the Bot Chat. The reminders go there every half hour from
  08:00 to 21:30 (a script with no model, at most three a day with the moments).
  The briefing at 07:00 (with yesterday's location questions), the evening
  check-in at 21:30, which closes the day, and the weekly review on Sunday at
  18:00 are nudges into the Bot Chat, where the assistant runs them and
  asks what is open with question cards
  ([Routines in the Bot Chat](../hermes/README.md#routines-in-the-bot-chat)). What each does
  is in its `SKILL.md`. A routine's message joins the chat, so you can answer it; the
  `task-followup` skill then acts on the tasks. Ask "now" or "what's next" and
  the `now` skill answers in a few lines: where you are, the next event, what is
  open today, and any workshop agent waiting on you. It cannot see your screen yet.
- A scheduled or webhook run has nobody to ask, so a call that needs a yes is refused.
  The OpenTodo task, focus, habit and timer writes and the location review's day pass
  are approved for good, so such a run can make them; the other routines and the
  moment skill are written to read only, which is an instruction and not a lock.
- Documentation: the shared `handbook` skill says how to find the one page
  that answers, and it reads pages from git through the GitHub tool. It holds
  no copy.
- Shared skills: Flux builds a ConfigMap of `handbook`, `board` and `tool-gateway`
  from pinned files in `h-wb/skills`. Hermes reads the ConfigMap at
  `/opt/shared-skills` through `skills.external_dirs`. The pod itself cannot
  reach GitHub ([hermes](../hermes/README.md#skills)).
- Skills and sub-agents are on. Hermes's bundled skills are kept out, except
  the one about itself, which it always adds back. A skill it writes itself
  waits for your yes. Sub-agents get the assistant's tools and no others. It
  cannot schedule jobs by itself.

## Claude Code in the general workshop

```mermaid
flowchart LR
    A["Claude Code<br/>general workshop"]:::general
    L["Model gateway<br/>LiteLLM"]:::shared
    AN["Anthropic"]:::outside
    T["General tool gateway<br/>curated tools"]:::general
    M["General memory<br/>Memini"]:::general
    A -->|"subscription login, gateway key"| L
    L -->|"passes it on"| AN
    A -->|"no key, network rule"| T
    A -->|"client key"| M
    classDef private fill:#fbe9cf,stroke:#9a5200,color:#17212b
    classDef general fill:#dde9fa,stroke:#1c58b0,color:#17212b
    classDef shared fill:#eef1f4,stroke:#5a6876,color:#17212b
    classDef outside fill:#fbfcfd,stroke:#17212b,color:#17212b
```

- The gateway holds no Anthropic key: a request without the subscription login
  fails instead of being billed.
- The pod has no Kubernetes credentials; cluster work goes through the tools.

## OpenCode in the general workshop

```mermaid
flowchart LR
    A["OpenCode<br/>general workshop"]:::general
    L["Model gateway<br/>LiteLLM"]:::shared
    CG["ChatGPT"]:::outside
    OG["OpenCode Go<br/>zero retention"]:::outside
    T["General tool gateway<br/>curated tools"]:::general
    M["General memory<br/>Memini"]:::general
    A -->|"gateway key"| L
    L -->|"shared login"| CG
    L -->|"x-opencode-session"| OG
    A -->|"no key, network rule"| T
    A -->|"client key, server and plugin"| M
    classDef private fill:#fbe9cf,stroke:#9a5200,color:#17212b
    classDef general fill:#dde9fa,stroke:#1c58b0,color:#17212b
    classDef shared fill:#eef1f4,stroke:#5a6876,color:#17212b
    classDef outside fill:#fbfcfd,stroke:#17212b,color:#17212b
```

- Roles today: coordinator, build and plan on ChatGPT (Sol, Terra); explorer and the
  small model on DeepSeek V4.1 Flash on Go; the reviewer on GLM 5.3 on Go.
- The pod also holds a key for OpenCode's own hosted models. No profile or mode uses them.

## OpenCode in the private workshop

```mermaid
flowchart LR
    A["OpenCode<br/>private workshop"]:::private
    L["Model gateway<br/>LiteLLM"]:::shared
    OG["OpenCode Go<br/>zero retention"]:::outside
    T["Private tool gateway<br/>every tool"]:::private
    M["Private memory<br/>Memini"]:::private
    G["General memory<br/>Memini"]:::general
    A -->|"gateway key: trusted models"| L
    L -->|"x-opencode-session"| OG
    A -->|"no key, network rule"| T
    A -->|"client key, server and plugin"| M
    A -->|"read-only key, lookups only"| G
    classDef private fill:#fbe9cf,stroke:#9a5200,color:#17212b
    classDef general fill:#dde9fa,stroke:#1c58b0,color:#17212b
    classDef shared fill:#eef1f4,stroke:#5a6876,color:#17212b
    classDef outside fill:#fbfcfd,stroke:#17212b,color:#17212b
```

- The gateway is the only provider its config allows. OpenCode's own free
  hosted models, which need no key, are switched off here.
- General memory is a second server it can only look things up in: its key is
  read-only on the store, which refuses every write.

## Claude Code, Claude Desktop and Codex on a workstation

General scope. Keys come from Proton Pass through fnox when the agent starts. The workstation
side is defined in dotfiles and not checked from here.

```mermaid
flowchart LR
    A["Claude Code, Codex<br/>workstation"]:::general
    V["Anthropic, OpenAI"]:::outside
    T["General tool gateway<br/>curated tools"]:::general
    M["General memory<br/>Memini"]:::general
    A -.->|"own login, direct"| V
    A -->|"through Envoy, key per scope"| T
    A -->|"client key"| M
    classDef private fill:#fbe9cf,stroke:#9a5200,color:#17212b
    classDef general fill:#dde9fa,stroke:#1c58b0,color:#17212b
    classDef shared fill:#eef1f4,stroke:#5a6876,color:#17212b
    classDef outside fill:#fbfcfd,stroke:#17212b,color:#17212b
    linkStyle 0 stroke:#c0271d,stroke-width:2px,stroke-dasharray:2 5
```

## Vibe on a workstation

Private scope.

```mermaid
flowchart LR
    A["Vibe<br/>workstation"]:::private
    MI["Mistral"]:::outside
    OG["OpenCode Go<br/>zero retention"]:::outside
    T["Private tool gateway<br/>every tool"]:::private
    M["Private memory<br/>Memini"]:::private
    A -.->|"own key, direct"| MI
    A -->|"through Envoy, key per scope"| T
    A -->|"client key"| M
    classDef private fill:#fbe9cf,stroke:#9a5200,color:#17212b
    classDef general fill:#dde9fa,stroke:#1c58b0,color:#17212b
    classDef shared fill:#eef1f4,stroke:#5a6876,color:#17212b
    classDef outside fill:#fbfcfd,stroke:#17212b,color:#17212b
    linkStyle 0 stroke:#c0271d,stroke-width:2px,stroke-dasharray:2 5
```

## Services that call models

Not agents, but they hold a model gateway key too.

| Service                       | Models on its key                            |
| ----------------------------- | -------------------------------------------- |
| Both memory stores            | In-cluster embeddings                        |
| Both tool gateways            | In-cluster embeddings, for tool search       |
| Paperless                     | OpenCode Go (GLM 5.3), in-cluster embeddings |
| Paperless GPT (OCR helper)    | OpenCode Go (Kimi K3.1 Pro)                  |
| Karakeep                      | ChatGPT, in-cluster embeddings               |
| Kritika (pull request review) | OpenCode Go (DeepSeek), ChatGPT, embeddings  |
| Lingarr                       | ChatGPT                                      |

## Differs from the design

1. **The private workshop has open internet.** With a shell and private data,
   a tricked agent could send data out. Kept as it is for now; whether it gets
   an allowlist is HOMEL-61 on the board.
2. **Workstation agents call their vendors directly.** The gateway is
   in-cluster only. Accepted: tool use is meant to happen in the workshops.
3. **The general workshop holds a key for OpenCode's hosted models.** A second
   path next to the gateway. Accepted for the general workshop only.

Closed on 2026-12-15:

- The general gateway shared the private catalogue. It held every private tool's
  key, could read every Secret in `llm`, and reported itself Degraded on the
  servers it was rightly kept from. It now has its own namespace and catalogue.

Closed on 2026-11-09:

- Tool servers answered any pod in the cluster directly, and private memory was
  guarded by its key alone. Both now have a network rule.
- OpenCode called Mistral's API directly with a key held in the pods, around
  the gateway and its model lists. It now uses the gateway only.
- The private workshop's OpenCode offered its vendor's free hosted models,
  which need no key. Its config now allows the gateway and nothing else.
- The location repo's clone in the general workshop held a data file and a
  notes file. Both moved to the private workshop.
- The assistant could not see tool names behind the gateway's search step. It
  now has its own gateway with the real names, and asks before a write.
- Private agents could not read general memory. The assistant and the private
  workshop now each have a read-only key and the lookup tools.
