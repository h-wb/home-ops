---
area: "[[Homelab]]"
categories:
  - "[[Resources]]"
reviewed: 2026-12-08
summary: Describes the Hermes deployment, Vory Bot Chat, dashboard and media processing boundaries.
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
| `app/init.sh`             | The init container: skills, scripts, Firecrawl, plugin seeds   |
| `app/scripts/`            | The reminders script and the wake-up route's gate              |
| `app/kustomization.yaml`  | Generates ConfigMaps, including shared skills from h-wb/skills |

## Model

Every model call goes through LiteLLM with the `hermes-private` key, which lists trusted
models only (`app/virtualkey.yaml`). Text is GLM 5.3 on OpenCode Go, a subscription:
chats, routines and the background jobs (compression, session search, approvals). Images
are Kimi K3.1 Pro on Go, voice is Voxtral on Mistral's API ([Voice and images](#voice-and-images)).

```mermaid
flowchart LR
  H[Hermes] -->|text, native tool calls, streamed;<br/>x-opencode-session| LL[LiteLLM]
  LL -->|opencode-go/glm-5.3| G[OpenCode Go<br/>zero retention]
  LL -->|kimi-k3.1-pro: fallback, images| G
  LL -->|voxtral: voice| M[Mistral API]
```

- **Trust.** OpenCode Go is on the trusted list for its zero-retention models only:
  those marked `zdr: true` and `training: false` in
  [its model list](https://opencode.ai/inference/go/v1/models) (GLM, Kimi, Qwen, MiniMax).
  Its GPT, Claude, Grok and Gemini models keep data 30 to 55 days and must not run here.
  The key's model list enforces it: a `/model` switch to anything else is refused. Hosts
  are not named; OpenCode says it passes prompts through without storing them.
- **The Go workspace.** Its saved privacy settings must stay: Europe & United States
  only, paid endpoints that train blocked.
- **Fallback.** If GLM 5.3 fails or refuses, the same turn goes to Kimi K3.1 Pro on Go
  (`fallback_providers`). Both are on the same plan: a used-up plan window, a blocked
  account or a missing key stops both.
- **Wiring.** Go wants a stable `x-opencode-session` per conversation. Hermes sends it
  (`session_affinity_header` in `app/config.yaml`) and LiteLLM forwards it to Go's models
  only (`model_group_settings` in `litellm/app/litellmproxy.yaml`). The model, its key
  (`OPENCODE_GO_API_KEY` in the Bitwarden item `litellm`) and its user agent are in
  `litellm/app/models/opencode.yaml`. Without the header Go refuses every call and the
  fallback fails the same way, so check LiteLLM's logs after a change.
- **Rotate the Go key.** Create the replacement in the OpenCode Go console with
  **Models: Request**, then replace `OPENCODE_GO_API_KEY` in the Bitwarden item
  `litellm`. Wait for the `litellm-secret` ExternalSecret to refresh (up to 15
  minutes). LiteLLM pods read the key at startup, and the operator does not roll
  them for this same-namespace secret. It also undoes `kubectl rollout restart`.
  Run `kubectl -n llm delete pod <litellm-pod>` for each old pod, one at a time,
  waiting for its replacement to be Ready before deleting the next. Send a test
  request through the Go model and check LiteLLM's logs for upstream auth errors.
- **Models.** `opencode-go/glm-5.3` everywhere, the routines included (they run in the Bot Chat, on its model).
  Not GLM 5.3 Flash or Kimi K3: on Go their streams are reported to stop early or stall.
  Kimi K3.1 Pro is the fallback and reads images.

## Messaging

Use the Bot Chat in Vory for conversations and scheduled messages. Vory connects to
the [dashboard](#dashboard) over the LAN or tailnet. Matrix and Telegram are explicitly
disabled in `app/config.yaml`, even if credentials remain on the data volume.
The [Continuwuity homeserver](../../default/continuwuity/) is offline. To bring it
back, uncomment `./continuwuity/ks.yaml` in the [default namespace kustomization](../../default/kustomization.yaml).
Flux recreates the data volume and kopiur restores it from the latest available backup.

Reminders use no model: `app/scripts/task-reminders.py` runs every half hour
as a no-agent job, reads OpenTodo's timed tasks and calendar events through the
tool gateway and prints what starts in the next half hour, each item once, into the
Bot Chat, where the assistant passes it on in a line. Over 3 a day it holds the rest
for the briefing and the evening check-in. Moments ([Wake-up route](#wake-up-route))
count against the same 3.

### Routines in the Bot Chat

You talk to the assistant in the Vory app, in the assistant's Bot Chat: one
conversation read like texts. Its three rituals arrive there: the briefing at 07:00, the
evening check-in at 21:30, which closes the day, and the weekly review on Sunday at 18:00.
Each is a job with no model that posts "Run the <name> routine." into the Bot Chat
(`--deliver bot-chat`), Hermes's own ([Skills](#skills)); change its time in Hermes (Vory's
settings, or ask the assistant). The
assistant runs the routine there as one turn of the conversation, on the chat's own model, so
your reply has its context. With push set up (below), its reply can buzz your phone. The message asks
in words, since nobody is there when it is sent; once you reply, what is still open comes as
a question card (Hermes's `clarify`), answered by taps. Numbers can come as an ` ```html `
block, opened with View. The format is in Hermes's SOUL.md.

Location questions have a conversation of their own, the Location chat (`location-review`):
one Hermes (private) agent in the private Paseo, where the map of a day is drawn as a card
(the genui plugin draws ` ```ui ` blocks; SOUL.md, "Paseo cards"), with its web lookups
off so no private place or query leaves through them. It is the same conversation in Vory.
Paseo prompts it every morning at 06:45 with "Run the location-review routine." It fixes
what needs no one and asks the rest there. The briefing and the evening check-in only add a
line linking to it (`vory://chat/<session id>`, found by that prompt with `session_search`);
today's answers given there in the evening are saved and applied the next morning.

The prompt is a Paseo heartbeat, which keeps one agent and so one Hermes session; a Paseo
schedule would start a new agent, and a new chat, every morning. It lives in the private
Paseo, not here. To set it up again, start a Hermes (private) agent there, then from a
terminal in that Paseo:

```sh
PASEO_AGENT_ID=<the agent's id> paseo heartbeat create --cron "45 6 * * *" \
  --timezone America/Toronto --name location-review "Run the location-review routine."
```

OpenTodo's own notifications are off, so reminders come from the assistant's Bot Chat.

The Bot Chat must exist before the first delivery reaches it, and only a delivery may create
it: one made with `hermes chat -c "Bot Chat" --create-if-missing` belongs to the command
line, and no app can send to it. On a new data volume, the first scheduled routine creates
it; to have it at once:

```sh
kubectl -n llm exec -it hermes-private-0 -c hermes -- hermes cron run daily-briefing
```

Push comes from Vory's `vory-push` plugin (enabled in `app/config.yaml`), which seals each notification on the pod and posts it to Vory's relay, a
Cloudflare Worker that forwards it to Apple: the relay sees device tokens, session ids and
timing, never the text. The app writes the relay's address into its device file
(`push/devices/` on the data volume) when you pair it, and its settings
(`push/hermes-push.conf`) too. Until the relay's name is in `NO_PROXY` and an egress policy
(`app/networkpolicy.yaml`), the pod cannot reach it and nothing pushes. The app installs
and updates the plugin itself ([Plugins](#plugins)).
With relay access, scheduled jobs push only when they fail (`notify_cron`), and a
routine's reply pushes as a Bot Chat reply.

The official Hermes app (Hermes Agent by Nous Research, iOS 26+) pairs through
`hermes-mobile-app-connector` (enabled in `app/config.yaml`), on trial next to Vory. Its previews are AES-256-GCM sealed on the pod. The relay address
comes from the app when it pairs, so its push has the same gap as Vory's until that
host gets an egress rule. The connector's phone tools (`mobile_device`: calendar,
health, contacts, location) are disabled.

### Voice and images

Voice notes are transcribed by Voxtral through the internal LiteLLM proxy, in English,
with no silence trim. Images are analyzed to text by Kimi K3.1 Pro on OpenCode Go
through the same proxy.
Answers are text. Audio goes to Mistral's API and images to OpenCode Go to process them.

## Plugins

Hermes owns its plugins, as it owns its routines: they live in `plugins/` on its data volume,
whose backups are their only copy, and Hermes records where each came from. The apps install
and update their own over the dashboard. Vory pushes `vory-push`; the Hermes app's connector
comes from Hermes's catalog, at the pin of the running image. `plugins.auto_apply: false` in
`app/config.yaml`: an update waits until you tap it in an app or the dashboard. Which plugins
load is `plugins.enabled` there, and the chat cannot install any (the `catalog` toolset is off).

On an empty volume `app/init.sh` installs Memini (from `main` of
[memini-hermes](https://github.com/eleboucher/memini-hermes)) and the connector before Hermes
starts, and skips any already there. Without Memini the assistant runs with no memory, so
if the init log ends with `HERMES INIT FAILED`, install it by hand (`--no-enable`: the managed
`memory.provider` already selects it):

```sh
kubectl -n llm exec -it hermes-private-0 -c hermes -- \
  s6-setuidgid hermes /opt/hermes/bin/hermes plugins install https://github.com/eleboucher/memini-hermes --no-enable
```

Installs reach GitHub directly: `github.com` is in `NO_PROXY` (`app/helmrelease.yaml`) and in
the `hermes-private-installs` policy (`app/networkpolicy.yaml`), next to PyPI.

## Web search

The `web`/`search` toolsets are on: `web_search` goes to the in-cluster [SearXNG](../searxng/)
(`web.search_backend: searxng`, `SEARXNG_URL` in `app/helmrelease.yaml`), `web_extract` to the
self-hosted [Firecrawl](../firecrawl/) (`web.extract_backend: firecrawl`, `FIRECRAWL_API_URL`,
no API key: `USE_DB_AUTHENTICATION=false`, reachable only by this pod). `web.keyless_fallback:
false`, so nothing ever falls back to the anonymous SaaS tiers. The Firecrawl client
(`firecrawl-py`, the `firecrawl` extra) is not in the image and lazy installs are off, so
`app/init.sh` installs it with `hermes pm install --extra firecrawl` into a package
generation on the data volume; Hermes rebuilds it at boot after an image upgrade. PyPI, and
GitHub for [plugins](#plugins), are the pod's only internet: `app/networkpolicy.yaml` admits
the two services and those hosts, and the agent's own requests still go through the fail-fast proxy. A query still leaves
to SearXNG's upstream engines, so Paseo (ACP) sessions keep the web toolsets off —
`platform_toolsets.acp` in `app/config.yaml` lists no web toolset, which is what keeps the
Location chat's lookups off.

`web_extract` fails against the current self-hosted Firecrawl: every firecrawl-py version
sends `storeInCache` and `maxAge`, which the server's strict request schema rejects
([firecrawl#6133](https://github.com/firecrawl/firecrawl/issues/6133)). Until that is
fixed, pages come through the Firecrawl MCP server in the tool gateway
(`firecrawl_firecrawl_scrape`, `_map`, `_search`, [mcp-servers/firecrawl](../toolhive/mcp-servers/firecrawl/)),
which uses the JS SDK and runs without asking, or through the browser.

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
the sandbox cannot rewrite a skill. `code_execution` stays off: its scripts can call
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

## Skills

Hermes owns its routines, its `SOUL.md` and its schedules, like most Hermes installs: they live on its data volume (`skills/routines/<name>/SKILL.md`, `SOUL.md`, `cron/jobs.json`) and are changed there, from chat, Vory or the dashboard. Nothing in git holds them; the volume's backups (kopiur, hourly) are their only copy. A routine it writes or changes waits for a yes in chat (`/skills pending`). The assistant's `cronjob` tool is on: it may create and change schedules, after saying what and when (SOUL.md, "Your routines"); a scheduled run still cannot do what needs a yes (`cron_mode: deny`). The two scripts its jobs run, `task-reminders.py` and `moment-gate.py`, stay versioned in `app/scripts/`: the `init` container (`app/init.sh`) copies them on every start, with the skills settings Hermes reads only from its own config.

Hermes also reads three shared skills from [h-wb/skills](https://github.com/h-wb/skills) at `/opt/shared-skills` (`skills.external_dirs` in `app/config.yaml`).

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
moment happened is a Home Assistant automation, kept by hand in Home Assistant.

```mermaid
sequenceDiagram
    participant P as iPhone Shortcuts
    participant HA as Home Assistant (edge)
    participant E as envoy-internal (main)
    participant H as Hermes
    participant J as moment job
    participant N as Bot Chat
    P->>HA: Fire Event phone_app_opened / closed {app}, over the tailnet
    Note over HA: an automation decides a moment happened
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
  minutes, and the daily budget shared with the reminders (`reminders.json`, 3 a day
  together). A moment that passes counts, even if the skill then finds nothing to offer.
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

1. In the Bitwarden item `hermes`, a field `WEBHOOK_SECRET`: a long random string.
2. On the iPhone: Tailscale with VPN On Demand, then the Home Assistant app, signed in to
   the edge Home Assistant, with the location, motion (activity) and Focus sensors on. On
   the Mac, the Home Assistant app too.
3. In Home Assistant's `secrets.yaml`, the address of main's internal gateway (the one its
   Tailscale router advertises), the host and the secret:

   ```yaml
   hermes_moment_url: https://<internal gateway address>/webhooks/moment
   hermes_host: hermes.<your domain>
   hermes_webhook_secret: <WEBHOOK_SECRET from the hermes item>
   ```

4. In `configuration.yaml`, the call and the helpers the scroll automation keeps its
   session in, then restart Home Assistant:

   ```yaml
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

   input_datetime:
     scroll_started:
       name: Scroll session started
       has_date: true
       has_time: true
     scroll_closed:
       name: Scroll session last closed
       has_date: true
       has_time: true

   input_text:
     scroll_app:
       name: Scroll session app
   ```

5. In Shortcuts, Automation, two personal automations on the apps to watch, each with Run
   Immediately on and Notify When Run off:
   - App, the apps, Is Opened. Action: Home Assistant, Fire Event, event type
     `phone_app_opened`, event data `{"app": "<Shortcut Input>"}` (the variable, as text).
   - The same with Is Closed and `phone_app_closed`.
6. In Home Assistant, Settings, Automations, two new automations, each pasted in Edit in
   YAML. The scroll moment: ten minutes in one app with no close (the same app back within
   a minute is the same session), between 08:00 and 23:00, with no Focus on. The companion
   apps report whether a Focus is on, not which one, so any Focus holds it.

   ```yaml
   alias: Scroll, a watched app closed
   mode: queued
   triggers:
     - trigger: event
       event_type: phone_app_closed
   actions:
     - action: input_datetime.set_datetime
       target:
         entity_id: input_datetime.scroll_closed
       data:
         timestamp: "{{ now().timestamp() }}"
   ```

   ```yaml
   alias: Scroll, ten minutes in a watched app
   mode: restart
   triggers:
     - trigger: event
       event_type: phone_app_opened
   variables:
     app: "{{ trigger.event.data.app | default('An app', true) }}"
     started: "{{ state_attr('input_datetime.scroll_started', 'timestamp') | float(0) }}"
     closed: "{{ state_attr('input_datetime.scroll_closed', 'timestamp') | float(0) }}"
     same: >-
       {{ app == states('input_text.scroll_app')
          and (closed < started or now().timestamp() - closed < 60) }}
   actions:
     - if: "{{ not same }}"
       then:
         - action: input_datetime.set_datetime
           target:
             entity_id: input_datetime.scroll_started
           data:
             timestamp: "{{ now().timestamp() }}"
         - action: input_text.set_value
           target:
             entity_id: input_text.scroll_app
           data:
             value: "{{ app }}"
     - variables:
         since: "{{ started if same else now().timestamp() }}"
     - wait_for_trigger:
         - trigger: event
           event_type: phone_app_closed
       timeout: "{{ [0, 600 - (now().timestamp() - since)] | max | int }}"
       continue_on_timeout: true
     - condition: template
       value_template: "{{ wait.trigger is none }}"
     - condition: time
       after: "08:00:00"
       before: "23:00:00"
     - condition: template
       value_template: >-
         {{ integration_entities('mobile_app') | select('match', 'binary_sensor\\..*_focus$')
            | select('is_state', 'on') | list | count == 0 }}
     - action: rest_command.hermes_moment
       data:
         kind: scroll
         app: "{{ app }}"
         minutes: "{{ ((now().timestamp() - since) / 60) | round(0) | int }}"
   ```

To try it, fire `phone_app_opened` with `{"app": "Test"}` from the developer tools and read
the automation's trace, or call the action `rest_command.hermes_moment` with `kind: test`:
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
username `hermes`. It serves the browser Webapp and the iOS clients (Hermes
Mobile, Vory), which connect to the same address. The gateway serves it itself
(`webapp` in `app/config.yaml`, port 9119); the image's separate dashboard service,
deprecated in v1, stays off. Away from home the phone reaches it
over the VPN, and resolves the name only because the router forwards the domain to
k8s-gateway.

Two sign-ins: **Kanidm** and the **password**. Kanidm is a public PKCE client
named `hermes`, open to the `admins` group only (the `oidc` component in `ks.yaml`, `dashboard.oauth` in
`app/config.yaml`). Use it for the browser and the official Hermes app, whose Browser
method goes through the gateway's own sign-in page. The password stays for Vory.
Hermes checks Kanidm's discovery, keys and token endpoints itself. In the cluster
`idm.${SECRET_DOMAIN}` resolves to Cloudflare, so `hostAliases` in
`app/helmrelease.yaml` points it at envoy-external, and the NetworkPolicy allows
that one hop.

Both sign-ins are admin logins: the dashboard edits Hermes's own settings and
runs chats with the assistant's tools. The managed config (`/etc/hermes`) still
wins over anything set there.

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
