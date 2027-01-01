"""services the admin sets up in the admin panel, and features that can be turned off for one business"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql
revision = '0008'
down_revision = '0007'
branch_labels = None
depends_on = None

SYSTEM = "current_setting('app.scope', true) = 'system'"


def upgrade():
    op.add_column('businesses', sa.Column('features_off', postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default='[]'))
    op.create_table('service_settings',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('values_enc', sa.Text(), nullable=False, server_default=''),
    sa.Column('mail_problem', sa.Text(), nullable=False, server_default=''),
    sa.Column('mail_problem_at', sa.DateTime(timezone=True), nullable=True),
    sa.CheckConstraint('id = 1'),
    sa.PrimaryKeyConstraint('id')
    )
    op.execute("ALTER TABLE service_settings ENABLE ROW LEVEL SECURITY")
    op.execute(f"CREATE POLICY system_rows ON service_settings USING ({SYSTEM}) WITH CHECK ({SYSTEM})")
    op.execute("GRANT SELECT, INSERT, UPDATE, DELETE ON service_settings TO clivoy_app")


def downgrade():
    op.drop_table('service_settings')
    op.drop_column('businesses', 'features_off')
