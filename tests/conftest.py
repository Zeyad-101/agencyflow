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


@pytest.fixture
def clients(monkeypatch):
    from backend.app import db
    from uuid import uuid4
    from alembic import command
    from alembic.config import Config
    from sqlalchemy import create_engine
    from sqlalchemy.orm import Session
    from backend.app.models import Client

    schema = "test_" + uuid4().hex
    base = db.engine
    with base.begin() as conn:
        conn.exec_driver_sql(f"CREATE SCHEMA {schema}")
    isolated = create_engine(base.url, connect_args={"options": f"-csearch_path={schema}"})
    monkeypatch.setattr(db, "engine", isolated)
    try:
        command.upgrade(Config("database/alembic.ini"), "head")
        ids = uuid4(), uuid4()
        with Session(isolated) as session:
            session.add_all(Client(id=i, name=str(i)) for i in ids)
            session.commit()
        yield ids
    finally:
        isolated.dispose()
        with base.begin() as conn:
            conn.exec_driver_sql(f"DROP SCHEMA {schema} CASCADE")


@pytest.fixture
def api(clients):
    from fastapi.testclient import TestClient
    from backend.app.main import create_app

    with TestClient(create_app()) as client:
        yield client
