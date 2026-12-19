# AgencyFlow

A creative agency needs to move briefs, lead lists and replies between tools without duplicating outreach or losing approval history.

**Independent simulation.** Every account, response and campaign outcome is fictional. Mail stays in a local inbox.

![Dashboard after a synthetic replay](portfolio/assets/overview.png)

```mermaid
flowchart LR
  Dashboard --> API[FastAPI]
  API -->|replay| N[n8n]
  N -->|commands| API
  API --> PostgreSQL
  API --> Simulator
  Simulator --> Mailpit
```

Run `docker compose up --build` and wait for n8n readiness before opening the [dashboard](http://127.0.0.1:5173). See [setup and recovery](docs/setup.md) for ports, reset and verification.

## Follow one account

Read the [case study](portfolio/case-study.md) alongside the [five walkthrough scripts](portfolio/walkthroughs.md). These canvases render the exported n8n graphs directly.

[01 Intake](portfolio/assets/wf-01.png) · [02 Leads](portfolio/assets/wf-02.png) · [03 Approval](portfolio/assets/wf-03.png) · [04 Replies](portfolio/assets/wf-04.png) · [05 Reports](portfolio/assets/wf-05.png)

Inspect the [workflow evidence](docs/workflows.md), [architecture](docs/architecture.md), [provider verification matrix](docs/connections.md) and [measured timings](portfolio/benchmarks.md). No vendor account was tested.
