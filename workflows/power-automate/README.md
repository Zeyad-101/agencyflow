# Controlled weekly reporting

Demo runs each Monday at 09:00 Asia/Dubai. To replay, POST JSON to the local n8n webhook `/webhook/reporting` with `client_id` and either a Monday `week_start` or a timezone-aware `clock`. The clock selects the previous Dubai week. Look for the simulated message in Mailpit. Revisions refresh the sheet without sending again.

## Tenant checklist

This repository includes the payload contract only. Tenant creation, solution export, reimport, mailbox binding and replay remain unverified. External delivery is disabled.

1. In a development tenant create an unmanaged AgencyFlow solution. Add environment variables for ControlledMailbox and AllowedRecipient and an Office 365 Outlook connection reference named ReportDrafts. Bind it only to the controlled test mailbox.
2. Add an authenticated HTTP trigger. Use [the report schema](report.schema.json) for validation. Restrict callers to the designated application. Require a separate operator approval tied to the exact payload before allowing any mailbox action. Reject empty configuration, simulated payloads, unexpected clients, revisions and any recipient other than the single configured test address.
3. Reserve the pair of client_id and report_id with a unique Dataverse key before creating the draft. Exclude version from this key. Stop on a duplicate. On an uncertain outcome inspect the mailbox and reservation before any retry.
4. Map recipient to To and html to the HTML body of an Outlook draft. Include report_id in the subject. Keep CC and BCC empty. Save the draft identifier against the reservation. Do not add a send action.
5. Export the solution, unpack it and inspect for tokens, URLs, addresses and environment bindings. Only publish sanitized files after verification. Import the packaged solution into a second test environment, set both variables, rebind ReportDrafts and verify the mailbox identity. Replay one approved test payload twice and check for exactly one draft and zero sends. Verify a different recipient creates no draft. Record tenant verification separately.
