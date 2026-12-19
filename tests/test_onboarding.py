import json
import subprocess
import sys
from pathlib import Path
from uuid import uuid4

import httpx


def form():
    client = json.loads(Path("demo/fixtures/baseline.json").read_text())["clients"][0]
    return dict(client, id=str(uuid4()), submission_id=str(uuid4()), campaign_id=str(uuid4()))


def test_validation(api):
    data = dict(form(), contact_email="bad", lead_headers=["email"], offer="  ")
    result = api.post("/v1/intakes", json=data).json()
    assert result.get("valid") is False
    assert set(result["errors"]) == {"offer", "contact_email", "lead_headers"}
    cli = subprocess.run([sys.executable, "scripts/validate_client.py"], input=json.dumps(data),
                         text=True, capture_output=True, check=True)
    assert json.loads(cli.stdout)["errors"] == result["errors"]

    from scripts.validate_client import validate_client

    class Offline:
        def mx(self, domain):
            return False

        def site(self, domain):
            raise TimeoutError

    unavailable = validate_client(form(), Offline())
    assert unavailable["retryable"] and set(unavailable["errors"]) == {"contact_email", "domain"}


def test_onboarding_webhook():
    from backend.app.providers import Provider

    data = dict(form(), scenario="folder_timeout")

    def ledger():
        return Provider().call("ledger", {"client_id": data["id"]}, "inspect")

    def submit(body):
        response = httpx.post("http://n8n:5678/webhook/onboarding", json=body, timeout=30)
        assert response.status_code == 200, response.text
        return response.json()

    invalid = submit(dict(data, offer=""))
    assert not invalid["valid"] and "offer" in invalid["errors"]
    assert "offer" in invalid["correction_draft"] and not ledger()["writes"]
    ready = submit(data)
    assert ready["valid"] and ready["simulated"]
    assert submit(data) == ready
    writes = ledger()["writes"]
    expected = ["drive.folder", "sheet.create", "campaign.create", "sheet.row", "inbox.send"]
    assert sorted(w["operation"] for w in writes) == sorted(expected)
    by_operation = {w["operation"]: w["result"] for w in writes}
    assert by_operation["campaign.create"]["status"] == "paused"
    assert [ready["resources"][k + "_id"] for k in (
        "folder", "sheet", "campaign", "tracker", "welcome"
    )] == [by_operation[op]["id"] for op in expected]
    runs = httpx.get(f"http://api:8000/v1/clients/{data['id']}/runs").json()
    assert [r["workflow"] for r in reversed(runs) if r["outcome"] == "success"] == [
        "onboarding." + name for name in ("folder", "sheet", "campaign", "tracker", "welcome")]
    assert [r["outcome"] for r in runs if r["workflow"] == "onboarding.folder"] == [
        "success", "retry"]
    conflict = httpx.post("http://api:8000/v1/intakes", json=dict(data, company="Changed"))
    assert conflict.status_code == 409


def test_submission_owner(api):
    from backend.app.providers import Provider

    data = form()
    original = api.post("/v1/intakes", json=data)
    assert original.status_code == 200
    other = str(uuid4())
    for key in ("id", "client_id"):
        changed = api.post("/v1/intakes", json={**data, key: other})
        assert changed.status_code == 409
    assert not Provider().call("ledger", {"client_id": other}, "inspect")["writes"]
    del data["id"]
    assert api.post("/v1/intakes", json=data).json() == original.json()


def test_transient_lookup_goes_to_review(api, monkeypatch):
    from backend.app.onboarding import lookups
    from backend.app.providers import Provider

    def timeout(domain):
        raise TimeoutError

    data = form()
    monkeypatch.setattr(lookups, "site", timeout)
    result = api.post("/v1/intakes", json=data).json()
    assert result["retryable"] and result.get("review") and "correction_draft" not in result
    assert not Provider().call("ledger", {"client_id": data["id"]}, "inspect")["writes"]
