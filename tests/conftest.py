import json
import os

import pytest


class Stack:
    def __init__(self):
        snapshot = json.loads(os.getenv("STACK_INSPECTION", "{}"))
        self.health = snapshot.get("health", {})
        self.public_hosts = set(snapshot.get("hosts", []))
        self.external_routes = snapshot.get("external_routes", [])

    def ready(self, *services):
        return all(self.health.get(name) == "healthy" for name in services)


@pytest.fixture
def stack():
    return Stack()
