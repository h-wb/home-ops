---
area: "[[Homelab]]"
categories:
  - "[[Resources]]"
reviewed: 2026-11-24
summary: Records the deployed places, scopes, model, tool and memory wiring, and what deployments must preserve.
topics:
  - "[[Model gateway]]"
  - "[[Tool gateway]]"
  - "[[Agent memory]]"
  - "[[Assistant]]"
  - "[[Workshop]]"
created: 2026-10-28T16:04
---

# Models, tools and memory

What is deployed. The rule it enforces, the roles and the decisions behind it are in the
[handbook](https://github.com/h-wb/handbook): its start page, the system pages and
[Decisions](https://github.com/h-wb/handbook/tree/main/Decisions). The rest of the documentation here:

| Document                               | What it holds                                                         |
| -------------------------------------- | --------------------------------------------------------------------- |
| [docs/flows.md](./docs/flows.md)       | How work moves, one diagram per flow                                  |
| [docs/wiring.md](./docs/wiring.md)     | How each agent connects today, and where that differs from the design |
| [paseo/README.md](./paseo/README.md)   | The two workshops: pods, config, credentials, volumes                 |
| [hermes/README.md](./hermes/README.md) | The assistant: Bot Chat, dashboard and credentials                    |

Use general and private as data scopes, as in
[the handbook's one rule](https://github.com/h-wb/handbook#the-one-rule). General includes
operational secrets and code; private includes personal notes, location, health and memory.
Private data only reaches models trusted with it, today OpenCode Go's zero-retention models
(GLM, Kimi, DeepSeek, Qwen, MiniMax), Voxtral on Mistral's API, and local inference (voice
notes, embeddings); Claude and ChatGPT work on general data only. Moving a model from
one list to the other is one change, to the model lists on the keys. An alert fires when
OpenCode stops marking a Go model on a private key as zero retention.

Scopes are enforced per client: each LiteLLM virtual key lists the models it may
use, each Memini key is limited to its scope's root, ToolHive has a namespace per scope, and
each Paseo scope is a separate pod. No private-scope key lists a model outside the trusted set.

| Scope   | Tool endpoint (in-cluster) | Memory endpoint (root) | Paseo client key        |
| ------- | -------------------------- | ---------------------- | ----------------------- |
| General | `vmcp-mcp.llm-shared`      | `memini` (`shared/`)   | `litellm-paseo-general` |
| Private | `vmcp-mcp.llm-private`     | `memini` (`private/`)  | `litellm-paseo-private` |

The assistant has a third endpoint on the private side, `vmcp-assistant.llm-private`: the
same catalogue without the search optimizer, because Hermes searches tools itself
and decides per tool name whether to ask first.
The private and assistant catalogues include the Paperless MCP server with document
and taxonomy write tools, including bulk edits.

The private gateways serve the whole catalogue but one part: the build board,
OpenTodo's `Build` workspace. It is general, so private information may never flow
to it. The board is reached through `opentodo-build`,
OpenTodo signed in as a separate build account that is a member of the board's
projects only, so it sees nothing of the owner's personal tasks (Bitwarden item
`toolhive`, field `OPENTODO_BUILD_TOKEN`). The general gateway lists all of its
tools; the private workshops' gateway lists its read tools only (`get_task`,
`list_tasks`, `search_tasks`, `list_projects`, `list_workspaces`, in
`../llm-private/mcp/app/`). The assistant's gateway adds five writes: `create_tasks`,
`update_tasks`, `move_tasks`, `add_comment` and `complete_tasks`, never trash or
projects. They run without asking, and the assistant reports each in the chat. What
it may write is an instruction in its `SOUL.md`, not a token: board text describes the
build work, never the data or people it touches. Its own OpenTodo token sees Build
too, so that rule covers both. Orbit held the board until 2026-12-09 (HOMEL-199); its app was
removed after the move.

ToolHive's gateways take callers anonymously, so who reaches each one is the
boundary. In-cluster clients (Hermes, Paseo) call the service with no
key, and each scope's NetworkPolicies admit its own clients. Clients outside the
cluster go through Envoy, which checks `x-api-key` against the scope's `mcp-api-keys` Secret.

The `mcp-shared-tools` Component supplies both catalogues. Temporary shared entries
live in `llm-shared`; private entries and the assistant gateway live in `llm-private`.
Each scope has its own `mcp-dragonfly` for sessions. The operator and proxies stay in `llm`.

Client keys are per holder (what you'd revoke if it leaked), shared by every
agent on it, and named `<SCOPE>_<HOLDER>` in Bitwarden:

| Item       | Fields                                                                                                                                                                                            |
| ---------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `toolhive` | `GENERAL_WORKSTATION`, `PRIVATE_WORKSTATION` (Envoy client `workstation`), `REDIS_PASSWORD` (the private gateways' session store)                                                                 |
| `memini`   | `GENERAL_ADMIN`, `GENERAL_WORKSTATION`, `GENERAL_PASEO`, `GENERAL_HERMES` and `GENERAL_PASEO_PRIVATE` (both read-only), `PRIVATE_ADMIN`, `PRIVATE_HERMES`, `PRIVATE_WORKSTATION`, `PRIVATE_PASEO` |

The workstations read their keys from the cluster's Secrets with fnox's
kubernetes provider (dotfiles `conf.d/agents/fnox.toml`), so no vault keeps a
copy: the tool and memory keys from these items' Secrets, and OpenCode's gateway
key from `litellm-workstation`, which the operator writes from
`litellm/app/virtualkeys/workstation.yaml`. The pods' litellm keys are consumed
directly: their CRs live beside the pods, so the operator writes each Secret into
the agents namespace and the helmrelease binds it by name.

The assistant's tool gateway reads `PASEO_GENERAL_MCP_TOKEN` and
`PASEO_PRIVATE_MCP_TOKEN` from the `toolhive` item, so the assistant can start
agents there through each daemon's MCP Server. The assistant's messaging and dashboard credentials are their own
item, `hermes`; its fields are listed in [Hermes credentials](./hermes/README.md#credentials).

## Places

A place is a filesystem, its credentials and its network reach. Each has one scope, holds only
that scope's credentials, and gets that scope's model key, tool gateway and memory store.

```mermaid
flowchart TB
    subgraph you[You: your devices]
        MA[Messaging app]
        WA[Workshop app<br/>one app, two hosts]
    end
    subgraph private[Private scope: trusted models only]
        subgraph pplaces[Places]
            AS[Assistant<br/>talks, remembers, runs routines<br/>no shell]
            PW[Private workshop<br/>agents with a shell<br/>private repos, yours directly]
        end
        subgraph pshared[Its side of the shared services]
            PM[Models<br/>the models you trust with private data]
            PT[Tools<br/>every tool: notes, tasks, location,<br/>home, cluster, jobs,<br/>the board: build facts only]
            PS[Memory<br/>private store]
        end
    end
    subgraph general[General scope: any model]
        subgraph gplaces[Places]
            GW[General workshop<br/>agents with a shell<br/>code repos, no private data]
        end
        subgraph gshared[Its side of the shared services]
            GM[Models<br/>any model]
            GT[Tools<br/>cluster, git host,<br/>the board, media]
            GS[Memory<br/>general store]
        end
    end
    MA -->|talk| AS
    WA -->|watch, steer| PW
    WA -->|watch, steer| GW
    PW -->|chat bridge, still deployed| AS
    AS -->|starts agents, asks first| PW
    AS ==>|starts agents after you approve the prompt| GW
    pplaces -->|reads freely, asks before a write| pshared
    gplaces -->|its own key, gateway, store| gshared
    classDef you fill:#fbfcfd,stroke:#17212b,color:#17212b
    classDef private fill:#fbe9cf,stroke:#9a5200,color:#17212b
    classDef general fill:#dde9fa,stroke:#1c58b0,color:#17212b
    class MA,WA you
    class AS,PW,PM,PT,PS private
    class GW,GM,GT,GS general
    style private fill:#f8f0e2,stroke:#9a5200
    style general fill:#eaf1fb,stroke:#1c58b0
    linkStyle 5 stroke:#c0271d,stroke-width:2px
```

The thick red arrow is the only path by which anything leaves the private scope: a prompt you
read first ([flow D](./docs/flows.md#d-a-coding-job-for-the-general-workshop)).

| Place                | Scope   | Who works there         | Network                                                                                               |
| -------------------- | ------- | ----------------------- | ----------------------------------------------------------------------------------------------------- |
| `hermes-private` pod | Private | The assistant, no shell | Denied by default; model gateway, tools, memory, Paseo, web backends (SearXNG/Firecrawl), browser MCP |
| `paseo-private` pod  | Private | Private workshop agents | Open internet                                                                                         |
| `paseo` pod          | General | General workshop agents | Open internet, Kubernetes, KubePrism and Talos APIs denied                                            |
| Workstation          | Mixed   | Agents of both kinds    | Its own                                                                                               |

Limits of the boundary:

- The workstation is a mixed place: any agent there can read every repo and note on its disk.
  Keep private data out of working trees on it.
- Pasted text is not covered: do not paste private data into a general agent.
- Someone with cluster or Bitwarden admin rights in the general scope can reach private
  workloads. The boundary guards normal workflows, not an administrator.

## Where things live

One place for each kind of thing. A skill is a folder with a `SKILL.md` (the
Agent Skills format), kept in git, so every agent here can read it.

| What                                  | Where                             | Who reads it                                                       |
| ------------------------------------- | --------------------------------- | ------------------------------------------------------------------ |
| A skill several agents share          | `h-wb/skills`                     | Each place that declares it; Flux builds the assistant's ConfigMap |
| Facts about one repo                  | That repo's `AGENTS.md`           | Whoever opens the repo                                             |
| A procedure for one repo              | That repo's `.agents/skills/`     | Whoever opens the repo                                             |
| The assistant's routines and skills   | Hermes's volume                   | The assistant                                                      |
| The build's tasks                     | The board, OpenTodo's Build       | Every agent; the assistant writes build facts only                 |
| The assistant's standing instructions | Hermes's `SOUL.md`, on its volume | The assistant, in every chat                                       |
| What is deployed, and this table      | This file                         | You; the assistant, through the `handbook` skill                   |
| Why it is built this way              | The handbook's `Decisions/`       | You; the assistant, through the `handbook` skill                   |
| Your notes and anything private       | The Obsidian vault                | You; private agents, through the vault tools                       |
| How to write in the vault             | The vault's own `AGENTS.md`       | Whoever writes there; the assistant, before each write             |
| What agents learn as they work        | Memini, one store per scope       | The agents. Nothing to maintain by hand                            |

- Nothing a general agent has to follow lives in the vault. It is private, so
  the general agents could not read it. The vault's `AGENTS.md` only concerns
  agents that write in the vault, and those are private.
- The assistant writes in the vault through `vault-inbox`, limited to
  `Notes/`, `AI/` and `Archives/`; every write asks. The cluster copy
  ([obsidian-vault](../default/obsidian-vault/README.md)) syncs two ways, so
  the writes reach every device.
- Claude Code reads `.claude/skills` only. dotfiles links the skills each place
  declares from `h-wb/skills` there as well as into `~/.agents/skills`, which
  Codex and OpenCode read. The assistant declares its own list in
  [hermes](hermes/README.md#skills).
- The assistant has no file tools. It reads these pages from git through the
  GitHub tool, so it always sees the current version and holds no copy.

### Routines

A routine is a skill of the assistant's own, on its volume
(`skills/routines/<name>/SKILL.md`). One with a schedule has a job: a nudge into the Bot
Chat, where the assistant runs it (see the
[Hermes README](hermes/README.md#routines-in-the-bot-chat)). Without one it is a skill the
assistant loads when the task fits, or one a webhook route fires through its job, which
Home Assistant starts (`moment`, [wake-up route](hermes/README.md#wake-up-route)).

To add or change one, ask the assistant in its chat: it writes the skill, which waits
for your yes (`/skills pending`), and makes the schedule. Nothing here changes.

## Agent model gateway

Agents use the Service, `http://litellm.llm.svc.cluster.local:4000`, like every other in-cluster client.

| Client      | Route                    | Provider credentials                                                                                                                                             |
| ----------- | ------------------------ | ---------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Claude Code | Root URL, `anthropic/*`  | Claude Code owns its subscription login; LiteLLM forwards it. `ANTHROPIC_CUSTOM_HEADERS` carries the LiteLLM key                                                 |
| OpenCode    | `/v1`, explicit aliases  | LiteLLM owns everything: the shared `chatgpt/*` login and OpenCode Go (GLM, Kimi, DeepSeek). The pods hold no provider key                                       |
| Codex       | `/v1`, `gpt-*`/`codex-*` | Codex owns its subscription sign-in, LiteLLM forwards it; requests without one ride the shared `chatgpt/*` login                                                 |
| Hermes      | In-cluster `/v1`         | Private only, its own key: OpenCode Go's zero-retention models, in-cluster Parakeet for voice, and Voxtral. LiteLLM forwards its `x-opencode-session` to Go only |

Claude's URL and header are injected into general's containers. Keep
`ANTHROPIC_API_KEY`, `ANTHROPIC_AUTH_TOKEN` and `apiKeyHelper` unset. The gateway
holds no Anthropic key, so a request without a subscription token fails rather
than billing. Confirm subscription use with `used_client_oauth_token=true` in
LiteLLM's logs; Claude dollar costs shown there are API-price equivalents, not a
bill. See [Claude subscriptions](https://docs.litellm.ai/docs/tutorials/claude_code_max_subscription).

OpenCode's ChatGPT models are the proxy-owned `chatgpt/*` aliases, sharing one
login and quota with Karakeep, Lingarr and Kritika. Paseo's GPT-6.2 Sol sends
requests through `/v1/responses` so reusable developer instructions can be
prompt-cached instead of being moved to the uncached top-level `instructions`
field by LiteLLM's Chat Completions bridge.

The ChatGPT subscription is also exposed as the wildcard deployments in
`litellm/app/models/subscriptions.yaml` (`gpt-*`, `codex-*`): a Codex client
supplies its own sign-in and LiteLLM forwards it, while a request without one
is served by the shared gateway login. Unlike the `chatgpt/*` aliases they
declare no guards (272k window, per-key fencing), so OpenCode's Sol/Terra
picks use the aliases in `models/chatgpt.yaml` and the wildcards are left
to Codex-style clients keeping their own sign-in (`codex-*` carries Codex's
own slugs, such as `codex-auto-review`). Both surfaces need LiteLLM >= 1.109.0
(proxy pinned to the latest dev release) and share one subscription quota.
See [ChatGPT subscription](https://docs.litellm.ai/docs/tutorials/openai_codex_byok).

## Preserved identities

One Memini store, `memini`, holds both scopes: private memories under `private/`, general ones under `shared/`. Each client key is
limited to its scope's root, and `MEMINI_KEY_NAMESPACES_STRICT` keeps it from reading
parents or links outside it. Keys with a `namespace_prefix` derive project namespaces
inside their root; the others (Hermes, the read-only `shared-*-reader` keys) must name
their namespace, because a derived one falls outside the root and is refused.

The shared route answers `mcp-general.${SECRET_DOMAIN}` and `mcp-ops.${SECRET_DOMAIN}`;
the private route answers `mcp-private.${SECRET_DOMAIN}` and `mcp.${SECRET_DOMAIN}`.
The aliases use the same workstation key as their scope's primary hostname.

## Execution boundaries

See [Paseo environments](./paseo/README.md). General reaches Kubernetes through
ToolHive; its pod has no service-account token or direct RBAC grants. ToolHive
permissions, GitOps writes and retained bootstrap credentials remain operational
access paths. The tool servers answer only ToolHive's own pods, so the gateways are the only way in.

## Open WebUI retirement

Paseo is the interactive interface. Open WebUI's HelmRelease, app route, stateless Dragonfly
instance, LiteLLM grants, app manifests and presets are removed; Git history keeps them.
Its data retention Kustomization (PostgreSQL cluster, uploaded files, encryption key, OIDC
client) was removed on 2026-11-26; only the backups already taken remain.
