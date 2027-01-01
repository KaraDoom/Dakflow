"""one email to many people at once"""
from alembic import op
import sqlalchemy as sa
revision = '0010'
down_revision = '0009'
branch_labels = None
depends_on = None

SYSTEM = "current_setting('app.scope', true) = 'system'"
# The same as in 0009. "mailings" comes in after "sends", which point to it.
ERASED = ("rsvps", "ledger", "sends", "batches", "allowances", "subscriptions", "invoice_files", "invoice_items", "invoices",
          "appointments", "blocked_dates", "calendars", "services", "invitations", "proposal_pages", "proposal_versions",
          "proposals", "tax_counters", "request_keys", "suppressions", "smtp_accounts", "applications", "activity", "users")

KINDS = "'invoice','booking','change','cancel','reminder','kept','invitation','proposal'"


def erase_function(tables):
    deletes = "\n".join(f"            DELETE FROM {table} WHERE business_id = target;" for table in tables)
    op.execute(f"""
        CREATE OR REPLACE FUNCTION erase_business(target uuid) RETURNS void LANGUAGE plpgsql SECURITY DEFINER
        SET search_path = public, pg_temp AS $$
        BEGIN
            IF current_setting('app.scope', true) IS DISTINCT FROM 'system' THEN
                RAISE EXCEPTION 'only the admin can delete a customer';
            END IF;
            PERFORM set_config('app.erasing', target::text, true);
            DELETE FROM sessions WHERE user_id IN (SELECT id FROM users WHERE business_id = target);
            DELETE FROM auth_tokens WHERE user_id IN (SELECT id FROM users WHERE business_id = target);
            UPDATE abuse_reports SET target_id = NULL WHERE business_id = target;
{deletes}
            PERFORM set_config('app.erasing', '', true);
            UPDATE businesses SET status = 'deleted', contact_name = '', email = '', phone = '', address = '', upi_id = '',
                payment_link = '', logo = NULL, default_tax = 'tax', gstin = '', state_code = '', tax_number = '',
                features_off = '[]' WHERE id = target;
        END $$
    """)


def rules(kinds, subjects):
    op.drop_constraint("sends_kind", "sends", type_="check")
    op.create_check_constraint("sends_kind", "sends", f"kind in ({kinds})")
    op.drop_constraint("sends_subject", "sends", type_="check")
    op.create_check_constraint("sends_subject", "sends", f"num_nonnulls({subjects}) = 1 AND (invoice_id IS NULL) = (file_id IS NULL)")


def upgrade():
    op.create_table('mailings',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('business_id', sa.Uuid(), nullable=False),
    sa.Column('subject', sa.Text(), nullable=False),
    sa.Column('body', sa.Text(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['business_id'], ['businesses.id'], ),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('business_id', 'id')
    )
    op.create_index(op.f('ix_mailings_business_id'), 'mailings', ['business_id'], unique=False)
    op.execute("ALTER TABLE mailings ENABLE ROW LEVEL SECURITY")
    rule = f"business_id = nullif(current_setting('app.business_id', true), '')::uuid OR {SYSTEM}"
    op.execute(f"CREATE POLICY own_rows ON mailings USING ({rule}) WITH CHECK ({rule})")
    op.execute("GRANT SELECT, INSERT, UPDATE, DELETE ON mailings TO clivoy_app")
    op.add_column('sends', sa.Column('mailing_id', sa.Uuid(), nullable=True))
    op.create_foreign_key('sends_business_id_mailing_id_fkey', 'sends', 'mailings', ['business_id', 'mailing_id'], ['business_id', 'id'])
    op.create_index('sends_one_mailing', 'sends', ['mailing_id', 'to_email'], unique=True,
                    postgresql_where=sa.text("status in ('queued','sending','unknown','accepted')"))
    rules(KINDS + ",'mailing'", "invoice_id, appointment_id, invitation_id, proposal_version_id, mailing_id")
    at = ERASED.index("sends") + 1
    erase_function(ERASED[:at] + ("mailings",) + ERASED[at:])


def downgrade():
    op.execute("ALTER TABLE ledger DISABLE TRIGGER no_change")
    op.execute("DELETE FROM ledger WHERE send_id IN (SELECT id FROM sends WHERE mailing_id IS NOT NULL)")
    op.execute("ALTER TABLE ledger ENABLE TRIGGER no_change")
    op.execute("DELETE FROM sends WHERE mailing_id IS NOT NULL")
    erase_function(ERASED)
    op.drop_index('sends_one_mailing', table_name='sends')
    rules(KINDS, "invoice_id, appointment_id, invitation_id, proposal_version_id")
    op.drop_constraint('sends_business_id_mailing_id_fkey', 'sends', type_='foreignkey')
    op.drop_column('sends', 'mailing_id')
    op.drop_table('mailings')
