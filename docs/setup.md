# Run the local simulation

Install Docker Desktop with Linux containers and Compose v2.23.1 or newer. Checks also use PowerShell 7, Git and Python 3.12. Allow downloads for the initial builds. Start in the repository root. No credentials or configuration files are needed. Database passwords are disposable demo constants.

```powershell
docker compose up --build
```

In another terminal run `docker compose ps -a`. Expect migrate to exit with code 0 and the other services to become healthy. Wait for **n8n** before trying replay. First startup imports and publishes six workflows and can take several minutes.

| Open locally | What to do |
| --- | --- |
| [Dashboard](http://127.0.0.1:5173) | Choose Walkthrough for a guided approval or Full replay for recorded synthetic approvals. |
| [n8n](http://127.0.0.1:5678) | The optional editor may prompt for a local owner. Use fictional details in your own disposable instance. Replay works without editor setup. Restart replaces edits to bundled workflow IDs. |
| [Mailpit](http://127.0.0.1:8025) | Inspect captured checklists, owner alerts and reports. |

If a port is busy set N8N_PORT, DASHBOARD_PORT or MAIL_PORT in the shell before startup. For example, use `$env:N8N_PORT='15678'` and open the editor on 15678. Use `docker compose port proxy 5678` to confirm the mapping. For a failed action check Executions and `docker compose logs --tail 30 n8n api`. Keep logs private.

After Full replay, stop with `docker compose stop`. Start again with `docker compose up -d --wait` and reload Overview to check that the client records remain. Use **Reset demo** and confirm to clear sample clients, simulator state and sample files before switching scenarios. Use a fresh project for exact inbox counts. Stop with `docker compose stop` when done.

## Verify from a full clone

```powershell
./infra/test.ps1 tests
./infra/release.ps1
python scripts/audit_release.py
```

The first command uses the separate agencyflow-test stack. Stop it with `docker compose -p agencyflow-test --profile test stop`. The second creates and removes an isolated project, imports all six exports, checks two replays and exercises recovery. The audit scans Git history, tracked and nonignored files for common leaks, checks inline local links and requires labeled evidence. Review screenshots and staged changes manually before sharing. Keep private files outside the checkout.
