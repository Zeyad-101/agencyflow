# AgencyFlow

[![Offline demo CI](https://github.com/Zeyad-101/agencyflow/actions/workflows/demo.yml/badge.svg?branch=main&event=push)](https://github.com/Zeyad-101/agencyflow/actions/workflows/demo.yml)

AgencyFlow takes a creative agency from client intake to weekly campaign reports. The account team can review a draft, see why a lead was excluded and retry an interrupted workflow without enrolling the same contact twice.

**n8n · Python · FastAPI · PostgreSQL · React · Docker Compose**

[Run locally](#run-locally) · [Read the case study](portfolio/case-study.md) · [Explore the workflows](#explore-the-workflows) · [View benchmarks](portfolio/benchmarks.md)

![Lumen Orchard Creative dashboard showing weekly outreach and reply categories](portfolio/assets/overview.png)

*One simulated client, four weeks. Lumen Orchard Creative started with 170 rows and recorded 128 deliveries. [Trace the 42-row difference](portfolio/case-study.md#from-import-to-delivery).*

## Across all three clients

The demo runs four weeks of synthetic activity in a median of **57.1 seconds** across [three local trials](portfolio/benchmarks.md). Provider responses are simulated and all mail stays in a local inbox. No API keys are required.

| Source rows | Valid contacts | Qualified | Approved | Delivered | Replies |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 500 | 468 | 410 | 380 | 372 | 50 |

The first run produces 12 weekly reports. Replaying the same events produces **zero additional deliveries** of those reports. The [release tests](tests/test_release.py) check both runs against the database and inbox.

## Explore the workflows

| Workflow | Operational safeguard | n8n export |
| --- | --- | --- |
| [Client onboarding](portfolio/assets/wf-01.png) | Resume after a timeout without recreating folders or sheets. | [Intake](workflows/n8n/01-onboarding.json) |
| [Lead qualification](portfolio/assets/wf-02.png) | Keep distinct people at the same company and flag missing evidence. | [Leads](workflows/n8n/02-leads.json) |
| [Campaign enrollment](portfolio/assets/wf-03.png) | Require fresh approval after a draft changes. | [Campaign](workflows/n8n/03-campaign.json) |
| [Reply triage](portfolio/assets/wf-04.png) | Apply opt-outs across accounts, including pending enrollments. | [Replies](workflows/n8n/04-replies.json) |
| [Weekly reporting](portfolio/assets/wf-05.png) | Recalculate both affected weeks when a late reply changes a comparison. | [Reports](workflows/n8n/05-reporting.json) |

The workflow diagrams follow the exported n8n graphs. See the [workflow guide](docs/workflows.md) for triggers and recovery steps.

### When the provider accepts a contact but the response never arrives

A retry could enroll the contact twice. AgencyFlow first checks whether the contact already belongs to the campaign. If the provider cannot confirm membership, the request goes to an operator for review. The [enrollment tests](tests/test_enrollment.py) reproduce the lost response and check that the provider receives only one write.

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

See the [architecture guide](docs/architecture.md) for service boundaries and the [integration status](docs/connections.md) for what has been tested locally and which live operations remain disabled.
