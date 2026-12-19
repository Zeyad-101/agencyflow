def test_stack(stack):
    assert stack.ready("db", "n8n", "mail", "runner", "proxy")
    assert stack.public_hosts == {"127.0.0.1"} and stack.external_routes == []
