from alembic import op

revision = "001_core"
down_revision = None


def upgrade():
    op.execute("""
        CREATE TABLE clients (
            id UUID NOT NULL,
            name VARCHAR NOT NULL,
            PRIMARY KEY (id)
        )
    """)
    op.execute("""
        CREATE TABLE suppressions (
            address_hash VARCHAR NOT NULL,
            PRIMARY KEY (address_hash)
        )
    """)
    op.execute("""
        CREATE TABLE campaigns (
            provider_id VARCHAR,
            paused BOOLEAN DEFAULT true NOT NULL,
            client_id UUID NOT NULL,
            id UUID NOT NULL,
            PRIMARY KEY (client_id, id),
            FOREIGN KEY(client_id) REFERENCES clients (id)
        )
    """)
    op.execute("""
        CREATE TABLE imports (
            source VARCHAR NOT NULL,
            client_id UUID NOT NULL,
            id UUID NOT NULL,
            PRIMARY KEY (client_id, id),
            FOREIGN KEY(client_id) REFERENCES clients (id)
        )
    """)
    op.execute("""
        CREATE TABLE operations (
            key VARCHAR NOT NULL,
            request JSON NOT NULL,
            response JSON,
            client_id UUID NOT NULL,
            id UUID NOT NULL,
            PRIMARY KEY (client_id, id),
            UNIQUE (client_id, key),
            FOREIGN KEY(client_id) REFERENCES clients (id)
        )
    """)
    op.execute("""
        CREATE TABLE workspaces (
            resources JSON NOT NULL,
            client_id UUID NOT NULL,
            id UUID NOT NULL,
            PRIMARY KEY (client_id, id),
            UNIQUE (client_id),
            FOREIGN KEY(client_id) REFERENCES clients (id)
        )
    """)
    op.execute("""
        CREATE TABLE leads (
            import_id UUID,
            email VARCHAR NOT NULL,
            normalized_email VARCHAR GENERATED ALWAYS AS (lower(btrim(email))) STORED NOT NULL,
            version INTEGER DEFAULT '1' NOT NULL,
            client_id UUID NOT NULL,
            id UUID NOT NULL,
            PRIMARY KEY (client_id, id),
            FOREIGN KEY(client_id, import_id) REFERENCES imports (client_id, id),
            UNIQUE (client_id, normalized_email),
            FOREIGN KEY(client_id) REFERENCES clients (id)
        )
    """)
    op.execute("""
        CREATE TABLE reports (
            campaign_id UUID NOT NULL,
            week_start DATE NOT NULL,
            version INTEGER NOT NULL,
            metrics JSON NOT NULL,
            client_id UUID NOT NULL,
            id UUID NOT NULL,
            PRIMARY KEY (client_id, id),
            FOREIGN KEY(client_id, campaign_id) REFERENCES campaigns (client_id, id),
            UNIQUE (client_id, campaign_id, week_start, version),
            FOREIGN KEY(client_id) REFERENCES clients (id)
        )
    """)
    op.execute("""
        CREATE TABLE runs (
            operation_id UUID NOT NULL,
            workflow VARCHAR NOT NULL,
            attempt INTEGER NOT NULL,
            started_at TIMESTAMP WITH TIME ZONE NOT NULL,
            finished_at TIMESTAMP WITH TIME ZONE,
            outcome VARCHAR,
            failure_reason VARCHAR,
            client_id UUID NOT NULL,
            id UUID NOT NULL,
            PRIMARY KEY (client_id, id),
            FOREIGN KEY(client_id, operation_id) REFERENCES operations (client_id, id),
            FOREIGN KEY(client_id) REFERENCES clients (id)
        )
    """)
    op.execute("""
        CREATE TABLE drafts (
            campaign_id UUID NOT NULL,
            lead_id UUID NOT NULL,
            version INTEGER NOT NULL,
            content VARCHAR NOT NULL,
            client_id UUID NOT NULL,
            id UUID NOT NULL,
            PRIMARY KEY (client_id, id),
            FOREIGN KEY(client_id, campaign_id) REFERENCES campaigns (client_id, id),
            FOREIGN KEY(client_id, lead_id) REFERENCES leads (client_id, id),
            FOREIGN KEY(client_id) REFERENCES clients (id)
        )
    """)
    op.execute("""
        CREATE TABLE enrollments (
            campaign_id UUID NOT NULL,
            lead_id UUID NOT NULL,
            provider_id VARCHAR,
            enrolled_at TIMESTAMP WITH TIME ZONE,
            client_id UUID NOT NULL,
            id UUID NOT NULL,
            PRIMARY KEY (client_id, id),
            FOREIGN KEY(client_id, campaign_id) REFERENCES campaigns (client_id, id),
            FOREIGN KEY(client_id, lead_id) REFERENCES leads (client_id, id),
            UNIQUE (client_id, campaign_id, lead_id),
            FOREIGN KEY(client_id) REFERENCES clients (id)
        )
    """)
    op.execute("""
        CREATE TABLE activities (
            enrollment_id UUID NOT NULL,
            provider_event_id VARCHAR NOT NULL,
            kind VARCHAR NOT NULL,
            occurred_at TIMESTAMP WITH TIME ZONE NOT NULL,
            client_id UUID NOT NULL,
            id UUID NOT NULL,
            PRIMARY KEY (client_id, id),
            FOREIGN KEY(client_id, enrollment_id) REFERENCES enrollments (client_id, id),
            UNIQUE (provider_event_id),
            FOREIGN KEY(client_id) REFERENCES clients (id)
        )
    """)
    op.execute("""
        CREATE TABLE approvals (
            draft_id UUID NOT NULL,
            draft_version INTEGER NOT NULL,
            recipient VARCHAR NOT NULL,
            client_id UUID NOT NULL,
            id UUID NOT NULL,
            PRIMARY KEY (client_id, id),
            FOREIGN KEY(client_id, draft_id) REFERENCES drafts (client_id, id),
            FOREIGN KEY(client_id) REFERENCES clients (id)
        )
    """)


def downgrade():
    op.drop_table("approvals")
    op.drop_table("activities")
    op.drop_table("enrollments")
    op.drop_table("drafts")
    op.drop_table("runs")
    op.drop_table("reports")
    op.drop_table("leads")
    op.drop_table("workspaces")
    op.drop_table("operations")
    op.drop_table("imports")
    op.drop_table("campaigns")
    op.drop_table("suppressions")
    op.drop_table("clients")
