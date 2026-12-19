from alembic import op

revision = "005_events"
down_revision = "004_approval"


def upgrade():
    op.execute("""
        ALTER TABLE enrollments ADD COLUMN recipient VARCHAR,
            ADD COLUMN followups_stopped BOOLEAN NOT NULL DEFAULT FALSE
    """)
    op.execute("""
        UPDATE enrollments e SET recipient = l.normalized_email FROM leads l
        WHERE e.client_id = l.client_id AND e.lead_id = l.id
    """)
    op.execute("""
        CREATE TABLE inbound_events (
            id UUID PRIMARY KEY, provider VARCHAR NOT NULL, provider_event_id VARCHAR NOT NULL,
            client_id UUID REFERENCES clients(id), quarantined BOOLEAN NOT NULL, payload JSON NOT NULL,
            UNIQUE (provider, provider_event_id)
        )
    """)
