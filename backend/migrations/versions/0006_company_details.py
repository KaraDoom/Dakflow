"""company details changed in the admin panel"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql
revision = '0006'
down_revision = '0005'
branch_labels = None
depends_on = None

SYSTEM = "current_setting('app.scope', true) = 'system'"


def upgrade():
    op.create_table('company_details',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('details', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.CheckConstraint('id = 1'),
    sa.PrimaryKeyConstraint('id')
    )
    op.execute("ALTER TABLE company_details ENABLE ROW LEVEL SECURITY")
    op.execute(f"CREATE POLICY system_rows ON company_details USING ({SYSTEM}) WITH CHECK ({SYSTEM})")
    op.execute("GRANT SELECT, INSERT, UPDATE, DELETE ON company_details TO clivoy_app")
    op.execute("INSERT INTO company_details (id, details) VALUES (1, '{}')")


def downgrade():
    op.drop_table('company_details')
