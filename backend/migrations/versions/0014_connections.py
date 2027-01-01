"""Google, Microsoft and Zoom accounts that a business connects"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql
revision = '0014'
down_revision = '0013'
branch_labels = None
depends_on = None

J = postgresql.JSONB


def upgrade():
    op.create_table('connections',
    sa.Column('business_id', sa.Uuid(), nullable=False),
    sa.Column('provider', sa.String(length=9), nullable=False),
    sa.Column('account', sa.Text(), nullable=False),
    sa.Column('refresh_enc', sa.Text(), nullable=False),
    sa.Column('access_enc', sa.Text(), nullable=False),
    sa.Column('expires_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('use_busy', sa.Boolean(), nullable=False),
    sa.Column('add_events', sa.Boolean(), nullable=False),
    sa.Column('busy', J, nullable=False),
    sa.Column('busy_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('problem', sa.Text(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint("provider in ('google','microsoft','zoom')"),
    sa.ForeignKeyConstraint(['business_id'], ['businesses.id'], ),
    sa.PrimaryKeyConstraint('business_id', 'provider')
    )
    op.execute("ALTER TABLE connections ENABLE ROW LEVEL SECURITY")
    rule = "business_id = nullif(current_setting('app.business_id', true), '')::uuid OR current_setting('app.scope', true) = 'system'"
    op.execute(f"CREATE POLICY own_rows ON connections USING ({rule}) WITH CHECK ({rule})")
    op.execute("GRANT SELECT, INSERT, UPDATE, DELETE ON connections TO clivoy_app")
    op.add_column('appointments', sa.Column('outside', J, nullable=False, server_default='{}'))
    op.add_column('appointments', sa.Column('sync_at', sa.DateTime(timezone=True), nullable=True))
    op.add_column('appointments', sa.Column('sync_tries', sa.Integer(), nullable=False, server_default='0'))
    op.add_column('appointments', sa.Column('sync_problem', sa.Text(), nullable=False, server_default=''))
    for name in ('outside', 'sync_tries', 'sync_problem'):
        op.alter_column('appointments', name, server_default=None)
    op.create_index('appointments_to_sync', 'appointments', ['sync_at'], postgresql_where=sa.text('sync_at is not null'))


def downgrade():
    op.drop_index('appointments_to_sync', table_name='appointments')
    for name in ('sync_problem', 'sync_tries', 'sync_at', 'outside'):
        op.drop_column('appointments', name)
    op.drop_table('connections')
