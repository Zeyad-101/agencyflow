# Where did Lumen Orchard’s 170 rows go?

Lumen Orchard Creative is a fictional agency targeting UK software founders. Its simulation starts with a brief and ends with four weekly reports. An operator should be able to explain each difference between the source list, the campaign and the inbox.

## Reconstruct the account

From a clean [local setup](../docs/setup.md), choose **Full replay**. In Clients select Lumen Orchard Creative and inspect the workspace. Look in Mailpit for its welcome checklist. The campaign starts paused.

The [scenario](../demo/fixtures/baseline.json) allocates 170 rows to this account. Four invalid rows and seven repeats leave 159 distinct valid leads. Of those, 139 qualify. Recorded synthetic approvals cover 130 recipients, leaving nine drafts pending. Compare Leads with the account’s Overview for All dates. The replay banner counts all three accounts.

Two bounces leave 128 deliveries. The [dashboard capture](assets/overview.png) shows 53 unique opens and 17 replies, including four automated replies. Only three recipients expressed interest. Dividing 17 by 128 explains the 13.28% reply rate. Inspect Campaigns, then filter Overview by each November week and compare with the four captured reports. Run Full replay again and check for zero new reports.

## A failure worth replaying

Run `./infra/test.ps1 tests/test_enrollment.py` in a separate test stack. The provider accepts an enrollment but the acknowledgement times out. Reconciliation looks up membership before another attempt. Inspect [the enrollment assertions](../tests/test_enrollment.py) for the resulting single provider write. This failure is injected separately from the baseline.

[Timing trials](benchmarks.md) measure local execution. Manual effort and business impact remain unmeasured.
