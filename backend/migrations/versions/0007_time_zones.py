"""one time zone for each business, and the zone each invitation was made in"""
from alembic import op
import sqlalchemy as sa
revision = '0007'
down_revision = '0006'
branch_labels = None
depends_on = None


def upgrade():
    # Everyone has India time, except a business that already chose another zone for its appointments.
    op.add_column('businesses', sa.Column('timezone', sa.Text(), nullable=False, server_default='Asia/Kolkata'))
    op.execute("UPDATE businesses b SET timezone = c.timezone FROM calendars c WHERE c.business_id = b.id")
    op.drop_column('calendars', 'timezone')
    # All invitations until now were written in India time.
    op.add_column('invitations', sa.Column('timezone', sa.Text(), nullable=False, server_default='Asia/Kolkata'))


def downgrade():
    op.add_column('calendars', sa.Column('timezone', sa.Text(), nullable=False, server_default='Asia/Kolkata'))
    op.execute("UPDATE calendars c SET timezone = b.timezone FROM businesses b WHERE c.business_id = b.id")
    op.drop_column('invitations', 'timezone')
    op.drop_column('businesses', 'timezone')
