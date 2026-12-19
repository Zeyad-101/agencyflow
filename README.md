# AgencyFlow

[![Offline demo CI](https://github.com/Zeyad-101/agencyflow/actions/workflows/demo.yml/badge.svg?branch=main&event=push)](https://github.com/Zeyad-101/agencyflow/actions/workflows/demo.yml)

AgencyFlow handles client onboarding, outreach approvals and weekly campaign reports for a creative agency. Five n8n workflows share a client record so the account team can see which leads are ready, which messages need review and what happened after a campaign ran.

[Run locally](#run-locally) · [Read the case study](portfolio/case-study.md) · [Browse the workflows](docs/workflows.md)

![AgencyFlow dashboard showing the simulated campaign for Lumen Orchard Creative](portfolio/assets/overview.png)

## A campaign in numbers

Lumen Orchard Creative starts with 170 rows. After validation, qualification and approval, 130 contacts enter its campaign. Of the 17 replies, four are automatic and three express interest. The [case study](portfolio/case-study.md) traces those numbers back to the original list.

The local demo covers three fictional clients over four weeks. It uses synthetic data, simulated provider responses and a local inbox. No API keys are required.

| Imported rows | Valid contacts | Qualified | Approved | Replies | Weekly reports |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 500 | 468 | 410 | 380 | 50 | 12 |

## What happens when a request times out?

A campaign provider can accept a contact just before the connection drops. Retrying immediately risks enrolling that person twice. AgencyFlow checks membership first. If it still can't confirm the result, the operator gets a review task. The [enrollment tests](tests/test_enrollment.py) reproduce this failure.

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

The React dashboard and n8n call the same FastAPI endpoints. PostgreSQL stores client records, draft versions and retry checkpoints. Mailpit captures the emails so you can inspect them without sending anything.

A full replay took a median of **57.1 seconds** across three local runs. The [benchmark notes](portfolio/benchmarks.md) include the raw timings and hardware. The [architecture guide](docs/architecture.md) explains how the services communicate, and the [integration status](docs/connections.md) lists the live operations that remain unverified or disabled.
