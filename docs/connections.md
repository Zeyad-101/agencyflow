# Sandbox connection evidence

Checked 2026-12-19. All results below come from documentation review and synthetic HTTP fixtures or local denial tests. No vendor account, outbound request, mailbox, or connected workflow was exercised. The demo remains the supported end-to-end path.

| Operation | Contract checked and limits on that date |
| --- | --- |
| Drive folder and blank spreadsheet | [Create](https://developers.google.com/workspace/drive/api/reference/rest/v3/files/create) and [list](https://developers.google.com/workspace/drive/api/reference/rest/v3/files/list) tested with mock responses. A private operation marker recovers a visible match. Serialize writers and inspect the folder after an ambiguous write. Search visibility and concurrency are unverified. |
| Sheets rows | [Values read](https://developers.google.com/workspace/sheets/api/reference/rest/v4/spreadsheets.values/get) reviewed. Live imports, edits and template setup disabled pending a verified stable ID and version mapping. |
| Campaign | [Get](https://developer.lemlist.com/api-reference/endpoints/campaigns/get-campaign) tested against assumed paused and running fixtures. Only reuse one matching paused test shell. Automatic [creation](https://developer.lemlist.com/api-reference/endpoints/campaigns/create-campaign) and [enrollment](https://developer.lemlist.com/api-reference/endpoints/leads/create-lead-in-campaign) disabled because a paused-only write condition was not verified. |
| Lookup and opt-out | Mock [email lookup](https://developer.lemlist.com/api-reference/endpoints/leads/get-lead-by-email-or-id) checks the returned campaign and address. A match indicates membership only. Mock [campaign unsubscribe](https://developer.lemlist.com/api-reference/endpoints/leads/unsubscribe-lead-from-campaign) checks the same fields. Inspect uncertain removals manually and retain local suppression. |
| Activity and webhook | [Polling](https://developer.lemlist.com/api-reference/endpoints/activities/get-many-activities) tested on a single page. Only recognized mail events and selected unsubscribe types are mapped. Live [webhooks](https://developer.lemlist.com/api-reference/endpoints/webhooks/add-webhook) rejected because signature verification could not be established. |
| OpenAI | Mock [structured Responses](https://platform.openai.com/docs/guides/structured-outputs) request and token accounting. Model-specific schema compatibility and billing unverified. Use ai.infer for reservations and validation. |
| Power Automate | [Authenticated trigger](https://learn.microsoft.com/en-us/power-automate/oauth-authentication) reviewed. Local draft payload and denial checks only. No tenant available. [Solution export, import, Outlook binding and replay](../workflows/power-automate/README.md) remain open. All mailbox actions disabled. |

## Configuration boundary

The default Docker network remains internal. The optional overlay alone does not provide vendor access. No live egress or production deployment is supplied. Keep credentials outside exports. Exercise contracts with `./infra/test.ps1 tests/test_connections.py`.

Direct Provider.call sandbox use requires AGENCYFLOW_MODE and the selected service mode set to connected and CONNECTED_CLIENT_ID set to a single test client UUID in the process. Restrict GOOGLE_TOKEN to a disposable workspace. List the parent first in TEST_FOLDERS and approve the resulting folder ID separately before creating a spreadsheet. Use LEMLIST_API_KEY for an isolated account, one TEST_CAMPAIGNS ID and only controlled TEST_RECIPIENTS. The opt-out operation can change remote membership if given network access. MICROSOFT_TOKEN cannot enable delivery. AI requires OPENAI_MODE, OPENAI_API_KEY, AI_MODEL, AI_MONTHLY_USD and both AI_INPUT_PER_MILLION and AI_OUTPUT_PER_MILLION. Provide any settings absent from the overlay separately in a controlled process. Existing demo-only route guards remain in effect.

## Verification status

| Status | Scope |
| --- | --- |
| Simulated | End-to-end intake, imports, approvals, triage, reporting and local mail capture |
| Contract-tested | Mock Drive, Sheets file creation, selected Lemlist and OpenAI requests, local Power Automate payload and denial checks |
| Verified in a test account | None. Live bindings, vendor behavior and Outlook solution import remain open. |
