---
area: "[[Homelab]]"
categories:
  - "[[Resources]]"
reviewed: 2026-12-09
summary: Where every notification comes from, the two hubs it goes through, and which severities reach the phone and the alerts board.
topics:
  - "[[Cluster]]"
created: 2026-12-09T01:00
---

# Notifications

Two hubs, one per kind of message. Problems go through Alertmanager, which decides by severity what pages you and what becomes a card on the alerts board. Events (a download finished, a reminder is due) go through Chaski straight to Pushover and never become cards. A new sender joins one of the two; nothing sends to Pushover on its own.

```mermaid
flowchart LR
    subgraph Problems
        pr[Prometheus rules] --> am[Alertmanager]
        gatus[Gatus checks] -->|gatus-rules| am
        flux[Flux errors] -->|Provider alertmanager| am
    end
    subgraph Events
        arr[Sonarr, Radarr] --> ch[Chaski]
        ot[OpenTodo reminders] -->|webhook channel| ch
    end
    am -->|Alerts app| po[Pushover]
    am -->|warning, error, critical| board[Chaski → OpenTodo Alerts board]
    ch -->|Media and Tasks apps| po
```

| Severity          | Sent by                 | Pushover                  | Alerts board |
| ----------------- | ----------------------- | ------------------------- | ------------ |
| critical, warning | Prometheus rules, Gatus | yes                       | yes          |
| error             | Flux                    | yes                       | yes          |
| info              | some rules              | yes                       | no           |
| none              | Watchdog, InfoInhibitor | no (heartbeat, blackhole) | no           |

- Alertmanager's routes: `kubernetes/apps/main/observability/kube-prometheus-stack/app/alertmanagerconfig.yaml`. Gatus's rules sit next to its config (`observability/gatus/app/prometheusrule.yaml`); Flux's Provider and Alert are the `components/common/alerts` Component.
- Chaski's routes: `kubernetes/apps/main/default/chaski/app/helmrelease.yaml`.
- Pushover groups messages by application, one per kind: Alerts (Alertmanager), Media (Chaski's `pushover-media`: Sonarr, Radarr) and Tasks (`pushover-tasks`: OpenTodo). A new kind of event gets its own application and target; its token goes in the `pushover` Bitwarden item.
- The alerts board and its agent: [flow G](../kubernetes/apps/main/llm/docs/flows.md#g-a-homelab-alert).
- The assistant's own messages (the Bot Chat in the Hermes app) are neither: they are part of the conversation.
