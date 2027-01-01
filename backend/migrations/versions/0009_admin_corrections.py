"""the admin can undo a payment and delete a customer with their data"""
from alembic import op
import sqlalchemy as sa
revision = '0009'
down_revision = '0008'
branch_labels = None
depends_on = None

# In this order, because of the references between them. Rows that hang on these ones go with them.
# The payments and the name of the business stay: the law can require the accounts.
ERASED = ("rsvps", "ledger", "sends", "batches", "allowances", "subscriptions", "invoice_files", "invoice_items", "invoices",
          "appointments", "blocked_dates", "calendars", "services", "invitations", "proposal_pages", "proposal_versions",
          "proposals", "tax_counters", "request_keys", "suppressions", "smtp_accounts", "applications", "activity", "users")


def upgrade():
    op.add_column('payments', sa.Column('undone_at', sa.DateTime(timezone=True), nullable=True))
    # A payment can be marked as undone, once. Everything else in it stays as it was recorded.
    op.execute("""
        CREATE FUNCTION only_undo() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            IF current_setting('app.scope', true) IS DISTINCT FROM 'system' OR OLD.undone_at IS NOT NULL OR NEW.undone_at IS NULL
               OR to_jsonb(NEW) - 'undone_at' <> to_jsonb(OLD) - 'undone_at' THEN
                RAISE EXCEPTION 'payments rows cannot be changed';
            END IF;
            RETURN NEW;
        END $$
    """)
    op.execute("DROP TRIGGER no_change ON payments")
    op.execute("CREATE TRIGGER no_change BEFORE DELETE ON payments FOR EACH ROW EXECUTE FUNCTION forbid_change()")
    op.execute("CREATE TRIGGER only_undo BEFORE UPDATE ON payments FOR EACH ROW EXECUTE FUNCTION only_undo()")
    op.execute("GRANT UPDATE (undone_at) ON payments TO clivoy_app")

    op.execute("ALTER TABLE businesses DROP CONSTRAINT businesses_status_check")
    op.execute("ALTER TABLE businesses ADD CONSTRAINT businesses_status_check CHECK (status in ('active','suspended','deleted'))")
    # The app itself may not delete from the ledger and the log. It may only call this function, and only as the admin.
    op.execute("""
        CREATE OR REPLACE FUNCTION forbid_change() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            IF TG_OP = 'DELETE' AND TG_TABLE_NAME IN ('ledger', 'activity') AND current_user <> 'clivoy_app'
               AND current_setting('app.erasing', true) = to_jsonb(OLD)->>'business_id' THEN
                RETURN OLD;
            END IF;
            RAISE EXCEPTION '% rows cannot be changed', TG_TABLE_NAME;
        END $$
    """)
    deletes = "\n".join(f"            DELETE FROM {table} WHERE business_id = target;" for table in ERASED)
    op.execute(f"""
        CREATE FUNCTION erase_business(target uuid) RETURNS void LANGUAGE plpgsql SECURITY DEFINER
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
    op.execute("REVOKE ALL ON FUNCTION erase_business(uuid) FROM PUBLIC")
    op.execute("GRANT EXECUTE ON FUNCTION erase_business(uuid) TO clivoy_app")


def downgrade():
    op.execute("DROP FUNCTION erase_business(uuid)")
    op.execute("""
        CREATE OR REPLACE FUNCTION forbid_change() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN RAISE EXCEPTION '% rows cannot be changed', TG_TABLE_NAME; END $$
    """)
    op.execute("UPDATE businesses SET status = 'suspended' WHERE status = 'deleted'")
    op.execute("ALTER TABLE businesses DROP CONSTRAINT businesses_status_check")
    op.execute("ALTER TABLE businesses ADD CONSTRAINT businesses_status_check CHECK (status in ('active','suspended'))")
    op.execute("REVOKE UPDATE (undone_at) ON payments FROM clivoy_app")
    op.execute("DROP TRIGGER only_undo ON payments")
    op.execute("DROP TRIGGER no_change ON payments")
    op.execute("CREATE TRIGGER no_change BEFORE UPDATE OR DELETE ON payments FOR EACH ROW EXECUTE FUNCTION forbid_change()")
    op.execute("DROP FUNCTION only_undo()")
    op.drop_column('payments', 'undone_at')
