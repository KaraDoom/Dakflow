"""an invitation or a bulk email that bounced can be sent to the same address again"""
from alembic import op
import sqlalchemy as sa
revision = '0011'
down_revision = '0010'
branch_labels = None
depends_on = None

OPEN = "status in ('queued','sending','unknown','accepted')"


def _indexes(where):
    for name, column in (("sends_one_invitation", "invitation_id"), ("sends_one_mailing", "mailing_id")):
        op.drop_index(name, table_name='sends')
        op.create_index(name, 'sends', [column, 'to_email'], unique=True, postgresql_where=sa.text(where))


def upgrade():
    _indexes(OPEN + " and bounced_at is null")


def downgrade():
    _indexes(OPEN)
