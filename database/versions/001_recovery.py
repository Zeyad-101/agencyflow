from alembic import op

revision = "001_recovery"
down_revision = "001_core"


def upgrade():
    op.execute("""
        CREATE TABLE workflow_incidents (
            execution_id VARCHAR PRIMARY KEY,
            workflow VARCHAR NOT NULL,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            outcome VARCHAR NOT NULL DEFAULT 'review'
        )
    """)
