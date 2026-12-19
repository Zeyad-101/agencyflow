# AgencyFlow

A fictional creative agency automation demo. This foundation starts PostgreSQL, n8n and a capture-only Mailpit inbox.

Use Docker Desktop with Linux containers, Compose v2.23.1+ and PowerShell 7. Allow network access for the first image downloads and test build. Demo services run on an internal network. Only the nginx proxy joins a second network to publish the two UI ports. It uses NET_ADMIN to remove its default route before listening. The database passwords are public demo constants for disposable local use only.

Run `docker compose up --build` from this directory. Open [n8n](http://127.0.0.1:5678) and [Mailpit](http://127.0.0.1:8025). If prompted, create a fictional local n8n owner. No vendor keys are required. Containers can send test mail to `mail:1025`. To change occupied ports copy `.env.example` to `.env` and edit the port numbers. Stop with `docker compose down` to retain local data.

Run `./infra/test.ps1 tests/test_stack.py` for a health and isolation check. This uses a separate agencyflow-test project, its own volumes and ephemeral loopback ports. The host inspects Docker and passes a limited snapshot to pytest. Use `docker compose -p agencyflow-test --profile test ps` for status and `docker compose -p agencyflow-test --profile test down` to stop it.
