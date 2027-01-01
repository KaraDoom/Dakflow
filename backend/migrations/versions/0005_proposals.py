"""proposals"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql
revision = '0005'
down_revision = '0003'
branch_labels = None
depends_on = None

SYSTEM = "current_setting('app.scope', true) = 'system'"
TABLES = ["proposals", "proposal_versions", "proposal_pages"]


def upgrade():
    op.create_table('proposals',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('business_id', sa.Uuid(), nullable=False),
    sa.Column('source', sa.String(length=4), nullable=False),
    sa.Column('invoice_problem', sa.Text(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint("source in ('form','pdf')"),
    sa.ForeignKeyConstraint(['business_id'], ['businesses.id'], ),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('business_id', 'id')
    )
    op.create_index(op.f('ix_proposals_business_id'), 'proposals', ['business_id'], unique=False)
    op.create_table('proposal_versions',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('business_id', sa.Uuid(), nullable=False),
    sa.Column('proposal_id', sa.Uuid(), nullable=False),
    sa.Column('number', sa.Integer(), nullable=False),
    sa.Column('status', sa.String(length=8), nullable=False),
    sa.Column('title', sa.Text(), nullable=False),
    sa.Column('client_name', sa.Text(), nullable=False),
    sa.Column('client_email', sa.Text(), nullable=False),
    sa.Column('total', sa.Numeric(precision=14, scale=2), nullable=False),
    sa.Column('currency', sa.String(length=3), nullable=False),
    sa.Column('expires_on', sa.Date(), nullable=False),
    sa.Column('expires_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('content', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('snapshot', postgresql.JSONB(astext_type=sa.Text()), nullable=True),
    sa.Column('pdf', sa.LargeBinary(), nullable=True),
    sa.Column('sha256', sa.Text(), nullable=False),
    sa.Column('answered_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('answer_name', sa.Text(), nullable=False),
    sa.Column('answer_reason', sa.Text(), nullable=False),
    sa.Column('public_token', sa.Text(), nullable=False),
    sa.Column('taken_down_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint("(status in ('accepted','declined')) = (answered_at IS NOT NULL)", name='proposal_versions_answer'),
    sa.CheckConstraint("status = 'draft' OR (snapshot IS NOT NULL AND pdf IS NOT NULL AND expires_at IS NOT NULL)", name='proposal_versions_copy'),
    sa.CheckConstraint("status in ('draft','sent','accepted','declined')", name='proposal_versions_status'),
    sa.CheckConstraint('total >= 0'),
    sa.ForeignKeyConstraint(['business_id', 'proposal_id'], ['proposals.business_id', 'proposals.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['business_id'], ['businesses.id'], ),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('business_id', 'id'),
    sa.UniqueConstraint('proposal_id', 'number'),
    sa.UniqueConstraint('public_token')
    )
    op.create_index(op.f('ix_proposal_versions_business_id'), 'proposal_versions', ['business_id'], unique=False)
    op.create_index('proposal_versions_one_accepted', 'proposal_versions', ['proposal_id'], unique=True, postgresql_where=sa.text("status = 'accepted'"))
    op.create_table('proposal_pages',
    sa.Column('version_id', sa.Uuid(), nullable=False),
    sa.Column('number', sa.Integer(), autoincrement=False, nullable=False),
    sa.Column('business_id', sa.Uuid(), nullable=False),
    sa.Column('width', sa.Integer(), nullable=False),
    sa.Column('height', sa.Integer(), nullable=False),
    sa.Column('image', sa.LargeBinary(), nullable=False),
    sa.ForeignKeyConstraint(['business_id', 'version_id'], ['proposal_versions.business_id', 'proposal_versions.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['business_id'], ['businesses.id'], ),
    sa.PrimaryKeyConstraint('version_id', 'number')
    )
    op.create_index(op.f('ix_proposal_pages_business_id'), 'proposal_pages', ['business_id'], unique=False)
    op.add_column('appointments', sa.Column('proposal_id', sa.Uuid(), nullable=True))
    op.create_index('appointments_proposal', 'appointments', ['proposal_id'], unique=False)
    op.create_foreign_key(None, 'appointments', 'proposals', ['business_id', 'proposal_id'], ['business_id', 'id'])
    op.add_column('invoices', sa.Column('proposal_id', sa.Uuid(), nullable=True))
    op.add_column('invoices', sa.Column('check_tax', sa.Boolean(), nullable=False, server_default=sa.false()))
    op.create_unique_constraint('invoices_one_per_proposal', 'invoices', ['proposal_id'])
    op.create_foreign_key(None, 'invoices', 'proposals', ['business_id', 'proposal_id'], ['business_id', 'id'])
    op.add_column('sends', sa.Column('proposal_version_id', sa.Uuid(), nullable=True))
    op.add_column('sends', sa.Column('message', sa.Text(), nullable=False, server_default=''))
    op.add_column('sends', sa.Column('attach_pdf', sa.Boolean(), nullable=False, server_default=sa.false()))
    op.create_index('sends_one_open_proposal', 'sends', ['proposal_version_id'], unique=True, postgresql_where=sa.text("status in ('queued','sending','unknown')"))
    op.create_foreign_key(None, 'sends', 'proposal_versions', ['business_id', 'proposal_version_id'], ['business_id', 'id'])
    for table, column in (("invoices", "check_tax"), ("sends", "message"), ("sends", "attach_pdf")):
        op.alter_column(table, column, server_default=None)  # only for the rows that were there
    op.drop_constraint("sends_kind", "sends", type_="check")
    op.create_check_constraint("sends_kind", "sends",
                               "kind in ('invoice','booking','change','cancel','reminder','kept','invitation','proposal')")
    op.drop_constraint("sends_subject", "sends", type_="check")
    op.create_check_constraint("sends_subject", "sends",
                               "num_nonnulls(invoice_id, appointment_id, invitation_id, proposal_version_id) = 1 "
                               "AND (invoice_id IS NULL) = (file_id IS NULL)")
    for table in TABLES:
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        rule = f"business_id = nullif(current_setting('app.business_id', true), '')::uuid OR {SYSTEM}"
        op.execute(f"CREATE POLICY own_rows ON {table} USING ({rule}) WITH CHECK ({rule})")
        op.execute(f"GRANT SELECT, INSERT, UPDATE, DELETE ON {table} TO dakflow_app")


def downgrade():
    raise NotImplementedError("Restore a backup instead: going back would delete proposals and the answers of clients.")
