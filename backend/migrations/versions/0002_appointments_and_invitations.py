"""appointments and invitations"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql
revision = '0002'
down_revision = '0001'
branch_labels = None
depends_on = None

SYSTEM = "current_setting('app.scope', true) = 'system'"
TABLES = ["calendars", "services", "blocked_dates", "appointments", "invitations", "rsvps"]


def upgrade():
    op.execute("CREATE EXTENSION IF NOT EXISTS btree_gist")  # lets the overlap rule compare businesses
    op.create_table('blocked_dates',
    sa.Column('business_id', sa.Uuid(), nullable=False),
    sa.Column('day', sa.Date(), nullable=False),
    sa.Column('note', sa.Text(), nullable=False),
    sa.ForeignKeyConstraint(['business_id'], ['businesses.id'], ),
    sa.PrimaryKeyConstraint('business_id', 'day')
    )
    op.create_table('invitations',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('business_id', sa.Uuid(), nullable=False),
    sa.Column('title', sa.Text(), nullable=False),
    sa.Column('starts_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('place', sa.Text(), nullable=False),
    sa.Column('message', sa.Text(), nullable=False),
    sa.Column('image', sa.LargeBinary(), nullable=True),
    sa.Column('rsvp_open', sa.Boolean(), nullable=False),
    sa.Column('public_token', sa.Text(), nullable=False),
    sa.Column('taken_down_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['business_id'], ['businesses.id'], ),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('business_id', 'id'),
    sa.UniqueConstraint('public_token')
    )
    op.create_index(op.f('ix_invitations_business_id'), 'invitations', ['business_id'], unique=False)
    op.create_table('services',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('business_id', sa.Uuid(), nullable=False),
    sa.Column('name', sa.Text(), nullable=False),
    sa.Column('minutes', sa.Integer(), nullable=False),
    sa.Column('active', sa.Boolean(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint('minutes between 5 and 720'),
    sa.ForeignKeyConstraint(['business_id'], ['businesses.id'], ),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('business_id', 'id')
    )
    op.create_index(op.f('ix_services_business_id'), 'services', ['business_id'], unique=False)
    op.create_table('appointments',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('business_id', sa.Uuid(), nullable=False),
    sa.Column('service_id', sa.Uuid(), nullable=False),
    sa.Column('service_name', sa.Text(), nullable=False),
    sa.Column('starts_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('ends_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('client_name', sa.Text(), nullable=False),
    sa.Column('client_email', sa.Text(), nullable=False),
    sa.Column('client_phone', sa.Text(), nullable=False),
    sa.Column('note', sa.Text(), nullable=False),
    sa.Column('source', sa.String(length=6), nullable=False),
    sa.Column('status', sa.String(length=10), nullable=False),
    sa.Column('requested_start', sa.DateTime(timezone=True), nullable=True),
    sa.Column('sequence', sa.Integer(), nullable=False),
    sa.Column('email_problem', sa.Text(), nullable=False),
    sa.Column('public_token', sa.Text(), nullable=False),
    sa.Column('taken_down_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    postgresql.ExcludeConstraint((sa.column('business_id'), '='), (sa.text('tstzrange(starts_at, ends_at)'), '&&'), where=sa.text("status <> 'cancelled'"), using='gist', name='appointments_no_overlap'),
    sa.CheckConstraint("source in ('link','form','csv')"),
    sa.CheckConstraint("status in ('booked','confirmed','cancelled')"),
    sa.CheckConstraint('ends_at > starts_at'),
    sa.ForeignKeyConstraint(['business_id', 'service_id'], ['services.business_id', 'services.id'], ),
    sa.ForeignKeyConstraint(['business_id'], ['businesses.id'], ),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('business_id', 'id'),
    sa.UniqueConstraint('public_token')
    )
    op.create_index(op.f('ix_appointments_business_id'), 'appointments', ['business_id'], unique=False)
    op.create_table('calendars',
    sa.Column('business_id', sa.Uuid(), nullable=False),
    sa.Column('public_token', sa.Text(), nullable=False),
    sa.Column('enabled', sa.Boolean(), nullable=False),
    sa.Column('timezone', sa.Text(), nullable=False),
    sa.Column('smtp_account_id', sa.Uuid(), nullable=True),
    sa.Column('hours', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('taken_down_at', sa.DateTime(timezone=True), nullable=True),
    sa.ForeignKeyConstraint(['business_id', 'smtp_account_id'], ['smtp_accounts.business_id', 'smtp_accounts.id'], ),
    sa.ForeignKeyConstraint(['business_id'], ['businesses.id'], ),
    sa.PrimaryKeyConstraint('business_id'),
    sa.UniqueConstraint('public_token')
    )
    op.create_table('rsvps',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('business_id', sa.Uuid(), nullable=False),
    sa.Column('invitation_id', sa.Uuid(), nullable=False),
    sa.Column('name', sa.Text(), nullable=False),
    sa.Column('contact', sa.Text(), nullable=False),
    sa.Column('answer', sa.String(length=5), nullable=False),
    sa.Column('guests', sa.Integer(), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint("answer in ('yes','no','maybe')"),
    sa.CheckConstraint('guests between 0 and 50'),
    sa.ForeignKeyConstraint(['business_id', 'invitation_id'], ['invitations.business_id', 'invitations.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['business_id'], ['businesses.id'], ),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('invitation_id', 'contact')
    )
    op.create_index(op.f('ix_rsvps_business_id'), 'rsvps', ['business_id'], unique=False)
    op.add_column('abuse_reports', sa.Column('target_kind', sa.String(length=12), nullable=False, server_default=''))
    op.add_column('abuse_reports', sa.Column('target_id', sa.Uuid(), nullable=True))
    op.execute("UPDATE abuse_reports SET target_kind = 'invoice', target_id = invoice_id WHERE invoice_id IS NOT NULL")
    op.drop_constraint(op.f('abuse_reports_invoice_id_fkey'), 'abuse_reports', type_='foreignkey')
    op.drop_column('abuse_reports', 'invoice_id')
    op.add_column('sends', sa.Column('kind', sa.String(length=12), nullable=False, server_default='invoice'))
    op.add_column('sends', sa.Column('appointment_id', sa.Uuid(), nullable=True))
    op.add_column('sends', sa.Column('invitation_id', sa.Uuid(), nullable=True))
    op.alter_column('sends', 'invoice_id',
               existing_type=sa.UUID(),
               nullable=True)
    op.alter_column('sends', 'file_id',
               existing_type=sa.UUID(),
               nullable=True)
    op.create_index('sends_one_invitation', 'sends', ['invitation_id', 'to_email'], unique=True, postgresql_where=sa.text("status in ('queued','sending','unknown','accepted')"))
    op.create_index('sends_one_reminder', 'sends', ['appointment_id'], unique=True, postgresql_where=sa.text("kind = 'reminder' and status <> 'cancelled'"))
    op.create_foreign_key(None, 'sends', 'appointments', ['business_id', 'appointment_id'], ['business_id', 'id'])
    op.create_foreign_key(None, 'sends', 'invitations', ['business_id', 'invitation_id'], ['business_id', 'id'])
    op.alter_column("abuse_reports", "target_kind", server_default=None)
    op.alter_column("sends", "kind", server_default=None)
    op.drop_constraint("sends_status_check", "sends", type_="check")
    op.create_check_constraint("sends_status", "sends",
                               "status in ('queued','sending','accepted','failed','unknown','cancelled')")
    op.create_check_constraint("sends_kind", "sends",
                               "kind in ('invoice','booking','change','cancel','reminder','kept','invitation')")
    op.create_check_constraint("sends_subject", "sends",
                               "num_nonnulls(invoice_id, appointment_id, invitation_id) = 1 "
                               "AND (invoice_id IS NULL) = (file_id IS NULL)")
    for table in TABLES:
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        rule = f"business_id = nullif(current_setting('app.business_id', true), '')::uuid OR {SYSTEM}"
        op.execute(f"CREATE POLICY own_rows ON {table} USING ({rule}) WITH CHECK ({rule})")
        op.execute(f"GRANT SELECT, INSERT, UPDATE, DELETE ON {table} TO dakflow_app")


def downgrade():
    raise NotImplementedError("Restore a backup instead: going back would delete appointments and invitations.")
