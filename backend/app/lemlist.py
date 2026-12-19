"""Lemlist sandbox. Never launch a campaign or add recipients."""
from urllib.parse import quote

from pydantic import TypeAdapter

from .connected import configured, identifier, request
from .provider_contracts import Email
from .providers import ProviderError, allowed

API = "https://api.lemlist.com/api"
EVENTS = dict(emailsSent="sent", emailsOpened="opened", emailsBounced="bounced",
              emailsReplied="reply", emailsUnsubscribed="unsubscribe", apiUnsubscribed="unsubscribe",
              manualUnsubscribed="unsubscribe")


def call(operation, data, key):
    auth = ("", configured("LEMLIST_API_KEY"))
    if operation == "campaign.create":
        campaign = identifier(configured("TEST_CAMPAIGNS"))
        shell = request("GET", f"{API}/campaigns/{campaign}", auth=auth)
        if (shell["_id"], shell["status"], shell["name"]) != (campaign, "paused", data["name"]):
            raise ProviderError(403, "Matching paused campaign required")
        return dict(data, id=campaign, status="paused")
    campaign = identifier(data["campaign_id"])
    if not allowed("TEST_CAMPAIGNS", campaign):
        raise ProviderError(403, "Test campaign required")
    if operation == "activity.feed":
        events = []
        for offset in range(0, 10000, 100):
            page = request("GET", API + "/activities", auth=auth,
                           params=dict(campaignId=campaign, offset=offset, limit=100))
            if not isinstance(page, list) or len(page) > 100:
                raise ValueError
            for item in page:
                if item["campaignId"] != campaign:
                    raise ValueError
                if item["type"] in EVENTS:
                    events.append(dict(data, event_id=identifier(item["_id"]), event=EVENTS[item["type"]],
                                       email=item["leadEmail"], occurred_at=item["createdAt"]))
            if len(page) < 100:
                return {"events": events}
        raise ProviderError(409, "Activity feed exceeds sandbox limit")
    if operation not in ("campaign.lookup", "campaign.opt_out"):
        raise ProviderError(403, "Enrollment and webhook writes disabled")
    email = TypeAdapter(Email).validate_python(data["email"])
    if not allowed("TEST_RECIPIENTS", email):
        raise ProviderError(403, "Test email required")
    removal = operation == "campaign.opt_out"
    if removal:
        lead = request("DELETE", f"{API}/campaigns/{campaign}/leads/{quote(email, safe='')}", auth=auth)
    else:
        lead = request("GET", API + "/leads", params={"email": email}, auth=auth)
    if lead["campaignId"] != campaign or lead["email"] != email:
        raise ValueError
    return dict(data, id=identifier(lead["_id"]), status="removed" if removal else "enrolled")
