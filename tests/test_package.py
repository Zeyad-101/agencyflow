from pathlib import Path


def test_reject_unsafe_export_and_private_brief():
    from scripts.audit_release import unsafe
    assert unsafe("workflows/n8n/01-onboarding.json", b'{"pin' + b'Data":{"demo":[1]}}')
    assert unsafe("private-brief.md", b"internal")
    assert unsafe("readme.md", b"owner@" + b"personal.org")
    assert unsafe("demo.json", b'{"access_' + b'tok' + b'en":"sample"}')


def test_portfolio():
    from scripts.audit_release import review
    assert review(Path.cwd()) == []


def test_external_ids_and_plain_environment_secrets():
    import json
    from scripts.audit_release import unsafe
    assert unsafe("unsafe.json", json.dumps(dict(providerId="live-account-12")).encode())
    assert unsafe("config.txt", b"OPENAI_API_KEY" + b"=actual_secret")
    assert unsafe("notes.md", b"confidential " + b"employer brief")


def test_provider_ids_only_allow_known_fixture_values():
    import json
    from scripts.audit_release import unsafe
    fixture = "demo/fixtures/baseline.json"
    for field in ("campaign_id", "folder_id", "spreadsheet_id", "campaignId", "folderId", "spreadsheetId"):
        assert unsafe(fixture, json.dumps({field: "external-id-123"}).encode())
    campaign = json.dumps(dict(campaign_id="74b79178-7f91-5342-b06c-97418c1c0902")).encode()
    assert not unsafe(fixture, campaign)
    assert unsafe("external.json", campaign)
    assert unsafe(fixture, json.dumps(dict(campaign_id="74b79178-7f91-5342-b06c-97418c1c0903")).encode())


def test_github_commit_privacy():
    from scripts.audit_release import unsafe
    masked = b"<123+demo-user@" + b"users.noreply.github.com>"
    assert not unsafe("history", masked)
    assert unsafe("README.md", masked)
    assert unsafe("history", b"<123+demo-user@" + b"personal.org>")
