from alembic import op

revision = "001_budget"
down_revision = "001_recovery"


def upgrade():
    op.execute("ALTER TABLE runs ADD COLUMN next_retry_at TIMESTAMPTZ")
