# Simulation boundaries

The [overview diagram](../README.md) traces the local network. An nginx proxy publishes three loopback ports and removes its default route. Application services share an internal Docker network. The browser calls FastAPI through the dashboard proxy. Demo replay invokes n8n webhooks, which call the same scoped API commands used in tests.

PostgreSQL holds application records separately from n8n history. Client IDs scope leads and campaigns. Suppression spans clients so an opt-out can block another attempt without exposing the other account. Draft versions tie approval to recipient and campaign. Enrollment records membership. Activity records supply send and reply counts.

The local simulator records provider writes and routes mail into Mailpit. Fixed AI fixtures support repeatable scoring and triage. An uncertain write requires a lookup before retry. See [checkpoint recovery](operations.md) and the [verification matrix](connections.md) for limits. Connected credentials alone never switch the demo into live delivery.
