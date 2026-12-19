from alembic import op

revision = "002_ai"
down_revision = "001_budget"


def upgrade():
    op.execute("""
        CREATE TABLE ai_usage (
            client_id UUID REFERENCES clients(id),
            id UUID,
            task TEXT NOT NULL,
            model TEXT NOT NULL,
            cache_key TEXT NOT NULL,
            month DATE NOT NULL,
            cost NUMERIC NOT NULL CHECK (cost >= 0),
            input_tokens INTEGER,
            output_tokens INTEGER,
            response JSON,
            PRIMARY KEY (client_id, id)
        )
    """)
    op.create_index("ai_lookup", "ai_usage", ["client_id", "cache_key"])
    op.create_index("ai_month", "ai_usage", ["client_id", "month"])
