# Lumen Orchard Creative

A simulated four-week campaign for a creative agency targeting UK software founders.

The account team imported 170 rows. The campaign reached 128 inboxes. To explain the difference, the team needs to see which records failed validation, which prospects qualified and which drafts are still waiting for approval.

![Lumen Orchard campaign overview](assets/overview.png)

## From import to delivery

| Stage | Remaining | What changed |
| --- | ---: | --- |
| [Source list](../demo/fixtures/baseline.json) | 170 | Original rows for this account |
| Validation | 159 | Four invalid rows and seven duplicates removed |
| Qualification | 139 | Twenty contacts fell outside the target profile |
| Approval | 130 | Nine drafts stayed in the review queue |
| Delivery | 128 | Two messages bounced |

Each approval applies to one recipient, campaign and draft version. If an operator edits an approved draft, it goes back into review. The nine pending drafts stay out of the campaign even when the workflow runs again.

## Reading the reply rate

The dashboard counts 17 first replies from 128 deliveries, a **13.28% reply rate**. Four replies were automatic. Three contacts expressed interest and triggered an alert for the account owner. The team can open those drafts first and leave the automated responses for later review.

## Reproduce the results

1. [Start the local demo](../docs/setup.md) and choose **Full replay**.
2. Select **Lumen Orchard Creative** and **All dates**. The overview shows this account alone. The replay banner totals all three clients.
3. Compare each November week with the corresponding report in [Mailpit](http://127.0.0.1:8025).
4. Repeat the replay. The inbox should still contain just four weekly reports for this account.

## A failure worth replaying

Run `./infra/test.ps1 tests/test_enrollment.py` in a separate test stack. The provider accepts an enrollment but the acknowledgement times out. Reconciliation looks up membership before another attempt. Inspect [the enrollment assertions](../tests/test_enrollment.py) for the resulting single provider write. This failure is injected separately from the baseline.

[Timing trials](benchmarks.md) measure local execution. Manual effort and business impact remain unmeasured.
