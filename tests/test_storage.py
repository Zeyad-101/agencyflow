from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

import pytest


def key():
    return {"Idempotency-Key": str(uuid4())}


def test_client_boundaries(api, clients):
    a, b = clients

    def create(client, email):
        return api.post(f"/v1/clients/{client}/leads", json={"email": email}, headers=key())

    with ThreadPoolExecutor(2) as pool:
        results = list(pool.map(lambda email: create(a, email),
                                [" Ada@example.example ", "ada@example.example"]))
    assert sorted(r.status_code for r in results) == [201, 409]
    lead = next(r.json() for r in results if r.status_code == 201)
    assert api.get(f"/v1/clients/{a}/leads").json() == [lead]
    assert api.get(f"/v1/clients/{b}/leads").json() == []
    other = f"/v1/clients/{b}/leads/{lead['id']}"
    assert api.get(other).status_code == 404
    assert api.patch(other, json={"email": "a@b.example", "version": 1}, headers=key()).status_code == 404
    assert create(b, "ada@example.example").status_code == 201


def test_replay_and_versions(api, clients):
    path = f"/v1/clients/{clients[0]}/leads"
    data = {"email": "a@b.example"}
    assert api.post(path, json=data).status_code == 422
    headers = key()
    lead = api.post(path, json=data, headers=headers).json()
    url = f"{path}/{lead['id']}"
    change = {"email": "new@b.example"}
    assert api.post(path, json=change, headers=headers).status_code == 409
    assert api.patch(url, json=change, headers=key()).status_code == 422
    change["version"] = 1
    assert api.patch(url, json=change, headers=key()).json()["version"] == 2
    assert api.patch(url, json=change, headers=key()).status_code == 409
    assert api.post(path, json=data, headers=headers).json() == lead
    assert api.get(url).json()["email"] == change["email"]


def test_upgrade_and_foreign_keys(clients):
    from alembic import command
    from alembic.config import Config
    from sqlalchemy import text
    from sqlalchemy.exc import IntegrityError
    from backend.app.db import engine, session_for
    from backend.app.models import Client

    a, b = clients
    command.upgrade(Config("database/alembic.ini"), "head")
    with session_for(a) as session:
        assert session.get(Client, a)
        assert session.get(Client, b) is None
    with engine.begin() as conn:
        campaign, lead = uuid4(), uuid4()
        conn.execute(text("INSERT INTO campaigns(id,client_id) VALUES (:id,:c)"), dict(id=campaign, c=a))
        conn.execute(text("INSERT INTO leads(id,client_id,email) VALUES (:id,:c,'x@y.example')"), dict(id=lead, c=b))
        with pytest.raises(IntegrityError, match="ForeignKeyViolation"), conn.begin_nested():
            conn.execute(text("INSERT INTO enrollments(id,client_id,campaign_id,lead_id) VALUES (:id,:c,:campaign,:lead)"),
                         dict(id=uuid4(), c=a, campaign=campaign, lead=lead))

def test_concurrent_replay(api, clients):
    path = f"/v1/clients/{clients[0]}/leads"
    headers = key()

    def submit():
        return api.post(path, json={"email": "replay@b.example"}, headers=headers)

    with ThreadPoolExecutor(2) as pool:
        first, second = [pool.submit(submit) for _ in range(2)]
    assert first.result().status_code == second.result().status_code == 201
    assert first.result().json() == second.result().json()
    assert api.get(path).json() == [first.result().json()]


def test_scope_rejects_foreign_writes(clients):
    from backend.app.db import session_for
    from backend.app.models import Lead

    a, b = clients
    with session_for(a) as session:
        session.add(Lead(client_id=b, email="wrong@b.example"))
        with pytest.raises(ValueError, match="Client mismatch"):
            session.flush()


@pytest.mark.parametrize("method", [
    "core", "connection", "bulk_insert_mappings", "bulk_update_mappings", "bulk_save_objects",
])
def test_scoped_session_blocks_unfiltered_access(clients, method):
    from sqlalchemy import select
    from backend.app.db import session_for
    from backend.app.models import Lead

    a, b = clients
    lead_id = uuid4()
    with session_for(b) as owner, owner.begin():
        owner.add(Lead(client_id=b, id=lead_id, email="private@b.example"))

    with session_for(a) as session:
        assert session.scalars(select(Lead)).all() == []
        with pytest.raises(ValueError, match="ORM"):
            if method == "core":
                session.execute(select(Lead.__table__)).all()
            elif method == "connection":
                session.connection().execute(select(Lead.__table__)).all()
            elif method == "bulk_insert_mappings":
                session.bulk_insert_mappings(Lead, [dict(client_id=b, email="extra@b.example")])
            elif method == "bulk_save_objects":
                session.bulk_save_objects([Lead(client_id=b, email="extra@b.example")])
            else:
                session.bulk_update_mappings(Lead, [
                    dict(client_id=b, id=lead_id, version=1, email="changed@b.example")
                ])
