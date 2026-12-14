---
area: "[[Homelab]]"
categories:
  - "[[Resources]]"
reviewed: 2026-12-08
summary: Describes the Hermes deployment, Matrix integration, dashboard and media processing boundaries.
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

| Path                           | What it holds                                                         |
| ------------------------------ | --------------------------------------------------------------------- |
| `app/config.yaml`              | Models, tools, approvals, dashboard; read-only                        |
| `app/helmrelease.yaml`         | The pod, its messaging settings and the dashboard                     |
| `app/externalsecret.yaml`      | Messaging, dashboard and workshop credentials                         |
| `app/networkpolicy.yaml`       | What the pod may reach (who may reach it: its pod label)              |
| `app/SOUL.md`, `app/routines/` | Standing instructions and routines, installed once (Hermes owns them) |
| `app/scripts/`                 | The reminders script and the wake-up route's gate                     |
| `app/skills-sync/`             | The skill groups it takes from h-wb/skills, and their Job             |
| `app/vibe/`                    | The Mistral Vibe model provider (ACP), unused                         |
| `app/plugin-sync/`             | The Memini and push plugins and `vibe-acp`, pinned, and their Job     |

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
- **Models.** `opencode-go/glm-5.3` everywhere, the routines included (they run in the Bot Chat, on its model).
  Not GLM 5.3 Flash or Kimi K3: on Go their streams are reported to stop early or stall.
  Kimi K3.1 Pro is the fallback and reads images.
- **Vibe.** The Mistral Vibe provider (`app/vibe/`, `vibe-acp` in `app/plugin-sync/`)
  is still loaded but nothing uses it; it goes once Go has run for two weeks.

## Messaging

- Two ways to talk to the assistant: the Hermex app's Bot Chat, where everything scheduled
  arrives (below), and Matrix, which only answers. Telegram is disabled in the managed config
  (`platforms.telegram.enabled: false` in `app/config.yaml`). The Matrix bot is
  `@hermes:matrix.${SECRET_DOMAIN}` on our own homeserver,
  [Continuwuity](../../default/continuwuity/) in `default`, reached in-cluster.
  End-to-end encrypted (`MATRIX_E2EE_MODE=required`), one conversation per
  room. You talk to it from Beeper (a Beeper account is a Matrix account) or
  from any Matrix app signed in to an account on our server.
- One channel buzzes: nothing scheduled goes to Matrix, so its rooms are only for talking.
  This replaces the
  [rooms split by how much they may interrupt](https://github.com/h-wb/handbook/blob/main/Decisions/2026-11-19%20Rooms%20are%20split%20by%20how%20much%20they%20may%20interrupt.md).
  `MATRIX_HOME_ROOM` is where a message to Matrix goes when you ask for one; the managed
  value wins over a `!sethome` in chat.

  Reminders use no model: `app/scripts/task-reminders.py` runs every half hour
  as a no-agent job, reads OpenTodo's timed tasks and calendar events through the
  tool gateway and prints what starts in the next half hour, each item once, into the
  Bot Chat, where the assistant passes it on in a line. Over 3 a day it holds the rest
  for the briefing and the evening check-in. Moments ([Wake-up route](#wake-up-route))
  count against the same 3. A failed run pushes on its own. Invite the
  bot to every Matrix room you want to talk in, not just the Space.

The homeserver is public on `matrix.${SECRET_DOMAIN}`, which is also its server name,
because Beeper's server reaches it over federation. It federates with
`beeper.com` only, and registration is closed unless a token is set.

### Routines in the Hermex bot chat

You talk to the assistant in the Hermex app, in its Bots tab: the assistant's Bot Chat, one
conversation read like texts. Its three rituals arrive there: the briefing at 07:00, the
evening check-in at 21:30, which closes the day, and the weekly review on Sunday at 18:00.
Each is a job with no model that posts "Run the <name> routine." into the Bot Chat
(`--deliver bot-chat`), made once from the routine's `metadata.schedule` ([Skills](#skills));
change its time in Hermes (Vory's settings, or ask the assistant), not here. The
assistant runs the routine there as one turn of the conversation, on the chat's own model, so
your reply has its context, and its reply buzzes your phone (push, below). The message asks
in words, since nobody is there when it is sent; once you reply, what is still open comes as
a question card (Hermes's `clarify`), answered by taps. Numbers can come as an ` ```html `
block, opened with View. The format is in `app/SOUL.md` ("Hermex").

Location questions have a conversation of their own, the Location chat (`location-review`):
one Hermes (private) agent in the private Paseo, where the map of a day is drawn as a card
(the genui plugin draws ` ```ui ` blocks; `app/SOUL.md`, "Paseo cards"), with its web lookups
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

Reminders reach the Bot Chat too; Matrix only answers. OpenTodo's own notifications are
off, so the assistant is the one voice.

The Bot Chat must exist before the first delivery reaches it, and only a delivery may create
it: one made with `hermes chat -c "Bot Chat" --create-if-missing` belongs to the command
line, and Hermex cannot send to it. On a new data volume, the first scheduled routine creates
it; to have it at once:

```sh
kubectl -n llm exec -it hermes-private-0 -c hermes -- hermes cron run daily-briefing
```

Push comes from the `hermex-push` plugin (`plugin-sync/`, pinned, enabled in
`app/config.yaml`), which seals each notification on the pod (AES-256-GCM) and posts it to
Hermex's relay, a Cloudflare Worker that forwards it to Apple: the relay sees device tokens,
session ids and timing, never the text. The pod reaches only the relay's name
(`hermes-private-push` in `app/networkpolicy.yaml`, and `NO_PROXY`). Pair the phone in
Hermex, Settings, Notifications: the plugin is already loaded, so pairing installs nothing.
Scheduled jobs push only when they fail (`notify_cron`), and a routine's reply is a Bot Chat
turn, so it pushes as a reply.

Vory, another client of the same gateway (on trial), has its own push plugin, `vory-push`
(`plugin-sync/`, pinned, enabled in `app/config.yaml`), on the same model: it seals each
notification on the pod and posts it to Vory's relay, a Cloudflare Worker whose address the
app writes into its device file (`push/devices/` on the data volume) when you pair it. Its
settings (`push/hermes-push.conf`) are written by the app too. The app offers to install or
update the plugin itself; the mount is read-only, so the pin here stays in charge. Pair a
phone in one of the two apps, not both: each plugin pushes every Bot Chat reply.

### Matrix setup

1. On a fresh database the server prints a one-time registration token in its
   log. In Element web, choose `matrix.${SECRET_DOMAIN}` as the homeserver and register
   `admin` with it; the first account is the server admin and is invited to
   the Admin Room. (Later, `REGISTRATION_TOKEN` in the Bitwarden item
   `continuwuity` opens registration again; keep that item as `{}`.)
2. In the Admin Room: `!admin users create-user hermes`. It replies with a
   password.
3. Sign in to Element web as `hermes`, set up recovery (Settings → Encryption)
   and keep the recovery key.
4. Log in once more for Hermes's own device. Don't reuse Element's token: two
   clients on one device break its encryption.

   ```sh
   read -rs PW; curl -s https://matrix.${SECRET_DOMAIN}/_matrix/client/v3/login \
     -H 'Content-Type: application/json' \
     -d "{\"type\":\"m.login.password\",\"identifier\":{\"type\":\"m.id.user\",\"user\":\"hermes\"},\"password\":\"$PW\",\"initial_device_display_name\":\"Hermes\"}" \
     | jq -r .access_token; unset PW
   ```

   Then sign `hermes` out of Element, so the account has Hermes's device only.

5. Add the Matrix fields below to the Bitwarden item `hermes`.
6. In Beeper Desktop or Android (iOS cannot start Matrix chats), start a chat
   with `@hermes:matrix.${SECRET_DOMAIN}`. Hermes accepts the invite; expect a reply to a
   message. The chat then shows on every Beeper device.

If Beeper cannot reach the bot, check federation at
<https://federationtester.matrix.org> with `matrix.${SECRET_DOMAIN}`.

### Other clients

Any Matrix app works with an account on our server; no federation is involved.
Element X (iOS) needs simplified sliding sync, which the server supports.

1. In the Admin Room: `!admin users create-user <name>`.
2. Add `@<name>:matrix.${SECRET_DOMAIN}` to `MATRIX_ALLOWED_USERS` (comma-separated).
3. Sign in to the app with the server `matrix.${SECRET_DOMAIN}` and start a chat with
   `@hermes:matrix.${SECRET_DOMAIN}`.

Beeper cannot sign in to this server, so that is a second account and a second
conversation; Hermes's memory spans both. An account on another server (e.g.
matrix.org) also needs its server added to `CONTINUWUITY_ALLOWED_REMOTE_SERVER_NAMES`.
A new device reads only messages sent after it joined, unless it is verified with
the recovery key.

### Voice and images

Encrypted attachments are decrypted in the pod. Voice notes are transcribed by
Voxtral through the internal LiteLLM proxy, in English, with no silence trim;
images are analyzed to text by Kimi K3.1 Pro on OpenCode Go through the same proxy.
Answers are text. Audio goes to Mistral's API and images to OpenCode Go to process them.

The bot's crypto store lives on Hermes's data volume
(`platforms/matrix/store/`), which kopiur backs up hourly. Losing it means a new token (a new device); old
messages stay unreadable to the bot.

Daily, Now, Chat and Homelab are free-response rooms (`MATRIX_FREE_RESPONSE_ROOMS`):
Hermes answers allowed senders without an @mention, even with both your local
and Beeper accounts joined. Other group rooms still require a mention. New
assistant rooms must be added to that room-ID list explicitly.

## Skills

Hermes owns its routines, its `SOUL.md` and its schedules, like most Hermes installs: they live on its data volume and are changed there, from chat, Vory or the dashboard. `app/routines/` and `app/SOUL.md` are only what a fresh volume starts with: the `routines` init container (`app/routines/sync.sh`) installs them once, the files as `skills/routines/<name>/SKILL.md` and `SOUL.md`, the schedules as jobs created only when none of that name exists, and marks each step done (`.seeded-files`, `.seeded-jobs` on the volume). After that it never touches them, so an edit here does nothing on the running assistant. The two scripts, `task-reminders.py` and `moment-gate.py`, stay versioned here and are refreshed on every start. The assistant's `cronjob` tool is on: it may create and change schedules, after saying what and when (`app/SOUL.md`, "Your routines"); a scheduled run still cannot do what needs a yes (`cron_mode: deny`). The volume's backups are the only copy of what Hermes changed.

It also reads, read-only, the skills of the groups it takes from [h-wb/skills](https://github.com/h-wb/skills), at `/opt/shared-skills` (`skills.external_dirs` in `app/config.yaml`). A group is defined there, `groups/<group>/<name>`, a link to the skill.

```mermaid
flowchart LR
  S["h-wb/skills at SKILLS_REF"] -->|"git fetch at the commit"| J["hermes-skills-sync Job"]
  J -->|"the skills of the groups in SKILL_GROUPS"| V[("hermes-skills volume")]
  V -->|"/opt/shared-skills, read-only"| H[Hermes]
  R["app/routines/"] -->|init container| H
```

- The groups are `SKILL_GROUPS` in `app/skills-sync/job.yaml`: `core`, which is `handbook`, `board` and `tool-gateway` today. `handbook` is how it finds documentation: the one page that answers, read from git through the GitHub tool. `board` is how it reads the build board; its gateway lists the board's read-only task tools only, so it never writes there ([Models, tools and memory](../README.md)).
- The Job fetches the catalogue with git at `SKILLS_REF`, a commit id, which pins the content: git checks every object against it. It swaps each skill of those groups into the volume, as the skill's folder rather than the group's link. A skill no longer in a taken group leaves the volume. A declared group missing from the catalogue, or a group entry that is not a skill, fails the Job before the volume changes. The pod itself cannot reach GitHub.
- To take another group, add its name to `SKILL_GROUPS`. A skill added to a group in h-wb/skills arrives here when the pin moves past it.
- Renovate moves the pin: a custom manager in `.renovaterc.json5` follows `main` of h-wb/skills (datasource `git-refs`) and opens a pull request that sets `SKILLS_REF` to its new head. That, like a change to `SKILL_GROUPS`, reruns the Job.
- A routine is a skill only the assistant runs, kept beside it here; a skill other agents use goes to h-wb/skills.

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
- **The run.** The route fires the `moment` job by name (`cron_job`, made once by `routines/sync.sh`; keep its name),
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
Mobile, Hermex), which connect to the same address. The gateway serves it itself
(`webapp` in `app/config.yaml`, port 9119); the image's separate dashboard service,
deprecated in v1, stays off. Away from home the phone reaches it
over the VPN, and resolves the name only because the router forwards the domain to
k8s-gateway.

The password is an admin login: the dashboard edits Hermes's own settings and
runs chats with the assistant's tools. The managed config (`/etc/hermes`) still
wins over anything set there.

## Credentials

All in the Bitwarden item `hermes`. The Matrix fields are needed for messaging;
the dashboard fields are optional, and each feature stays off until its fields
exist. The old Telegram fields (`TELEGRAM_BOT_TOKEN`, `TELEGRAM_ALLOWED_USERS`,
`TELEGRAM_HOME_CHANNEL`) may still be in the item (not checked), but nothing reads them:
Telegram is disabled in the managed config and no ExternalSecret maps them.

| Field                      | Value                                                                                  |
| -------------------------- | -------------------------------------------------------------------------------------- |
| `MATRIX_ACCESS_TOKEN`      | From step 4; withheld until `MATRIX_ALLOWED_USERS` is set                              |
| `MATRIX_ALLOWED_USERS`     | Full Matrix IDs it answers (commas): `@you:beeper.com`, `@you:matrix.${SECRET_DOMAIN}` |
| `MATRIX_RECOVERY_KEY`      | From step 3; lets the bot verify its own device                                        |
| `DASHBOARD_PASSWORD`       | The dashboard's sign-in; without it the gateway keeps the dashboard off (optional)     |
| `DASHBOARD_SESSION_SECRET` | Any random string; keeps sign-ins across restarts                                      |
| `VIBE_API_KEY`             | A Mistral Vibe key (Vibe sign-in, not an API key); text models fail without it         |
| `WEBHOOK_SECRET`           | Turns the wake-up route on and is its secret; Home Assistant keeps a copy              |

The OpenCode Go key is `OPENCODE_GO_API_KEY` in the Bitwarden item `litellm`, not here.
