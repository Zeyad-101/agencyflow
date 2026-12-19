# Local demo timings

**Median full replay time was 57.064 seconds** across three automated trials. Each produced 380 enrollments and 12 new simulated report deliveries. All 620 n8n executions per trial succeeded. No manual trials were available, so time savings remain unknown.

## Elapsed seconds

| Workflow | Fixed input per trial | Trial 1 | Trial 2 | Trial 3 | Median |
| --- | --- | ---: | ---: | ---: | ---: |
| WF-01 Onboarding | 3 client briefs | 1.729 | 0.680 | 0.828 | 0.828 |
| WF-02 Qualification | 500 rows in 3 imports | 4.833 | 4.277 | 4.499 | 4.499 |
| WF-03 Campaign | 3 campaigns, 380 recorded approvals | 28.859 | 24.302 | 24.120 | 24.302 |
| WF-04 Triage | 546 activity events and 50 replies | 25.638 | 23.749 | 26.008 | 25.638 |
| WF-05 Reporting | 12 client-weeks | 1.925 | 1.504 | 1.514 | 1.514 |
| Full replay | One four-week scenario | 63.158 | 54.607 | 57.064 | 57.064 |

Hands-on work was 0 seconds in every timed interval. A script ran each replay unattended with synthetic approval decisions. Setup, launching the script, resetting data and reviewing results fell outside the clock. The campaign interval includes applying the recorded decisions. Live human review time remains unmeasured.

## Measurement protocol

The Windows host used an AMD Ryzen 5 3600. Docker Engine 29.10.1 had two CPUs and 2.84 GiB RAM available. The already-running test stack used local simulators, fixed AI responses and captured mail.

Use revision `5764205` and seed 4217 for 2–29 November 2026 in Asia/Dubai. The Git blob IDs under `demo/fixtures/` were `dd69ea60` for baseline.json, `6f89ea24` for approvals.json and `488bb93c` for ai.json. Start the isolated test stack with `./infra/test.ps1 tests/test_stack.py`. Keep other tests idle.

Repeat these steps three times from the runner in the disposable `agencyflow-test` project.

1. POST `{}` to `http://api:8000/v1/demo/reset` and confirm reset. Record the maximum ID in the n8n database's `execution_entity` table.
2. Start Python's `time.perf_counter()` immediately before posting `{"mode":"full"}` to `http://api:8000/v1/demo/replay` with the same HTTPX client. Stop after parsing the successful JSON response.
3. Wait two seconds outside the clock. For rows above the recorded ID, group by workflowId and status. Verify success for 3, 3, 6, 596 and 12 calls respectively for WF-01 through WF-05. Subtract the earliest startedAt from the latest stoppedAt in each group.

Each workflow interval includes gaps between its calls. Inter-stage overhead and independent medians mean the rows need not sum to the full replay.

## Future manual comparison

Repeat each workflow by hand three times using the same environment, fixture and sample size. Start when prepared input is available and stop when equivalent output is recorded. Use a separate stopwatch for active operator work, pausing it during system waits. Check equivalent outcomes before comparing. Pass one workflow at a time to `scripts.benchmark.summarize` with mode `manual` or `automated`, workflow, fixture, sample_size, environment, hands_on_seconds and elapsed_seconds. Savings are the manual median minus the automated median for each clock.
