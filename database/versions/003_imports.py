from alembic import op

revision = "003_imports"
down_revision = "002_ai"


def upgrade():
    op.execute("ALTER TABLE leads ADD COLUMN profile JSON NOT NULL DEFAULT '{}'")
