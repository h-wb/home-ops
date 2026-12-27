---
area: "[[Homelab]]"
categories:
  - "[[Resources]]"
reviewed: 2026-12-05
summary: Explains how the two Paseo environments are configured and how to check their access, credentials and storage.
topics:
  - "[[Workshop]]"
  - "[[Cluster]]"
  - "[[Tool gateway]]"
created: 2026-11-03T15:44
---

# Paseo environments

The [workshops](https://github.com/h-wb/handbook/blob/main/Systems/Workshop.md), one per scope. Two Paseo pods in the
`llm` namespace, **general** and **private**, with separate homes, credentials
and agent config. `PASEO_DATA_SCOPE` names the scope; both declare dotfiles'
`agent-pod` set and its `paseo-overlay` module for CLIs, repos, shell and agent
config.

```text
paseo/
├── ks.yaml          # general and private Flux Kustomizations
├── common/          # shared HelmRelease and ExternalSecrets
├── general/
│   ├── config/      # paseo.json, opencode.json for this scope
│   └── ...          # GitHub/memory credentials, NFS and the API egress policy
└── private/
    ├── config/
    └── ...          # explicit Hermes token mount
```

Edit `ks.yaml` for names, scope, credential item, hostnames and backup
settings; `common/helmrelease.yaml` for shared pod settings; the overlay's
`helmrelease.yaml` for environment-specific values.

| Environment | Agents                                        | Models (LiteLLM key)                      | Tools and data                                                                                |
| ----------- | --------------------------------------------- | ----------------------------------------- | --------------------------------------------------------------------------------------------- |
| General     | Claude Code, OpenCode, Mistral Vibe           | Claude subscription, ChatGPT, OpenCode Go | `toolhive` (`vmcp-mcp.llm-shared`), `memini` (`shared/` key), NFS, Tailscale                  |
| Private     | OpenCode, Mistral Vibe, Hermes (`llm/hermes`) | OpenCode Go (zero retention)              | `toolhive` (`vmcp-mcp.llm-private`), `memini` (`private/` key), Obsidian; no NFS or Tailscale |

## Agent config

The agents' MCP servers (ToolHive, Memini, the Chromium sidecar) are defined in
dotfiles (`conf.d/agents/`), the same definitions every workstation uses, and
rendered by the pod-start bootstrap for this pod's `PASEO_DATA_SCOPE`. The
private pod also gets general memory as a read-only server (`MEMINI_GENERAL_URL`
and a read-only key). Each
overlay's `config/` holds the rest. It becomes the `${APP}-config` ConfigMap,
mounted read-only at `/etc/paseo/config`:

- `opencode.json`: models and agents, read in place (`OPENCODE_CONFIG`). The
  gateway is its only provider; private allows no other (`enabled_providers`),
  because OpenCode's own free hosted models need no key.
  OpenCode layers it over dotfiles' `~/.config/opencode/opencode.json` and
  merges both, so the MCP servers stay out of it.
- `paseo.json`: merged into `~/.paseo/config.json`, where Paseo also keeps its
  own state. Our keys win; everything else is kept. Mistral Vibe is an ACP
  provider (`vibe-acp`); dotfiles gives it its servers. Its models skip the
  gateway: Vibe's own Mistral provider with the pod's `MISTRAL_API_KEY`, a
  Vibe CLI key, so its usage bills to the Vibe plan, not the API.
  Its `VIBE_MCP_SERVERS` is blank because an older config left one in the
  merged file, which would replace those servers; Vibe ignores an empty one.

### MCP Server

Since Paseo 0.22, `/mcp` and `/mcp/agents` answer only when
`daemon.mcpServer.enabled` is true, and they take their own Bearer tokens, not
the daemon password. Both `paseo.json` files turn it on. Each caller has its own
token, made in the app (Settings, MCP Server; the `orchestrate` preset), named
after its caller and kept in Bitwarden:

| Token name           | Daemon  | Bitwarden item and field             | Caller                             |
| -------------------- | ------- | ------------------------------------ | ---------------------------------- |
| `chaski`             | general | `paseo-general` `MCP_TOKEN_CHASKI`   | Chaski `alert-start`, `task-start` |
| `toolhive-assistant` | general | `toolhive` `PASEO_GENERAL_MCP_TOKEN` | The assistant's ToolHive gateway   |
| `toolhive-assistant` | private | `toolhive` `PASEO_PRIVATE_MCP_TOKEN` | The assistant's ToolHive gateway   |

A missing field leaves the header empty, so Paseo refuses the call; nothing
else in those Secrets breaks.

## Profiles

A profile is a saved provider, model and mode with a "when to use" note. You
pick one in the model picker; an agent that delegates reads the notes
(`list_profiles`) and launches the worker that fits. They are declared in
`paseo.json` (`daemon.agentProfiles`):

| Profile     | For                                                       | General                             | Private                            |
| ----------- | --------------------------------------------------------- | ----------------------------------- | ---------------------------------- |
| Orchestrate | A change of more than one step: plans, delegates, decides | Claude Code, Fable, auto mode       | None                               |
| Plan        | Hard design or debugging questions; no edits              | Claude Code, Opus, plan mode        | OpenCode, Kimi K3.1 Pro, plan mode |
| Explore     | Where and how is X: paths and line numbers; no edits      | OpenCode, DeepSeek Flash, plan mode | None                               |
| Build       | A well-specified change                                   | OpenCode, GPT Sol                   | OpenCode, Kimi K3.1 Pro            |
| Review      | An independent read of a diff or plan; no edits           | OpenCode, GLM, plan mode            | OpenCode, GLM, plan mode           |

Plan mode is the read-only one in both agents.

- Orchestrate is [flow H](../docs/flows.md#h-a-larger-change-orchestrated): the
  strongest model takes the few turns that plan and decide, and starts Explore,
  Build and Review for the many turns of reading, editing and checking. The
  order is the `orchestrate` skill ([h-wb/skills](https://github.com/h-wb/skills), declared in
  dotfiles' `conf.d/agents/`). A small
  change does not need it: start Build, or any agent, directly.
- Orchestrate comes in three: Fable for a hard or vague change, Opus for the
  everyday one (it draws less of the Claude window), and Sol, which is OpenCode's
  `coordinator` on the ChatGPT subscription.
- The Claude subscription carries Orchestrate and Plan only. When its window
  is used up, OpenCode's `coordinator` mode is the same idea in one agent: GPT
  Sol, with its own explorer (DeepSeek Flash) and reviewer (GLM).
- Each general profile's note ends with a fallback, a provider, model and mode on
  the other subscription or API, for when its own is at a limit. The
  `orchestrate` skill starts the same prompt there once. Private has none: its
  data stays on OpenCode Go's zero-retention models.
- Private has no Orchestrate or Explore: no agent there starts another, so you
  pick the profile, and OpenCode's own Plan mode is the cheap reader.
- Review runs on a different model family from Plan and Build, so it does not
  share their blind spots.
- The list is an array, and the merge replaces an array whole: a profile made
  in the app is gone at the next pod start. Add it here.
- In general, agents can act on the notes: Paseo's tools are injected there (an
  app setting, **Settings → host → Agents → Enable Paseo tools**). In private
  they are not, and OpenCode's `create_agent` and `send_agent_prompt` stay
  disabled, so no agent there starts or prompts another one, the assistant
  included. The profiles are for you to pick.
- Paseo's own skills (`/paseo-advisor`, `/paseo-committee`, `/paseo-handoff`)
  read the same notes before they choose a worker.

Provisioning is the `tools` init container, on the app's image: the shared
hook of [`components/dotfiles`](../../../../components/dotfiles/README.md) with
`fetch-all`, which clones the dotfiles at the cluster's `DOTFILES_REF` into
`~/.dotfiles`, an `emptyDir` fresh at every start and read-only in the app
container, and applies `agent-pod,paseo-overlay` in one step: the pods hold no
secrets, so there is no `mise run apply`. A failed bootstrap logs one line and
the pod starts. mise itself is the `ghcr.io/jdx/mise`
image mounted at `/opt/mise` in both containers, so its shims resolve
everywhere. Work on dotfiles in `~/Repositories/dotfiles`. Dotfiles does the
merge (`conf.d/paseo-overlay/mise.paseo-overlay.toml`), and that mount path is the only
thing the two repos share. Private adds `--skip=repos,task`: it has no GitHub
credential, and no Proton Pass secrets to log in for.

The files hold no secrets. Credentials come from ExternalSecrets as environment
variables and are referenced by name (`{env:LITELLM_API_KEY}` for OpenCode). The
ToolHive gateways need none: the pods call them in-cluster and each gateway's
NetworkPolicy in `llm-shared/mcp/app` or `llm-private/mcp/app` admits its scope's pod. Config
changes roll the pod (Reloader); start new agent sessions to pick them up.

## Scope separation

Separation is enforced by what each pod can reach, not by request inspection:

- Each pod has its own LiteLLM and Memini keys, and only its own scope's ToolHive
  gateway admits it (NetworkPolicy, no key). Only `paseo-general`'s
  LiteLLM key lists models outside the trusted set (`anthropic/*`, `chatgpt/*`); private's key
  has OpenCode Go's zero-retention models only.
- General cannot reach the private gateway and has no private Memini credentials;
  private has no GitHub token.
- Pasted text is not covered: don't paste private data into general.

## General cluster access through ToolHive

`common/helmrelease.yaml` disables token automounting for both environments. General
projects one token, valid an hour, whose only grants are `get` on named Secrets:
Miroir's three in `automation` (`postgres-miroir-app`, `prefect-secret`,
`miroir-operator`, which holds only `MIROIR_SECRET_KEY`; `automation/miroir/app/paseo-operator.yaml`), `sento-secret` in
`downloads` (`downloads/sento/app/paseo-secret.yaml`) and `dawarich-ops-secret` in `default`
(`default/dawarich/ops/paseo-secret.yaml`). fnox's `kubernetes` provider
reads them for the repos' tasks, so no vault keeps a copy. Each Secret is read whole,
so `prefect-secret` brings the Prefect server's auth string too, `sento-secret` holds Prowlarr's key and qBittorrent's login, and `dawarich-ops-secret` is a Dawarich key that can read and change the location history. Miroir's API and metrics tokens stay out of reach. Its Cilium policy
(`general/networkpolicy.yaml`) leaves the cluster's own API Service open and denies
KubePrism (7445), the Talos API (50000) and the usual API port outside the cluster
(6443 to `world`: the other cluster, VIPs);
other egress stays open. Private projects one token, for `exec` into
`hermes-private-0` only.

ToolHive keeps its own `mcp-readonly` and `flux-mcp` service accounts. Flux MCP can
update Flux resource specs, so it is still administrative in effect. GitHub
credentials and GitOps writes are another operational path.

In the pod there is **no kubeconfig**: the `~/.kube/<cluster>.yaml` files are rendered
only on workstations, so the `KUBECONFIG` that `.mise.toml` sets points at nothing and
bare `kubectl`/`flux` fail, and the projected token reads the three Secrets plus
what every authenticated identity gets (discovery, self-reviews). Run cluster operations through the ToolHive MCP tools
instead (`kubectl_kubectl_generic`, `flux_get_kubernetes_resources`,
`flux_reconcile_flux_resource`, …). Reconciling an app is
`flux_reconcile_flux_resource(kind=Kustomization, name=<app>, namespace=<ns>, with_source=true)`
then the same for `kind=HelmRelease`, which replaces
`mise exec -- flux reconcile ks <app> -n <ns> --with-source` + `flux reconcile hr <app> -n <ns>`
from a workstation.

General's Proton Pass token is granted only the `Automation General` vault
(repository credentials). Home-ops' bootstrap and Talos material
(`homeops-bootstrap`, `bws-cli`, `talos-machine`, `talos-cluster`) lives in
`Machines`, read by workstations only: either would hand a pod every Bitwarden
secret or the cluster CAs.

## Credentials and identities

Bitwarden JSON items `paseo-general` and `paseo-private` hold the human
credentials `GIT_EMAIL`, `PROTON_PASS_TOKEN` and `PASEO_PASSWORD`, and Vibe's
`MISTRAL_API_KEY`: a key from Mistral's **Code → Vibe CLI**, never an API key,
since every other model call goes through LiteLLM and OpenCode's own Mistral
provider is off. Old `KEYSEED` (the removed sshd) and `MCP_API_KEY` (the pods
reach ToolHive without a key) fields are unused.
General additionally holds `OPENCODE_API_KEY` and `GH_TOKEN` (the owner's
personal token, no longer in the pod; see below).
The LiteLLM virtual key never passes through Bitwarden: the litellm-operator
writes its Secret into the pods' own namespace from the `virtualkey.yaml` CR
beside them, the helmrelease binds it as `LITELLM_API_KEY` and builds Claude
Code's `x-litellm-api-key` header from it (`$(LITELLM_API_KEY)`), so a rotation
needs nothing. The
general pod's agent keys (GH, opencode, memini) come out of
the `paseo-agents` Secret, whose single ExternalSecret extracts the credential
and `memini` items together; memini's client key lives once, in the
`memini` item, read by the server and the pod alike. Proton Pass serves the
repositories' credentials from the `Automation General` vault, through one vault
grant and readable `pass://Automation General/<item>/<field>` references.

General's GitHub identity is the GitHub App `bot-tintin`: Contents, Pull requests,
Issues and Workflows write; Actions, Checks and Statuses read. With Workflows, a
workflow the bot pushes to a branch runs before review, on the self-hosted
runner home-ops uses for PRs and with its repo secrets (the Renovate key). external-secrets mints a 1h installation token every 30m and renders it
as gh's `hosts.yml` in the `bot-tintin-token` Secret, mounted read-only at
`/var/run/secrets/bot-tintin` with `GH_CONFIG_DIR` pointing there; git uses it
through `gh auth git-credential`. Reloader is told to ignore that Secret, or every
refresh would recreate the pod. `GH_TOKEN` is not set in the pod: gh would prefer
it. There is no fallback: without the Secret, gh and git fail as not logged in
rather than act as the owner. The config dir is read-only, so gh commands that
write config (`gh auth login`, `gh config set`, `gh alias set`) fail there. The
personal token still sits in the `paseo-agents`
Secret and the Bitwarden item, unused, until the owner removes it. The app's three fields live in the
Bitwarden item `bot-tintin` (JSON:
`APP_ID`, `INSTALLATION_ID`, `PRIVATE_KEY`), named after the identity so other
consumers can read it through their own ExternalSecret.

General keeps its historical `paseo` release, service account, PVC and backup
identity, plus the `paseo.<domain>` and `svc` aliases. Private uses `paseo-private`
and `svc-private`.

## Home volumes

Each home is a `ceph-block` PVC from the kopiur backup component, backed up
daily and annotated so Flux never prunes it.

- A restore runs as the uid recorded on the backup (overlay patch on the
  `Restore`). Without it every file comes back owned by the mover's uid, and
  mise refuses a home it cannot chmod.
- Backups skip directories that carry a `CACHEDIR.TAG`: uv virtualenvs
  (project `.venv`, mise's pipx tools), Cargo and Gradle caches. After a
  restore, mise still reports those tools as installed; reinstall them with
  `mise install --force <tool>` and re-run `uv sync` in the repos.
- The backups are filed under `<app>@agents`, the namespace the pods ran in
  until 2026-11-09. The overlays pin that identity, so the history stays in one
  piece, and make a restore fail when it finds no backup: a home never comes
  back empty without anyone noticing.

## Checks

`python3 -B -m unittest discover -s tests -p test_paseo.py` (rendered permission
boundaries and key grants; needs the repo's Kustomize, Flux and yq), then
`flate test all --path kubernetes/clusters/main --no-progress`.
