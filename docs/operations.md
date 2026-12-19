# Workflow recovery

Run `docker compose up --build` after changing exports in `workflows/n8n/`. Each JSON file supplies one workflow with a unique stable ID. Startup waits for migrations and API readiness, imports the bundle, links the shared error workflow and publishes each workflow by ID. Local editor changes to these IDs are replaced on startup. The `agencyflow-test` project alone includes the failing probe. Run `./infra/test.ps1 tests/test_recovery.py` to exercise it.

Give each checkpoint a stable UUID and register its retry handler when FastAPI loads the workflow module.

```python
@command("folder", reconcile=find_folder)
def provision(client_id, operation_id, payload):
    return provider.call("drive.folder", payload, str(operation_id))

result = execute(op_id, lambda: provision(client_id, op_id, data),
                 client_id=client_id, workflow="folder", payload=data,
                 reconcile=lambda: find_folder(client_id, op_id, data))
```

Use JSON-safe input and output without credentials. Return a dict on success. Raise ProviderError for a provider failure. After an ambiguous write the lookup must return the stored result, return None only for confirmed absence, or raise if uncertain. Stop the workflow on a review result. Successful checkpoints return their stored response on replay.

Read attempts at `GET /v1/clients/{client_id}/runs`. To retry the latest failed attempt use `POST /v1/runs/{run_id}/retry?client_id={client_id}` with an `Idempotency-Key` header. A retry keeps the operation ID and requires a registered handler. n8n failures outside a command carry no reliable client context. The shared workflow stores just execution ID, workflow ID, timestamp and review status in `workflow_incidents`. Inspect these separately using the n8n execution ID.
