# Workflow evidence

These are simulated outcomes from the four-week fixture. Each canvas is an offline rendering of node positions and edges from the linked n8n export. Open the [scripts](../portfolio/walkthroughs.md) for reproduction steps.

| Canvas and problem | Trigger and system | Recovery | Replay result |
| --- | --- | --- | --- |
| [01 Incomplete brief](../portfolio/assets/wf-01.png) | [Intake webhook](../workflows/n8n/01-onboarding.json) validates before provisioning | Correct the offer and resume at the first missing resource | Three workspaces |
| [02 Repeated rows](../portfolio/assets/wf-02.png) | [Lead webhook](../workflows/n8n/02-leads.json) normalizes per client and checks fit | Reject invalid rows and reuse existing addresses | 468 unique valid leads from 500 inputs |
| [03 Stale consent](../portfolio/assets/wf-03.png) | [Campaign request](../workflows/n8n/03-campaign.json) checks the exact approved version | Review edits again and reconcile uncertain writes | 380 enrollments |
| [04 Unsubscribe during retry](../portfolio/assets/wf-04.png) | [Event webhook](../workflows/n8n/04-replies.json) authenticates, deduplicates and routes | Keep local suppression active through removal failures | 50 replies and 10 owner alerts |
| [05 Duplicate reports](../portfolio/assets/wf-05.png) | [Monday 09:00 Dubai or manual replay](../workflows/n8n/05-reporting.json) groups by send week | Revise late cohorts without automatic redelivery | 12 reports and zero additional deliveries on repeat |

The [shared error workflow](../workflows/n8n/00-error.json) records incidents for review. See [operations](operations.md).
