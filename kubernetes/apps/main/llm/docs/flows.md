---
area: "[[Homelab]]"
categories:
  - "[[Resources]]"
reviewed: 2026-12-09
summary: Traces assistant and workshop workflows and shows what crosses scope boundaries.
topics:
  - "[[Assistant]]"
  - "[[Workshop]]"
  - "[[Job runner]]"
created: 2026-11-09T22:07
---

# Flows

How work moves, as decided in the handbook's
[Decisions](https://github.com/h-wb/handbook/tree/main/Decisions). How each agent is
connected today is in [wiring.md](./wiring.md).

Every flow uses the same columns, private on the left and general on the right,
so a flow can be judged by what crosses between them.

- A solid arrow works today. A dashed arrow is planned.
- An arrow shows where information moves. The assistant reading something is
  drawn from the thing it reads to the assistant.
- An arrow from the assistant to a tool or a workshop changes something, so it
  waits for your yes.
- An arrow from the private side to the general side carries a prompt you
  approved, and is shaded red. Arrows the other way are free.
- Arrows are numbered in order; notes are not.

## A. Ask the assistant

Status: works today

You ask the assistant something about your life or your homelab, and it answers from what it can reach.

```mermaid
sequenceDiagram
    autonumber
    participant Y as You<br/>phone, laptop
    box rgba(240,170,82,0.18) Private scope
        participant H as Assistant<br/>trusted models
        participant T as Private tools<br/>named tools
        participant P as Private workshop<br/>trusted models
    end
    box rgba(120,174,252,0.18) General scope
        participant G as General workshop<br/>any model
        participant X as Homelab<br/>monitoring, git host
    end
    Y->>H: a question
    T->>H: reads what it needs
    H->>Y: the answer
```

You write in the Hermes app or the web dashboard, which both connect to Hermes over the LAN or tailnet. The private workshop can open a chat into the assistant through the exec bridge.

- Why it is safe: Nothing crosses to the general side, and the assistant answers only the accounts on its allow list.
- What it costs: Answers are as good as the trusted models. A private question never falls back to the others. The Hermes app and the web dashboard send chat messages straight to Hermes over the internal gateway.

## B. Morning briefing

Status: partly today

A scheduled job gathers your day and sends it to you. Nobody has to ask. The job nudges the assistant in its Bot Chat, the briefing is a message there, and what it asks you answer with taps once you reply.

```mermaid
sequenceDiagram
    autonumber
    participant Y as You<br/>phone, laptop
    box rgba(240,170,82,0.18) Private scope
        participant H as Assistant<br/>trusted models
        participant T as Private tools<br/>named tools
        participant P as Private workshop<br/>trusted models
    end
    box rgba(120,174,252,0.18) General scope
        participant G as General workshop<br/>any model
        participant X as Board<br/>the build's tasks
    end
    Note over H: scheduled job starts
    X->>H: the assistant reads your ready steps
    T->>H: tasks and calendar
    T-->>H: mail
    H->>Y: the briefing
```

In step 1 the assistant is the one acting: it reads the board's steps assigned to you that are in Todo, so the briefing covers the build too. They move from general to private, which is the allowed direction; what it writes back to the board is build facts only, never this briefing's content. Tasks and calendar events come from the task service today; mail is planned.

- Why it is safe: No prompt and no data cross to the general side.
- What it costs: Mail needs a tool the catalogue does not have yet, and the calendar is only what the task service shows.

## C. A job on your own data

Status: planned, not built. You ask for work on private data, and the assistant runs it as a named tool after you say yes. The design is with its task on the board, HOMEL-56. Until it exists you run such a job yourself in the private workshop, as in flow E.

## D. A coding job for the general workshop

Status: works today

You ask for a code change. The assistant writes the prompt, you read it on the approval card, and only then does it leave the private side.

```mermaid
sequenceDiagram
    autonumber
    participant Y as You<br/>phone, laptop
    box rgba(240,170,82,0.18) Private scope
        participant H as Assistant<br/>trusted models
        participant T as Private tools<br/>named tools
        participant P as Private workshop<br/>trusted models
    end
    box rgba(120,174,252,0.18) General scope
        participant G as General workshop<br/>any model
        participant X as Homelab<br/>monitoring, git host
    end
    Y->>H: fix this bug
    Note over H: drafts the prompt
    H->>Y: asks, showing the prompt
    Y->>H: approve
    rect rgba(192,39,29,0.15)
        H->>G: start an agent, with the approved prompt
    end
    Note over G: a coding agent works<br/>in the repo's workspace
    G->>H: status, when asked
    H->>Y: where it stands
```

Step 4 is the only arrow in the whole design that carries something from private to general.

- Why it is safe: The prompt is the one thing that crosses, and you read it first. The result comes back freely.
- What it costs: One tap for every prompt sent through the assistant, with no way to approve for good. The card shows the first 1200 characters; a longer prompt is cut off on your screen. To skip all this, start the agent yourself, as in flow E.

The same hand-off works into the private workshop, for work that needs your data. Nothing crosses a boundary there, but it starts an agent with a shell, so it asks every time too.

## E. You, directly

Status: works today

The workshops do not depend on the assistant. You open the workshop's app and start or steer agents yourself.

```mermaid
sequenceDiagram
    autonumber
    participant Y as You<br/>phone, laptop
    box rgba(240,170,82,0.18) Private scope
        participant H as Assistant<br/>trusted models
        participant T as Private tools<br/>named tools
        participant P as Private workshop<br/>trusted models
    end
    box rgba(120,174,252,0.18) General scope
        participant G as General workshop<br/>any model
        participant X as Homelab<br/>monitoring, git host
    end
    Y->>G: start or steer an agent
    Y->>P: the same, for private repos
```

This is how you work today, and it stays next to flow D.

- Why it is safe: You choose the workshop, so you choose which models see the work.
- What it costs: The private workshop cannot clone repos yet. It needs its own git credential first.

## F. Code in general, data in private

Status: partly today

Repos hold code and services hold data. A general agent writes the code without the data, and the private side runs it on the real thing.

```mermaid
sequenceDiagram
    autonumber
    participant Y as You<br/>phone, laptop
    box rgba(240,170,82,0.18) Private scope
        participant H as Assistant<br/>trusted models
        participant T as Private tools<br/>named tools
        participant P as Private workshop<br/>trusted models
    end
    box rgba(120,174,252,0.18) General scope
        participant G as General workshop<br/>any model
        participant X as Homelab<br/>monitoring, git host
    end
    Y->>G: ask for a change
    G->>X: push the code
    X-->>P: the private workshop pulls it
    Note over P: runs it on your<br/>real data
    P-->>Y: a bug that only real data shows
    Y->>G: you describe it, in your words
```

Code moves from general to private. What you say in step 5 is your call.

- Why it is safe: The general side gets the code and never the data.
- What it costs: When a bug depends on your data, the general agent works blind and you carry the details across by hand.

## G. A homelab alert

Status: works today

Every warning or critical alert becomes a card on the OpenTodo Alerts board, in the Build workspace. Moving a card to In progress starts an agent (Opus) that investigates it, opens a pull request whenever a change in home-ops would fix or soften the problem, and reports on the card. Each agent is a chat in Paseo's **Alerts** workspace, linked from the card's first comment, so you can follow up there. It assigns the card to you only when it needs you. Pushover still pages as before.

```mermaid
sequenceDiagram
    autonumber
    participant Y as You<br/>phone, laptop
    box rgba(240,170,82,0.18) Private scope
        participant H as Assistant<br/>trusted models
        participant T as Private tools<br/>named tools
        participant P as Private workshop<br/>trusted models
    end
    box rgba(120,174,252,0.18) General scope
        participant G as General workshop<br/>any model
        participant X as Homelab<br/>monitoring, Chaski, OpenTodo
    end
    Note over X: Alertmanager → Chaski →<br/>one card in Firing
    Y->>X: move the card to In progress
    X->>G: Chaski starts a chat in the Alerts workspace<br/>with the card id
    X-->>G: the card, the alert, pods, events, logs
    G->>X: a pull request when the fix is in git
    G->>X: findings as a comment, card to Review,<br/>assigned to you if it needs you
    Y->>G: follow up in the chat (link on the card)
    Y->>X: merge the pull request
```

Alertmanager sends each alert alone (receiver `opentodo`) to Chaski's `alerts` route, which creates the card with an `Idempotency-Key` from the alert's fingerprint and start time, so a repeat adds nothing. OpenTodo's webhook (`task.updated`, project Alerts) reaches Chaski's `alert-start` route, which passes only moves into In progress and calls the general daemon's `create_agent` in the Alerts workspace (`wks_08625c0a0f801a5a`, a home-ops worktree; fixes get their own worktrees). Both routes are in `default/chaski`.

- Why it is safe: alerts and cards are general data. The agent changes nothing on the cluster, gets only the card id in its prompt, and checks the card itself first. Its only write is a pull request, which it never merges. Starting it is your move.
- What it costs: Chaski cannot check OpenTodo's signature (OpenTodo signs the timestamp and body), so only its senders may reach its hooks (`default/chaski/app/networkpolicy.yaml`): OpenTodo, Alertmanager, Sonarr and Radarr. Resolved alerts do not close their card; the agent finds out when it starts.

## H. A larger change, orchestrated

Status: works today

A change too large for one agent to do well. The strongest model plans it and decides; cheaper agents do the reading, the building and the review.

```mermaid
sequenceDiagram
    autonumber
    participant Y as You<br/>phone, laptop
    box rgba(240,170,82,0.18) Private scope
        participant H as Assistant<br/>trusted models
        participant T as Private tools<br/>named tools
        participant P as Private workshop<br/>trusted models
    end
    box rgba(120,174,252,0.18) General scope
        participant G as General workshop<br/>any model
        participant X as Homelab<br/>monitoring, git host
    end
    Y->>G: ask for a larger change
    Note over G: the orchestrator plans<br/>and writes the spec
    Note over G: cheaper agents read<br/>the code and build
    Note over G: the check runs
    Note over G: another model family<br/>reviews the diff
    Note over G: the orchestrator<br/>decides
    G->>X: the change, through git
    G->>Y: what changed, and the check's result
```

Everything between the request and the change stays inside the general workshop. The orchestrator starts each worker from a profile, and each one shows in the workshop's app as its sub-agent, where you can watch and steer it. Through the assistant, step 1 is flow D instead: the same approval, and the agent it starts is the orchestrator.

- Why it is safe: Nothing new crosses the scope line. Every agent in the flow is a general agent, on the general workshop's key, tools and memory.
- What it costs: More tokens in total than one agent would use; the saving is that most of them are cheap ones. A worker starts cold, so a small change is slower this way and the orchestrator does those itself. The private workshop has no such flow: no agent there starts another, so you pick the profiles yourself.

## I. A board step handed to an agent

Status: built, waiting on its setup (opentodo README, [Board steps to agents](../../default/opentodo/README.md#board-steps-to-agents))

You hand a Build board step over in OpenTodo itself: assign it to the build account (bot-tintin), and an agent starts on it.

```mermaid
sequenceDiagram
    autonumber
    participant Y as You<br/>OpenTodo
    box rgba(120,174,252,0.18) General scope
        participant C as Chaski
        participant G as General workshop<br/>any model
    end
    Y->>C: board step assigned to bot-tintin<br/>(the build account's webhook)
    C->>G: a chat in the Board workspace, with the task id
    G->>Y: pull requests, a comment,<br/>the step assigned back to you
```

Flow G's shape: the build account's webhook (`task.updated`) reaches Chaski's `task-start` route, which passes only an assignment to bot-tintin made on a person's device (not an agent's), outside the Alerts project, and calls `create_agent` on the general daemon in the Board workspace (`wks_779c958f1a822d58`, a home-ops worktree; each task's work gets its own worktrees).

- Why it is safe: the webhook and the agent's `opentodo-build` tools use the build account, which sees only the Build workspace and its own empty one, so no personal task reaches the general side. Your own account's token is on the private gateways only.
- What it costs: each assignment is an Opus chat. Chaski cannot check OpenTodo's signature, so only its senders may reach its hooks (flow G); the agent stops unless the task is still assigned to bot-tintin.

## J. A pull request Kritika held back

Status: built, waiting on its setup (opentodo README, [The pull requests board](../../default/opentodo/README.md#the-pull-requests-board))

When Kritika reviews a pull request and does not approve it, a card appears on the OpenTodo Pull requests board. Pull requests it approves never show up there. Moving a card to In progress starts an agent that fixes the findings, hands the pull request back to you, and moves the card to Done once the pull request closes.

```mermaid
sequenceDiagram
    autonumber
    participant Y as You<br/>OpenTodo, GitHub
    box rgba(120,174,252,0.18) General scope
        participant K as Kritika
        participant C as Chaski
        participant G as General workshop<br/>any model
    end
    K->>C: review with findings<br/>(signed GitHub webhook)
    C->>Y: one card per pull request
    Y->>C: move the card to In progress
    C->>G: a chat in the Pull requests workspace<br/>with the card id
    G->>Y: fixes pushed to the branch, replies on each finding,<br/>card to Review, assigned to you
    Y->>Y: merge the pull request
    G->>Y: card to Done, completed
```

GitHub's repository webhook (Pull request reviews only) reaches Chaski's `github-review` route, the only path Envoy forwards to Chaski (`default/chaski/app/httproute.yaml`). The route checks GitHub's signature and passes only a review by `bot-dupont` in the `commented` state on an open pull request from a branch of the same repository. The card's `Idempotency-Key` comes from the repository and number, so later rounds add no card. The owner's OpenTodo webhook (`task.updated`, project Pull requests) reaches the `pr-start` route, which calls `create_agent` in the Pull requests workspace (`wks_777b994191c911d2`). The agent watches its pull request with Paseo's `subscribe_change_request` until it closes.

- Why it is safe: the public route accepts only signed requests, and the agent gets only the card id. It pushes to the pull request's own branch, never force-pushes and never merges.
- What it costs: each card you start is an Opus chat that stays open until the pull request closes. A pull request you merge without starting its card stays in Kritika findings; complete it by hand.
