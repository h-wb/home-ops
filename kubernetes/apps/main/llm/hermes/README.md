---
area: "[[Homelab]]"
categories:
  - "[[Resources]]"
reviewed: 2026-12-08
summary: Describes the Hermes deployment, the Bot Chat, dashboard and media processing boundaries.
topics:
  - "[[Assistant]]"
  - "[[Messaging app]]"
  - "[[Model gateway]]"
created: 2026-11-11T06:34
---

# Hermes: the assistant

The [assistant](https://github.com/h-wb/handbook/blob/main/Systems/Assistant.md), running as
`hermes-private-0` in `llm`. Surrounding services, scopes and routines are in
[Models, tools and memory](../README.md); how it connects, in [wiring](../docs/wiring.md#the-assistant).

| Path                      | What it holds                                                  |
| ------------------------- | -------------------------------------------------------------- |
| `app/config.yaml`         | Models, tools, approvals, dashboard; read-only                 |
| `app/helmrelease.yaml`    | The pod, its environment and the dashboard                     |
| `app/externalsecret.yaml` | Dashboard, workshop and wake-up credentials                    |
| `app/networkpolicy.yaml`  | What the pod may reach (who may reach it: its pod label)       |
| `app/plugins/`            | Plugins kept in git: the day review, and upstream workarounds  |
| `app/scripts/`            | The wake-up route's gate, `moment-gate.py`                     |
| `app/kustomization.yaml`  | Generates ConfigMaps, including shared skills from h-wb/skills |
| `blueprints/`             | Home Assistant blueprints for the wake-up route, not deployed  |

## Model

Every model call goes through LiteLLM with the `hermes-private` key, which lists trusted
models only (`app/virtualkey.yaml`). Text is DeepSeek V4.1 Flash on OpenCode Go, a subscription:
chats, routines and the background jobs (compression, session search, approvals). Images
are Kimi K3.1 Pro on Go, voice is Parakeet in-cluster ([Voice and images](#voice-and-images)).

```mermaid
flowchart LR
  H[Hermes] -->|text, native tool calls, streamed;<br/>x-opencode-session| LL[LiteLLM]
  LL -->|opencode-go/deepseek-v4.1-flash| G[OpenCode Go<br/>zero retention]
  LL -->|glm-5.3: fallback| G
  LL -->|kimi-k3.1-pro: second fallback, images| G
  LL -->|parakeet: voice| P[Parakeet<br/>in-cluster]
```

- **Trust.** OpenCode Go is on the trusted list for its zero-retention models only:
  those marked `zdr: true` and `training: false` in
  [its model list](https://opencode.ai/inference/go/v1/models) (GLM, Kimi, DeepSeek, Qwen, MiniMax).
  Its GPT, Claude, Grok and Gemini models keep data 30 to 55 days and must not run here.
  The key's model list enforces it: a `/model` switch to anything else is refused. Hosts
  are not named; OpenCode says it passes prompts through without storing them.
- **DeepSeek's agreement.** OpenCode renews its zero-retention agreement with DeepSeek monthly. The
  `deepseek-agreement` job fails when the published end date has passed, and `OpenCodeGoModelNotPrivate`
  fires when the list drops the zero-retention mark. To go back, in one change: put GLM 5.3 in its
  place everywhere in `app/config.yaml` (the default and the background jobs under `auxiliary`) and
  take DeepSeek off the key.
- **The Go workspace.** Its saved privacy settings must stay: Europe & United States
  only, paid endpoints that train blocked.
- **Fallback.** If DeepSeek fails or refuses, the same turn goes to GLM 5.3, then to Kimi K3.1 Pro
  (`fallback_providers`). All are on the same plan: a used-up plan window, a blocked
  account or a missing key stops them all.
- **Wiring.** Go wants a stable `x-opencode-session` per conversation. Hermes sends it
  (`session_affinity_header` in `app/config.yaml`) and LiteLLM forwards it to Go's models
  only (`model_group_settings` in `litellm/app/litellmproxy.yaml`). The model, its key
  (`OPENCODE_GO_API_KEY` in the Bitwarden item `litellm`) and its user agent are in
  `litellm/app/models/opencode.yaml`. Without the header Go refuses every call and the
  fallback fails the same way, so check LiteLLM's logs after a change. A call with no
  conversation id (image reading, other background calls) sends the fixed `hermes-oneshot`
  instead (`extra_headers`): Hermes v1.1.1 leaves the header out there.
- **Rotate the Go key.** Create the replacement in the OpenCode Go console with
  **Models: Request**, then replace `OPENCODE_GO_API_KEY` in the Bitwarden item
  `litellm`. Wait for the `litellm-secret` ExternalSecret to refresh (up to 15
  minutes). LiteLLM pods read the key at startup, and the operator does not roll
  them for this same-namespace secret. It also undoes `kubectl rollout restart`.
  Run `kubectl -n llm delete pod <litellm-pod>` for each old pod, one at a time,
  waiting for its replacement to be Ready before deleting the next. Send a test
  request through the Go model and check LiteLLM's logs for upstream auth errors.
- **Models.** `opencode-go/deepseek-v4.1-flash` everywhere, the routines included (they run in the Bot Chat, on its model).
  Not GLM 5.3 Flash or Kimi K3: on Go their streams are reported to stop early or stall.
  GLM 5.3 and Kimi K3.1 Pro are the fallbacks, and Kimi reads images. A chat keeps the model it
  started with: send `/new` after a change.
- **Long chats.** A chat is compressed at 150k tokens (`compression.threshold_tokens`): every call
  resends the whole chat, and Hermes's default would wait for 500k. `/compress` does it at once.

## Messaging

Use the Bot Chat in the official Hermes app for conversations and scheduled messages. The
app connects to the [dashboard](#dashboard) over the LAN or tailnet. Matrix and Telegram are explicitly
disabled in `app/config.yaml`, even if credentials remain on the data volume.
The [Continuwuity homeserver](../../default/continuwuity/) is offline. To bring it
back, uncomment `./continuwuity/ks.yaml` in the [default namespace kustomization](../../default/kustomization.yaml).
Flux recreates the data volume and kopiur restores it from the latest available backup.

### Routines in the Bot Chat

You talk to the assistant in the Hermes app, in the assistant's Bot Chat: one
conversation read like texts. Its three rituals arrive there: the briefing at 07:00, the
evening check-in at 21:30, which closes the day, and the weekly review on Sunday at 18:00.
Each is a job with no model that posts "Run the <name> routine." into the Bot Chat
(`--deliver bot-chat`), Hermes's own ([Skills](#skills)); change its time in Hermes (ask the
assistant). The
assistant runs the routine there as one turn of the conversation, on the chat's own model, so
your reply has its context. With push set up (below), its reply can buzz your phone. The message asks
in words, since nobody is there when it is sent; once you reply, what is still open comes as
a question card (Hermes's `clarify`), answered by taps. Numbers can come as an ` ```html `
block, opened with View. The format is in Hermes's SOUL.md.

Location questions come in the evening, in the Hermes app, as one card: the day's map, its stops and
at most three questions ([The day review](#the-day-review)). Your answers are saved right away, or by
the next morning's pass when Dawarich is still working on the day.

That pass has a conversation of its own, the Location chat (`location-review`): one Hermes (private)
agent in the private Paseo, with its web lookups off so no private place or query leaves through
them. Paseo prompts it every morning at 06:45 with "Run the location-review routine."

The prompt is a Paseo heartbeat, which keeps one agent and so one Hermes session; a Paseo
schedule would start a new agent, and a new chat, every morning. It lives in the private
Paseo, not here. To set it up again, start a Hermes (private) agent there, then from a
terminal in that Paseo:

```sh
PASEO_AGENT_ID=<the agent's id> paseo heartbeat create --cron "45 6 * * *" \
  --timezone America/Toronto --name location-review "Run the location-review routine."
```

OpenTodo's own notifications are off.

The Bot Chat must exist before the first delivery reaches it, and only a delivery may create
it: one made with `hermes chat -c "Bot Chat" --create-if-missing` belongs to the command
line, and no app can send to it. On a new data volume, the first scheduled routine creates
it; to have it at once:

```sh
kubectl -n llm exec -it hermes-private-0 -c hermes -- hermes cron run daily-briefing
```

The official Hermes app (Hermes Agent by Nous Research, iOS 26+) pairs through
`hermes-mobile-app-connector` (enabled in `app/config.yaml`), and pushes through it: finished
turns, questions and Bot Chat deliveries. Its previews are AES-256-GCM sealed on the pod, so
the relay sees device tokens and timing, never the text. The app names its relay when it
pairs (`plugin-data/hermes-mobile-push/pairing.json`): `mobile-push-relay.nousresearch.com`,
which is in `NO_PROXY` and the egress policy. A pairing that names another relay pushes
nothing until that host is added too. The connector's phone tools (`mobile_device`:
calendar, health, contacts, location) are disabled.

### Voice and images

Voice notes are transcribed by Parakeet (`llm/parakeet`, NVIDIA's open model on the nodes' CPUs)
through the internal LiteLLM proxy, in English, by our
`litellm-stt` plugin (`app/plugins/litellm-stt`): Hermes ignores its built-in `openai` provider
when the managed config picks it
([#171794](https://github.com/NousResearch/hermes-agent/issues/171794)). Once that is fixed, go
back to `openai`, with `cloud_trim_silence: false`: its silence trim cuts quiet phone speech. The official app's always-visible mic sends a voice note
as a plain audio file and never asks for a transcript
([#171166](https://github.com/NousResearch/hermes-agent/issues/171166)); the community
plugin `hermes-mobile-voice` (Hermes's catalog) transcribes
that file with the same setup before the model answers. Images are analyzed to text by Kimi K3.1 Pro on OpenCode Go
through the same proxy.
Answers are text. Audio stays in the cluster; images go to OpenCode Go to process them.
To go back to Voxtral on Mistral's API, still on the key, set `stt.litellm.model` to
`mistral/voxtral-mini-latest` in `app/config.yaml`.

For a stop on a Dawarich day that nothing else can name, Hermes can list the photos taken then
(`day_photos`) and open a few (`photo_show`). Both are `dawarich-ops` tools that read Immich through
Dawarich's own connection, so Hermes holds no Immich key. A photo it opens is analyzed like any
other image. The general gateway does not list them.

## Plugins

Hermes owns its plugins, as it owns its routines: they live in `plugins/` on its data volume,
whose backups are their only copy, and Hermes records where each came from. The apps install
and update their own over the dashboard. The Hermes app's connector comes from Hermes's catalog, at the pin of the running image. `plugins.auto_apply: false` in
`app/config.yaml`: an update waits until you tap it in an app or the dashboard. Which plugins
load is `plugins.enabled` there, and the chat cannot install any (the `catalog` toolset is off).

Without Memini the assistant runs with no memory. A new volume with no backup has none of
these plugins: see [Empty volume](#empty-volume).

The exception is `app/plugins/`: small plugins of ours, one folder each, mounted read-only
beside Hermes's built-in plugins (`/opt/hermes/plugins`), which every profile reads: `plugins/` on
the volume belongs to one profile. Nothing copies or installs them, and no app can update them. Most work
around an upstream bug, and a workaround goes there whenever a plugin can do it. `day-review` is
a feature of our own ([The day review](#the-day-review)).

- **To add one:** the folder (a workaround carries a `workaround:` line, [Skills](#skills)), a ConfigMap in
  `app/kustomization.yaml`, a mount in `app/helmrelease.yaml`, its name in `plugins.enabled`. A `kind: backend` plugin loads from
  that folder even when it is not listed; the mount is what turns it on.
- **To drop one:** remove those four.

Installs reach GitHub directly: `github.com` is in `NO_PROXY` (`app/helmrelease.yaml`) and in
the `hermes-private-installs` policy (`app/networkpolicy.yaml`).

### The day review

`day-review` shows one day of Dawarich as a card in the chat: the map with its routes, the stops and
rides, at most three questions, and one button that sends the answers as a message. Hermes calls
`day_review` with its guesses and questions; the plugin reads the day itself and writes nothing in
Dawarich. Hermes saves the day with its usual tools.

```mermaid
sequenceDiagram
    participant H as Hermes
    participant P as day-review
    participant D as dawarich-ops
    participant A as Any Hermes app
    H->>P: day_review(day, guesses, questions)
    P->>D: day_plan, photo_show
    P->>P: write the card as an HTML file in the chat's folder
    P-->>H: open questions and the card's lines
    H->>A: message with the card's lines
    A->>H: "Location review DATE: ..." when you tap the button
    H->>D: saves the day
```

- **Where it works.** `day_review` is one of the `file` tools, in every profile. Paseo (ACP) sessions,
  the Location chat among them, have no `file` tools, so no card.
- **Nothing to install.** The card is a file shown with Hermes's own `::preview`, so the phone,
  desktop and browser apps need no plugin of their own.
- **Where data goes.** The files, with any photo in them, stay in the sandbox. The card loads its map
  from OpenFreeMap and its library from unpkg, so OpenFreeMap sees which area is looked at, never the
  stops or routes.

### Empty volume

A lost volume comes back from its latest backup (kopiur), with everything below in it. Only
with no backup at all, set Hermes up by hand once. The `chown` is needed because the mount
from git creates the folder as root:

```sh
kubectl -n llm exec -it hermes-private-0 -c hermes -- sh
chown hermes:hermes /data/hermes/scripts
h="s6-setuidgid hermes /opt/hermes/bin/hermes"
$h skills opt-out --remove --yes
$h config set skills.external_dirs '["/opt/shared-skills"]'
$h config set skills.index_desc_limit 1024
$h plugins install https://github.com/eleboucher/memini-hermes --no-enable --yes-deps
$h plugins install hermes-mobile-app-connector --enable --yes-deps
$h plugins install hermes-mobile-voice --no-enable --yes-deps
```

Then restart the pod. The two `skills` settings are in Hermes's own config because it reads
them nowhere else ([#90040](https://github.com/NousResearch/hermes-agent/issues/90040)): the
folder of the shared skills, and how much of each description the model sees (the default,
60 characters, cuts off when to use a skill). Memini takes `--no-enable` because the managed
`memory.provider` already selects it.

## Web search

The `web`/`search` toolsets are on: `web_search` goes to the in-cluster [SearXNG](../searxng/)
(`web.search_backend: searxng`, `SEARXNG_URL` in `app/managed.env`), `web_extract` to the
self-hosted [Firecrawl](../firecrawl/) (`web.extract_backend: firecrawl-rest`, `FIRECRAWL_API_URL`,
no API key: `USE_DB_AUTHENTICATION=false`, reachable only by this pod). `web.keyless_fallback:
false`, so nothing ever falls back to the anonymous SaaS tiers. GitHub, for
[plugins](#plugins), is the pod's only internet: `app/networkpolicy.yaml` admits
the two services and those hosts, and the agent's own requests still go through the fail-fast proxy. A query still leaves
to SearXNG's upstream engines, so Paseo (ACP) sessions keep the web toolsets off —
`platform_toolsets.acp` in `app/config.yaml` lists no web toolset, which is what keeps the
Location chat's lookups off.

Hermes's own `firecrawl` backend does not work here: its Python SDK always sends `storeInCache`
and `maxAge`, which the self-hosted server rejects
([firecrawl#6133](https://github.com/firecrawl/firecrawl/issues/6133)). Our `firecrawl-rest`
plugin (`app/plugins/firecrawl-rest`) calls the server directly with only the fields it
accepts, so the SDK is not installed. HOMEL-228 goes back to `firecrawl` once a fixed SDK ships
with Hermes, or the server accepts the two fields. The Firecrawl MCP server in the tool gateway
(`firecrawl_firecrawl_scrape`, `_map`, `_search`, [mcp-servers/firecrawl](../toolhive/mcp-servers/firecrawl/))
also reads pages, without asking.

## Approvals

Each server's `trust` decides what asks. An `untrusted` server asks before every call,
reads included (Hermes ignores read-only hints there). The assistant's tool gateway is
two entries: `tools` (trusted) has the reads and the writes that only add or log, listed
in `app/config.yaml`, and they run without asking; `tools_ask` (untrusted) has every
other tool, new ones included. The managed config sets no `command_allowlist`, so an
"Always" answered in chat is kept in Hermes's own config; a managed list would replace it.

## Browser

The `playwright` MCP entry connects directly to the internal `playwright`
Service, separate from the ToolHive catalogue so Hermes can apply its browser
approvals. Flux waits for the [standalone browser app](../playwright/) before
updating Hermes. Playwright and headless Chromium run with an in-memory profile,
no Hermes mounts or credentials, and no public route. The network policies allow
MCP ingress from private Hermes only and give the browser cluster DNS and public
IPv4 HTTP(S); Hermes itself has no direct internet egress.

Hermes can send data to a website through the browser, so this is not a data-loss
boundary; approvals are. Only the tools in `tools.include` are registered (no
JavaScript, uploads, cookies or storage). Opening and reading pages (navigate, back,
snapshot, screenshot, hover, wait, tabs, close) runs without asking, as `web_extract`
does. Clicking, typing, choosing, key presses and dialogs cost more than the chat's
limit, so they ask every time with Allow Once only and no "always", and a scheduled run
cannot use them. Paseo sessions, the Location chat
among them, do not get the browser at all (`platform_toolsets.acp` lists every other
server; add a new one there too).

There is one browser for every chat: Hermes keeps one MCP session per server, so
tabs, cookies and logins are shared by all chats and sub-agents until the pod restarts
or a chat calls `browser_close`. Do not sign in to anything there. After the pod
restarts, Hermes's next call finds its session gone and opens a new one; a call that
could have changed something is not replayed but reported as uncertain.

## Sandbox

The `terminal` and `file` toolsets run over SSH in the [hermes-sandbox](../hermes-sandbox/)
pod (`terminal.backend: ssh` in `app/config.yaml`): a separate sshd pod with a scratch disk,
no keys and no network egress, so a command a crafted email tricks Hermes into running lands
there, not in this pod. The client key and the pinned sshd host key come from the Bitwarden
item `hermes-sandbox` and are mounted at `/opt/data/.ssh`, the hermes user's passwd home:
OpenSSH looks there, not in `$HOME`. `terminal.env_passthrough` is empty, so no environment
variable from this pod reaches a sandbox command. Hermes copies its skills and attachment
cache into the sandbox; `terminal.sync_back_max_bytes: 0` stops it copying changes back, so
the sandbox cannot rewrite a skill. `HERMES_WRITE_SAFE_ROOT` (`app/helmrelease.yaml`) limits the
file tools to the sandbox's `/home/agent` and `/tmp`. `code_execution` stays off: its scripts can call
`web_extract` back through Hermes, a way out of a sandbox that otherwise has none, and
`terminal` already runs Python there. Sub-agents get the same sandboxed shell. The network
policies allow only this pod to reach the sandbox on 2222 and give the sandbox no egress.
The sandbox also has NAS folders: `~/files` for files to and from the owner, and
`~/outbox/<app>` folders that Paperless, Calibre and Immich import from
([hermes-sandbox](../hermes-sandbox/README.md)).

## Proton Mail

Hermes reads Proton Mail through the assistant gateway and ToolHive's `imap-mcp` proxy.
The `proton-mail_*` tools run without asking, and imap-mcp registers no write tools.
Message bodies are fenced as untrusted, and Hermes can extract text from supported PDF
and Office attachments up to 10 MiB. Scanned PDFs have no text to extract. See
[Proton Mail for Hermes](../../llm-private/proton-mail/README.md#risks-and-limits).

## YNAB

Hermes reads YNAB through the assistant gateway and ToolHive's `ynab` proxy. The
`ynab_*` tools run without asking; the server is in read-only mode and lists no write
tools. See [YNAB for Hermes](../../llm-private/ynab/README.md#risks-and-limits).

## Skills

Hermes owns its routines, its `SOUL.md` and its schedules, like most Hermes installs: they live on its data volume (`skills/routines/<name>/SKILL.md`, `SOUL.md`, `cron/jobs.json`) and are changed there, from chat or the dashboard. Nothing in git holds them; the volume's backups (kopiur, hourly) are their only copy. Skill writes apply directly in every profile because `app/config.yaml` sets `skills.write_approval: false` in the shared managed config. The assistant's `cronjob` tool is on: it may create and change schedules, after saying what and when (SOUL.md, "Your routines"); scheduled commands that require terminal approval are still denied (`cron_mode: deny`). Cron runs job scripts from `scripts/` on the data volume, in this pod. One script is versioned in `app/scripts/`: `moment-gate.py`. It is mounted read-only into that folder. Three more, `routine-*.py`, live only on the volume and its backups. They are a stopgap until those jobs run as agent routines again; until then, edit them with `kubectl exec`.

The assistant cannot add or change a script itself, by design. Its file tools write in the sandbox, which cron never reads, and nothing syncs back. A new recurring job should be a routine that runs as an agent, or a webhook route with `--deliver-only` for a fixed message, rather than a script.

Workarounds for upstream bugs carry a `workaround: <owner>/<repo>#<n>` line (`app/plugins/`,
`app/acp-shim.py`, `app/config.yaml`). The Renovate review of a Hermes upgrade looks them up and
says which can go (`.kritika/renovate.md`); find them with `git grep -n 'workaround: '`.

Hermes also reads three shared skills from [h-wb/skills](https://github.com/h-wb/skills) at `/opt/shared-skills` (`skills.external_dirs` in its own config, [Empty volume](#empty-volume)).

```mermaid
flowchart LR
  S["h-wb/skills at a pinned commit"] -->|"Flux fetches three SKILL.md files"| C["hermes-shared-skills ConfigMap"]
  C -->|"/opt/shared-skills, read-only"| H[Hermes]
```

- `handbook` covers finding documentation; `board` covers reading and updating the build board; `tool-gateway` covers using the gateway. Hermes's gateway exposes the board's reads and five writes, never trash or projects ([Models, tools and memory](../README.md)).
- Kustomize fetches the files listed in `app/kustomization.yaml` at their pinned commit. Renovate follows `main` of h-wb/skills and opens pin updates. Reloader handles ConfigMap changes. The Hermes pod reaches GitHub for its plugins only ([Plugins](#plugins)). If GitHub is unavailable during a build, Flux retries and keeps the last applied ConfigMap.
- To change the skill list, update the ConfigMap generator and the projected paths in `app/helmrelease.yaml` together.
- A routine is a skill only the assistant runs, kept on its volume; a skill other agents use goes to h-wb/skills.

## Wake-up route

Home Assistant tells the assistant about a moment, and the assistant offers one thing that
fits it in the Bot Chat, or says nothing (HOMEL-47 on the board). The route is Hermes's own webhook
platform, `moment` in `app/config.yaml` (`platforms.webhook`):
`POST https://hermes.${SECRET_DOMAIN}/webhooks/moment` with `{kind, ...details}`, for example
`{"kind": "scroll", "app": "<app>", "minutes": 12}`. That one path goes to the route's port,
8644; the rest of the host stays the dashboard. Kinds are open-ended: what decides that a
moment happened is a Home Assistant automation, made from a blueprint in `blueprints/`.

```mermaid
sequenceDiagram
    participant P as iPhone Shortcuts
    participant HA as Home Assistant (edge)
    participant E as envoy-internal (main)
    participant H as Hermes
    participant J as moment job
    participant N as Bot Chat
    P->>HA: input_text.phone_app = the app, or empty on close, over the tailnet
    Note over HA: the blueprint: the same app for ten minutes
    HA->>E: POST {kind, details} + secret, over the tailnet
    E->>H: /webhooks/moment only
    Note over H: moment-gate.py: cooldown per kind, daily budget
    H->>J: fires the job, the moment as its context
    J->>N: one or two sentences, or nothing
```

- **The secret** is `WEBHOOK_SECRET` in the Bitwarden item `hermes`, read into the Secret `hermes-webhook`
  (`app/externalsecret.yaml`), which also turns the platform on; Home Assistant keeps a
  copy in its `secrets.yaml`. Home Assistant cannot sign a body, so it sends the secret as
  a header (`X-Gitlab-Token`, the route's `signature: gitlab`); a wrong one gets the same
  404 as an unknown route.
- **Who can reach it.** The pod admits envoy-internal only (its pod label). Home Assistant
  reaches that gateway over the tailnet: main's subnet router advertises its address
  (`TAILSCALE_ROUTES` in `network/tailscale/ks.yaml`) and the edge node accepts routes.
  Nothing resolves internal names on the edge, so Home Assistant calls the address with
  the host as a header and does not check the certificate; the tailnet carries it
  encrypted.
- **The gate**, `app/scripts/moment-gate.py`, with no model: one moment of a kind per 90
  minutes, with a daily budget of 3 stored in `reminders.json`.
  A moment that passes counts, even if the skill then finds nothing to offer.
  It keeps the kind, a short slug, and only the details `app`, `place`, `mode` (names, 40
  characters at most) and `minutes`; everything else is dropped.
- **The run.** The route fires the `moment` job by name (`cron_job`, a job of Hermes's own; keep its name),
  the moment as its context. The job runs the `moment` skill with nobody to approve a write,
  so it only reads OpenTodo, and delivers its message to the Bot Chat. The assistant passes
  it on there, where a "yes" starts the offered task's timer (`start_timer`, approved for
  good).
- **The log.** Each moment's message and what you answered, or your silence, is in the Bot
  Chat; a yes is also a time entry with the note `moment: <kind>`. The
  weekly review does not read them yet (HOMEL-52).

### Setup

Home Assistant cannot make a helper from a blueprint or a `rest_command` outside YAML, so
those two steps stay by hand; the automation is the blueprint in this folder.

1. In the Bitwarden item `hermes`, a field `WEBHOOK_SECRET`: a long random string.
2. On the iPhone: Tailscale with VPN On Demand, then the Home Assistant app, signed in to
   the edge Home Assistant, with the Focus sensor on. On the Mac, the Home Assistant app too.
3. In Home Assistant's `secrets.yaml`, the address of main's internal gateway (the one its
   Tailscale router advertises), the host and the secret; in `configuration.yaml`, the call.
   Then restart Home Assistant:

   ```yaml
   # secrets.yaml
   hermes_moment_url: https://<internal gateway address>/webhooks/moment
   hermes_host: hermes.<your domain>
   hermes_webhook_secret: <WEBHOOK_SECRET from the hermes item>
   ```

   ```yaml
   # configuration.yaml
   rest_command:
     hermes_moment:
       url: !secret hermes_moment_url
       method: post
       verify_ssl: false
       content_type: application/json
       headers:
         Host: !secret hermes_host
         X-Gitlab-Token: !secret hermes_webhook_secret
       payload: >-
         {{ {"kind": kind, "app": app | default(""), "minutes": minutes | default(""),
             "place": place | default(""), "mode": mode | default("")} | to_json }}
   ```

4. In Settings, Devices & services, Helpers, a Text helper named `Phone app`
   (`input_text.phone_app`).
5. In Shortcuts, Automation, two personal automations on the apps to watch, each with Run
   Immediately on and Notify When Run off:
   - App, the apps, Is Opened. Action: Home Assistant, Perform action,
     `input_text.set_value` on `input_text.phone_app`, value the Shortcut Input (as text).
   - App, the same apps, Is Closed. The same action with an empty value.
6. In Settings, Automations & scenes, Blueprints, Import Blueprint, the URL of
   [`blueprints/scroll-moment.yaml`](blueprints/scroll-moment.yaml) on GitHub. Create an
   automation from it with the `Phone app` helper and the phone's and the Mac's Focus
   sensors. To update it after a change here, import the same URL again and overwrite.

The scroll moment fires when one app has stayed open for ten minutes, between 08:00 and
23:00, with no Focus on (the companion apps report whether a Focus is on, not which one).
A Home Assistant restart drops a wait in progress, and a close the phone missed leaves the
old app in the helper, so opening that same app again starts no new wait.

To try it, set `input_text.phone_app` to `Test` from the developer tools and wait the minutes
(or call `rest_command.hermes_moment` with `kind: test`):
the route answers `202` when it starts a run and `200` with `ignored` when the gate holds
it. Another moment is another automation that calls `rest_command.hermes_moment` with its
own `kind` and details; the skill handles kinds it does not know from their name.

The tailnet policy allows everything today. Once it is tightened, with `hosts` entries for
the three addresses, these paths need:

```json
{ "action": "accept", "src": ["edge-node"], "dst": ["internal-gateway:443"] },
{ "action": "accept", "src": ["autogroup:member"], "dst": ["home-assistant:8123"] }
```

`edge-node` is the edge node's own tailnet address (Home Assistant runs on the node's
network, so the call starts there), `internal-gateway` main's internal gateway, and
`home-assistant` Home Assistant's address on the edge LAN, reached through the node's
subnet route.

## Dashboard

`https://hermes.${SECRET_DOMAIN}` on `envoy-internal`: LAN and tailnet only,
username `hermes`. It serves the browser Webapp and the Hermes Mobile app,
which connects to the same address. The gateway serves it itself
(`webapp` in `app/config.yaml`, port 9119); the image's separate dashboard service,
deprecated in v1, stays off. Away from home the phone reaches it
over the VPN, and resolves the name only because the router forwards the domain to
k8s-gateway.

Two sign-ins: **Kanidm** and the **password**. Kanidm is a public PKCE client
named `hermes`, open to the `admins` group only (the `oidc` component in `ks.yaml`, `dashboard.oauth` in
`app/config.yaml`). Use it for the browser and the official Hermes app, whose Browser
method goes through the gateway's own sign-in page.
Hermes checks Kanidm's discovery, keys and token endpoints itself. In the cluster
`idm.${SECRET_DOMAIN}` resolves to Cloudflare, so `hostAliases` in
`app/helmrelease.yaml` points it at envoy-external, and the NetworkPolicy allows
that one hop.

Both sign-ins are admin logins: the dashboard edits Hermes's own settings and
runs chats with the assistant's tools. The managed config (`/etc/hermes`) still
wins over anything set there.

## Logs

Hermes writes its logs to files under `$HERMES_HOME/logs`, not to stdout. The `logs` sidecar
(`app/helmrelease.yaml`) follows `errors.log` and `gateway.log` there, so they reach
VictoriaLogs with the pod's other output (container `logs`). `agent.log` stays on the volume:
it carries tool calls and message text. Read it in the pod with `hermes logs`.

## Credentials

All in the Bitwarden item `hermes`. The dashboard and wake-up route are optional and
stay off until their required credentials exist.

| Field                      | Value                                                                              |
| -------------------------- | ---------------------------------------------------------------------------------- |
| `DASHBOARD_PASSWORD`       | The dashboard's sign-in; without it the gateway keeps the dashboard off (optional) |
| `DASHBOARD_SESSION_SECRET` | Any random string; keeps sign-ins across restarts                                  |
| `WEBHOOK_SECRET`           | Turns the wake-up route on and is its secret; Home Assistant keeps a copy          |

The OpenCode Go key is `OPENCODE_GO_API_KEY` in the Bitwarden item `litellm`, not here.

The sandbox's SSH credential is the separate Bitwarden item `hermes-sandbox`
(`PRIVATE_KEY`/`PUBLIC_KEY` for the assistant's client key, `HOST_KEY`/`HOST_KEY_PUB` for
sshd's pinned host key); see [hermes-sandbox](../hermes-sandbox/README.md#credentials).
