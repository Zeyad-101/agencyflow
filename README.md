# AgencyFlow

**Five n8n workflows take a creative agency from client intake to weekly reporting.** Operators review personalized drafts in a React dashboard, track replies, and recover interrupted runs without duplicating outreach.

[Case study](portfolio/case-study.md) · [Run locally](#run-locally) · [Architecture](docs/architecture.md) · [Benchmarks](portfolio/benchmarks.md) · [Integration status](docs/connections.md)

![AgencyFlow dashboard showing the simulated campaign for Lumen Orchard Creative](portfolio/assets/overview.png)

## What happens to 500 leads?

Three fictional clients share one local installation. The replay uses synthetic records, fixed AI responses and simulated provider APIs. Mailpit captures messages locally. No vendor accounts or API keys are needed.

| Stage | Result from the full replay |
| --- | --- |
| Import | 468 unique valid leads, 20 duplicates and 12 invalid rows |
| Qualification | 410 matches and 58 nonmatches |
| Approval | 380 recorded approvals and 30 drafts awaiting review |
| Replies | 50 replies, including 10 interested contacts and 4 opt-outs |
| Reporting | 12 weekly reports across four weeks, zero additional deliveries on replay |

The median full run took **57.064 seconds** across [three local trials](portfolio/benchmarks.md). These timings measure the demo. The campaign figures are simulated.

## Run locally

Start Docker Desktop with Linux containers, then run these commands in a terminal.

```sh
git clone https://github.com/Zeyad-101/agencyflow.git
cd agencyflow
docker compose up --build
```

Wait for n8n to become healthy, then open the [dashboard](http://127.0.0.1:5173).

1. Choose **Full replay** to process the four-week dataset. Inspect the reports in the [local inbox](http://127.0.0.1:8025).
2. Run it again. Check that the inbox count stays the same.
3. Reset the demo before switching to **Walkthrough** to review and approve a draft yourself.

See [setup and recovery](docs/setup.md) for prerequisites, ports, troubleshooting and test commands.

## Explore the workflows

| Workflow | Engineering decision |
| --- | --- |
| [01 · Client onboarding](portfolio/assets/wf-01.png) | Resume provisioning from saved resource IDs after a timeout. |
| [02 · Lead qualification](portfolio/assets/wf-02.png) | Deduplicate within each client and route missing evidence to review. |
| [03 · Campaign enrollment](portfolio/assets/wf-03.png) | Bind approval to a recipient, campaign and draft version. Check provider state before retrying a write. |
| [04 · Reply triage](portfolio/assets/wf-04.png) | Process explicit opt-outs before AI classification and block further enrollment across accounts. |
| [05 · Weekly reporting](portfolio/assets/wf-05.png) | Revise late activity and week-over-week comparisons without resending reports. |

The diagrams above are rendered from the [n8n workflow exports](docs/workflows.md). Follow [one client through the system](portfolio/case-study.md) or use the [five walkthrough scripts](portfolio/walkthroughs.md).

## How it works

```mermaid
flowchart LR
  Dashboard[React dashboard] --> API[FastAPI]
  API -->|Replay| N[n8n]
  N -->|Workflow commands| API
  API --> PostgreSQL
  API --> Simulator[Provider simulator]
  Simulator --> Mailpit
```

FastAPI owns validation, approval rules and reporting calculations. PostgreSQL stores client records, run history and retry checkpoints. The [offline test workflow](https://github.com/Zeyad-101/agencyflow/actions/workflows/demo.yml) checks the application, browser interactions and clean-install replay.

This independent portfolio reconstruction runs locally. The [provider matrix](docs/connections.md) distinguishes mock-tested adapters from disabled operations. Live vendor accounts and Power Automate delivery have not been verified.
