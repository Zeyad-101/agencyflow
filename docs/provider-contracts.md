# Provider calls in demo mode

Use `Provider().call(operation, payload, key)` from `backend.app.providers`. The equivalent internal request is a JSON POST to `http://simulator:8000/{operation}` with an `Idempotency-Key` header. Every payload includes a string UUID `client_id`. Use a stable nonblank key without spaces per client and operation. Replaying a successful write returns its original response. Changing that input under the same key returns 409. Use a fresh key for a new edit.

Every result includes `simulated: true`. Successful writes include their input fields and a generated UUID `id`. Use the returned IDs for related resources. All fields below are strings unless indicated. Unknown fields and malformed requests return 422. Missing resources return 404. The Python client raises `ProviderError` with `status_code`, including 502 for malformed responses.

| Operation | Required fields besides client_id | Optional fields and result details |
| --- | --- | --- |
| form.submit | company | domain, contact_email, icp, offer, target_countries (string list). WF-01 validates completeness and contact details. |
| drive.folder | name | Returns folder ID. |
| sheet.create | name, folder_id | Returns sheet ID. |
| sheet.row | sheet_id, row_id, values (nonempty list of scalar cells or nulls) | Keep row_id stable for edits. |
| sheet.rows | sheet_id | Returns rows with the latest write per row_id. |
| campaign.create | name | Returns status paused. |
| campaign.enroll | campaign_id, email | opening_line, confirmed (boolean). Returns status enrolled. |
| campaign.lookup | campaign_id, email | Returns the original enrollment with status enrolled or removed. |
| campaign.opt_out | campaign_id, email | Returns status removed. The application owns agency-wide suppression. |
| activity.record | campaign_id, email, event | event_id, occurred_at (UTC ISO 8601 text). |
| activity.feed | campaign_id | Returns events in insertion order. |
| inbox.send, report.deliver | recipient, subject, body | confirmed (boolean). Mailpit captures the message with a simulation label. |
| ledger | None | Returns requests and writes for this client. |

To simulate a committed enrollment with a lost response, add `"scenario": "timeout_after_write"` to campaign.enroll. On 504, reconcile with campaign.lookup before retrying. For a failed removal, use `"scenario": "removal_failed"` with campaign.opt_out. Retry without the scenario. Keep the local suppression active throughout.

The simulator is private to Docker Compose. Use only synthetic data. Connected adapters remain disabled in this phase.
