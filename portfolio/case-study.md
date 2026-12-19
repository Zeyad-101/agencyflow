# Lumen Orchard Creative

A simulated four-week campaign for a creative agency targeting UK software founders.

The account team imported 170 rows. The simulated campaign recorded 128 deliveries. To explain the difference, the team needs to see which records failed validation, which prospects qualified and which drafts are still waiting for approval.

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

| Week starting in 2026 | Delivered | Unique opens | Replies | Automatic | Interested |
| --- | ---: | ---: | ---: | ---: | ---: |
| 2 Nov | 25 | 10 | 3 | 0 | 0 |
| 9 Nov | 31 | 14 | 4 | 1 | 1 |
| 16 Nov | 37 | 15 | 5 | 2 | 1 |
| 23 Nov | 35 | 14 | 5 | 1 | 1 |
| **Total** | **128** | **53** | **17** | **4** | **3** |

The dashboard counts the first reply from each recipient, including automatic responses. That gives a **13.28% reply rate** (17 of 128 deliveries). Excluding four automatic replies brings the rate to **10.16%** (13 of 128).

The last two weeks both had five replies. In the final week, one fewer was automatic, but the number of interested contacts stayed at one. The account owner received one alert in each of those weeks. That distinction matters when deciding how much follow-up work to schedule.

[Reporting code](../backend/app/reports.py) · [Synthetic events](../demo/fixtures/stats.json) · [Reporting tests](../tests/test_reports.py)

## Reproduce the results

1. [Start the local demo](../docs/setup.md) and choose **Full replay**.
2. Select **Lumen Orchard Creative** and **All dates**. The overview shows this account alone. The replay banner totals all three clients.
3. Compare each November week with the corresponding report in [Mailpit](http://127.0.0.1:8025).
4. Repeat the replay. The inbox should still contain just four weekly reports for this account.

## A failure worth replaying

Run `./infra/test.ps1 tests/test_enrollment.py` in a separate test stack. The provider accepts an enrollment but the acknowledgement times out. Reconciliation looks up membership before another attempt. Inspect [the enrollment assertions](../tests/test_enrollment.py) for the resulting single provider write. This failure is injected separately from the baseline.

[Timing trials](benchmarks.md) measure local execution. Manual effort and business impact remain unmeasured.
