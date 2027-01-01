"""prices changed in the admin panel, and one email to all customers"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql
revision = '0012'
down_revision = '0011'
branch_labels = None
depends_on = None

SYSTEM = "current_setting('app.scope', true) = 'system'"
TABLES = ("price_settings", "announcements", "announcement_sends")


def upgrade():
    op.create_table('price_settings',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('changes', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.CheckConstraint('id = 1'),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_table('announcements',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('subject', sa.Text(), nullable=False),
    sa.Column('message', sa.Text(), nullable=False),
    sa.Column('news', sa.Boolean(), nullable=False),
    sa.Column('paused_reason', sa.Text(), server_default='', nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.PrimaryKeyConstraint('id')
    )
    # A customer who is deleted takes their rows along, because their user is deleted.
    op.create_table('announcement_sends',
    sa.Column('id', sa.BigInteger(), sa.Identity(always=True), nullable=False),
    sa.Column('announcement_id', sa.Uuid(), nullable=False),
    sa.Column('user_id', sa.Uuid(), nullable=False),
    sa.Column('to_email', sa.Text(), nullable=False),
    sa.Column('status', sa.String(length=20), server_default='queued', nullable=False),
    sa.Column('detail', sa.Text(), server_default='', nullable=False),
    sa.Column('at', sa.DateTime(timezone=True), nullable=True),
    sa.CheckConstraint("status in ('queued','sending','accepted','failed','unknown','skipped','cancelled')"),
    sa.ForeignKeyConstraint(['announcement_id'], ['announcements.id'], ),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('announcement_id', 'user_id')
    )
    op.create_index(op.f('ix_announcement_sends_user_id'), 'announcement_sends', ['user_id'], unique=False)
    op.add_column('users', sa.Column('news', sa.Boolean(), server_default=sa.true(), nullable=False))
    for table in TABLES:
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"CREATE POLICY system_rows ON {table} USING ({SYSTEM}) WITH CHECK ({SYSTEM})")
        op.execute(f"GRANT SELECT, INSERT, UPDATE, DELETE ON {table} TO clivoy_app")


def downgrade():
    op.drop_column('users', 'news')
    for table in reversed(TABLES):
        op.drop_table(table)
