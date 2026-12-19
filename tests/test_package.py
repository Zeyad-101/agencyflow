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
