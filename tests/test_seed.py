import json
from collections import Counter
from datetime import datetime
from pathlib import Path

import pytest

from demo import reset
from demo.generate import generate


def test_inputs():
    data = generate(4217)
    assert data == generate(4217) != generate(4218)
    assert len(data["rows"]) == 500 and len(data["replies"]) == 50
    for key in ("baseline", "sites", "dns"):
        expected = data[key] if key != "baseline" else {
            k: v for k, v in data.items() if k not in ("sites", "dns")
        }
        assert json.loads(Path(f"demo/fixtures/{key}.json").read_text()) == expected

    qualified = set()
    for client, totals in zip(data["clients"], [(200,9,5,162), (170,7,4,139), (130,4,3,109)], strict=True):
        rows = [row for row in data["rows"] if row["client_id"] == client["id"]]
        valid = [r for r in rows if r["email"] and r["company"]]
        unique = {r["email"].strip().lower(): r for r in valid}
        matches = {email for email, r in unique.items()
                   if r["role"] == client["target_role"] and r["country"] in client["target_countries"]
                   and client["industry"] in data["sites"][r["domain"]]}
        assert (len(rows), len(valid)-len(unique), len(rows)-len(valid), len(matches)) == totals
        qualified.update(matches)
    approved = {a["recipient"] for a in data["approvals"]}
    assert len(approved) == len(data["approvals"]) == 380
    assert approved < qualified


def test_cohorts():
    data = generate(4217)
    events = data["activities"] + data["replies"]
    assert len({e["provider_event_id"] for e in events}) == len(events)
    sent = {e["recipient"]: e for e in events if e["kind"] == "sent"}
    assert set(sent) == {a["recipient"] for a in data["approvals"]}
    bounced = {e["recipient"] for e in events if e["kind"] == "bounced"}
    weeks = [Counter() for _ in range(4)]
    for event in events:
        recipient = event["recipient"]
        start = datetime.fromisoformat(sent[recipient]["occurred_at"])
        when = datetime.fromisoformat(event["occurred_at"])
        assert start <= when and start.isocalendar().week == when.isocalendar().week
        if event["kind"] in ("opened", "reply"):
            assert recipient not in bounced
        weeks[(start.day-2)//7][event["kind"]] += 1
    assert [[w[k] for k in ("sent", "bounced", "opened", "reply")] for w in weeks] == [
        [75,2,29,8], [95,1,41,13], [110,3,46,15], [100,2,42,14]
    ]
    assert sorted(Counter(r["text"] for r in data["replies"]).values()) == [2,4,8,10,12,14]


def test_reset_refuses_before_writes(monkeypatch, tmp_path):
    samples = tmp_path / "agencyflow-samples"
    samples.mkdir()
    marker = samples / ".agencyflow-demo"
    marker.write_text("agencyflow-demo-v1")
    sample = samples / "sample.json"
    sample.write_text("safe")
    monkeypatch.setattr(reset, "SAMPLES", samples)
    monkeypatch.setenv("AGENCYFLOW_MODE", "connected")
    with pytest.raises(ValueError):
        reset.reset_demo("demo")
    monkeypatch.setenv("AGENCYFLOW_MODE", "demo")
    with pytest.raises(ValueError):
        reset.reset_demo("connected")
    (samples / "linked").symlink_to(sample)
    with pytest.raises(ValueError):
        reset.reset_demo("demo")
    assert sample.read_text() == "safe"
    (samples / "linked").unlink()

    from unittest.mock import MagicMock
    db = MagicMock(url=reset.engine.url)
    connection = db.begin.return_value.__enter__.return_value
    identity = connection.execute.return_value.scalar_one_or_none
    monkeypatch.setattr(reset, "engine", db)
    identity.return_value = "connected"
    with pytest.raises(ValueError, match="Unmarked database"):
        reset.reset_demo("demo")
    assert connection.execute.call_count == 1
    assert str(connection.execute.call_args.args[0]).strip().startswith("SELECT")
    assert sample.read_text() == "safe"
    identity.return_value = "agencyflow-demo-v1"
    reset.reset_demo("demo")
    assert not sample.exists() and marker.exists()
    assert str(connection.execute.call_args.args[0]).startswith("TRUNCATE TABLE")
