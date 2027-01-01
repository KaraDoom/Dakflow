"""gaps between emails, sender checks and a daily limit that grows"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql
revision = '0004'
down_revision = '0003'
branch_labels = None
depends_on = None

TS = sa.DateTime(timezone=True)


def upgrade():
    # Empty means automatic. 50 was the standard number, so nobody had chosen it.
    op.alter_column('businesses', 'daily_limit', nullable=True)
    op.execute("UPDATE businesses SET daily_limit = NULL WHERE daily_limit = 50")
    for column in (
        sa.Column('last_send_at', TS), sa.Column('next_send_at', TS), sa.Column('check_sent_at', TS),
        sa.Column('check_waiting', sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column('check_problem', sa.Text(), nullable=False, server_default=''),
        sa.Column('dns_fixes', postgresql.JSONB(), nullable=False, server_default='[]'),
        sa.Column('warm_step', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('warm_since', TS, nullable=False, server_default=sa.func.now()),
        sa.Column('imap_since', TS),
    ):
        op.add_column('smtp_accounts', column)
    # Old results came from DNS alone, so every address is checked again.
    op.execute("UPDATE smtp_accounts SET spf = 'unchecked', dkim = 'unchecked', dmarc = 'unchecked'")
    op.execute("UPDATE smtp_accounts SET imap_since = now() WHERE imap_uidvalidity <> 0")


def downgrade():
    for name in ('last_send_at', 'next_send_at', 'check_sent_at', 'check_waiting', 'check_problem', 'dns_fixes',
                 'warm_step', 'warm_since', 'imap_since'):
        op.drop_column('smtp_accounts', name)
    op.execute("UPDATE businesses SET daily_limit = 50 WHERE daily_limit IS NULL")
    op.alter_column('businesses', 'daily_limit', nullable=False)
