from alembic import op

revision = "004_approval"
down_revision = "003_imports"


def upgrade():
    op.execute("ALTER TABLE drafts ADD COLUMN lead_version INTEGER NOT NULL DEFAULT 0")
    op.execute("""
        ALTER TABLE approvals
            ADD COLUMN campaign_id UUID,
            ADD COLUMN actor VARCHAR NOT NULL DEFAULT 'unknown',
            ADD COLUMN source VARCHAR NOT NULL DEFAULT 'legacy',
            ADD COLUMN approved_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
            ADD UNIQUE (client_id, draft_id, draft_version),
            ADD FOREIGN KEY (client_id, campaign_id) REFERENCES campaigns(client_id, id)
    """)
    op.execute("""
        UPDATE approvals a SET campaign_id = d.campaign_id FROM drafts d
        WHERE d.client_id = a.client_id AND d.id = a.draft_id
    """)
    op.execute("ALTER TABLE approvals ALTER COLUMN campaign_id SET NOT NULL")
