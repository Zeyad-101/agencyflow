# Five simulation walkthroughs

Allow 60–90 seconds each including the indicated screen pauses. Follow the [setup guide](../docs/setup.md). Use one continuous guided session for the first four segments. Prepare test output and the full replay separately so build time stays off camera.

## WF-01 · Recover the brief

**0–20 s** Open [the intake canvas](assets/wf-01.png). “This simulated agency handles several accounts. If a brief arrives without an offer, creating a folder or a campaign would leave the next operator guessing what to put in it. Watch the decision immediately after validation.”

**20–45 s** Click Walkthrough and pause on the correction. “Here is the missing field. The correction draft tells us what the client needs to supply. We can review the suggested offer before committing any resources.”

**45–75 s** Click Correct intake. Hold on Workspace ready and open Mailpit. “The corrected record now has a workspace. The workflow creates the folder, sheet, paused campaign and tracker entry in order. Here is the captured welcome checklist. A retry can reuse completed steps.”

## WF-02 · Import the same rows twice

**0–20 s** Show [lead intake](assets/wf-02.png) and return to the sample list. “A teammate might import yesterday’s file again. I want the second import to preserve the original lead and explain what happened to every rejected row.”

**20–45 s** Click Import twice. Point at the row number and missing fields. “We sent the same two rows through validation twice. This message identifies the incomplete row. The second pass added zero leads. An operator can now correct the source without recreating the accepted contact.”

**45–75 s** Pause on Cedar Grove and its evidence. “The matching key uses the client and normalized address. Sharing a company domain alone would never merge two people. The company excerpt supports this draft. Approval is still pending.”

## WF-03 · Catch an edit before enrollment

**0–20 s** Show [campaign review](assets/wf-03.png). “This opening line is tied to a specific recipient, campaign and version. Suppose another operator changes the text while I still have this page open.”

**20–50 s** Show [the browser test](../tests/test_controls.py) beside the output of `./infra/test.ps1 tests/test_controls.py`. “The test edits the draft through the API. Watch the assertions after the first click. The stale approval triggers a refresh. The replacement text appears, giving the reviewer another chance to decide. Even two clicks on the refreshed version produce one enrollment.”

**50–75 s** Return to the untouched guided example. Read the evidence and click Approve and enroll. “The dashboard confirms one enrollment. We still need a send event before counting outreach.”

## WF-04 · Stop a pending retry

**0–20 s** Open [reply triage](assets/wf-04.png). “A positive reply deserves attention from the account owner. A later unsubscribe must also reach any work already waiting in another campaign.”

**20–45 s** Click Replay reply and opt-out. Pause on the blocked result and show the captured owner alert. “The interested response triggered a review notification. The system never sent a conversational reply. Once the opt-out arrived, re-enrollment was blocked.”

**45–80 s** Show `./infra/test.ps1 tests/test_optout.py` and [the retry scenario](../tests/test_optout.py). “Here the same recipient appears under two clients. The waiting operation must recheck suppression. Even if provider removal needs another attempt, the local block stays active. Inspect the provider write assertions before clearing the incident.”

## WF-05 · Reconcile a weekly report

**0–20 s** Show [the reporting canvas](assets/wf-05.png) and the guided weekly observations. “The schedule runs Monday morning in Dubai. Manual replay lets us inspect the same calculation without waiting for the next scheduled run.”

**20–50 s** Switch to a completed Full replay. Select Lumen Orchard Creative and All dates. “Across four weeks we contacted 130 people. Two bounced, so 128 received the message. Seventeen first replies divided by 128 gives 13.28 percent. Four of those replies were automated.”

**50–80 s** Select one week and compare its contacted and reply counts with the matching Mailpit report. “The send week determines which report gets revised. A late event can change that record without triggering a second delivery.” Show the second replay’s zero new reports.
