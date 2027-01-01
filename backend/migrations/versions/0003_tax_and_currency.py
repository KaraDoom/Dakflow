"""tax on invoices, and currencies

Only adds columns and one table. Existing invoices keep their number, items and total: they become
rupee invoices without tax, which is what they are.
"""
from alembic import op
import sqlalchemy as sa
revision = '0003'
down_revision = '0002'
branch_labels = None
depends_on = None

SYSTEM = "current_setting('app.scope', true) = 'system'"
MONEY = sa.Numeric(14, 2)


def add(table, name, kind, default):
    """The default fills the old rows and is then removed, because the app always writes a value."""
    op.add_column(table, sa.Column(name, kind, nullable=False, server_default=default))
    op.alter_column(table, name, server_default=None)


def upgrade():
    add('businesses', 'currency', sa.String(3), 'INR')
    add('businesses', 'default_tax', sa.String(3), 'tax')
    add('businesses', 'gstin', sa.String(15), '')
    add('businesses', 'state_code', sa.String(2), '')
    add('businesses', 'tax_name', sa.Text(), 'Tax')
    add('businesses', 'tax_number', sa.Text(), '')
    add('businesses', 'tax_invoice_prefix', sa.String(4), 'GST/')
    add('businesses', 'email_shows_tax', sa.Boolean(), sa.false())
    op.create_check_constraint('businesses_gstin_state', 'businesses', "gstin = '' OR state_code = left(gstin, 2)")
    op.create_check_constraint('businesses_default_tax', 'businesses',
                               "default_tax = 'tax' OR (default_tax = 'gst' AND gstin <> '' AND currency = 'INR')")

    add('invoices', 'currency', sa.String(3), 'INR')
    add('invoices', 'tax_kind', sa.String(3), '')
    add('invoices', 'tax_name', sa.Text(), '')
    add('invoices', 'tax_year', sa.String(5), '')
    add('invoices', 'seller_tax_id', sa.Text(), '')
    add('invoices', 'seller_state', sa.String(2), '')
    add('invoices', 'client_tax_id', sa.Text(), '')
    add('invoices', 'place_of_supply', sa.String(2), '')
    add('invoices', 'reverse_charge', sa.Boolean(), sa.false())
    add('invoices', 'prices_include_tax', sa.Boolean(), sa.false())
    for name in ('taxable_total', 'cgst_total', 'sgst_total', 'igst_total', 'other_tax_total'):
        op.add_column('invoices', sa.Column(name, MONEY))
    op.create_check_constraint('invoices_tax_kind', 'invoices', "tax_kind in ('','tax','gst')")
    op.create_check_constraint('invoices_tax_number_length', 'invoices', "tax_kind <> 'gst' OR char_length(number) <= 16")
    op.create_check_constraint('invoices_gst_details', 'invoices',
                               "tax_kind <> 'gst' OR (currency = 'INR' AND tax_year <> '' AND char_length(seller_tax_id) = 15 "
                               "AND seller_state <> '' AND place_of_supply <> '')")
    op.create_check_constraint('invoices_tax_sum', 'invoices',
                               "CASE WHEN tax_kind = '' THEN num_nonnulls(taxable_total, cgst_total, sgst_total, igst_total, other_tax_total) = 0 "
                               "ELSE num_nulls(taxable_total, cgst_total, sgst_total, igst_total, other_tax_total) = 0 "
                               "AND cgst_total = sgst_total AND (cgst_total = 0 OR igst_total = 0) "
                               "AND total = taxable_total + CASE WHEN reverse_charge THEN 0 "
                               "ELSE cgst_total + sgst_total + igst_total + other_tax_total END END")
    op.create_index('invoices_tax_number', 'invoices', ['business_id', 'tax_year', 'number'], unique=True,
                    postgresql_where=sa.text("tax_kind = 'gst'"))

    add('invoice_items', 'hsn', sa.String(8), '')
    op.add_column('invoice_items', sa.Column('tax_rate', sa.Numeric(6, 3)))
    for name in ('taxable', 'cgst', 'sgst', 'igst', 'other_tax'):
        op.add_column('invoice_items', sa.Column(name, MONEY))

    op.create_table('tax_counters',
    sa.Column('business_id', sa.Uuid(), nullable=False),
    sa.Column('tax_year', sa.String(5), nullable=False),
    sa.Column('next_number', sa.Integer(), nullable=False),
    sa.ForeignKeyConstraint(['business_id'], ['businesses.id'], ),
    sa.PrimaryKeyConstraint('business_id', 'tax_year')
    )
    op.execute("ALTER TABLE tax_counters ENABLE ROW LEVEL SECURITY")
    rule = f"business_id = nullif(current_setting('app.business_id', true), '')::uuid OR {SYSTEM}"
    op.execute(f"CREATE POLICY own_rows ON tax_counters USING ({rule}) WITH CHECK ({rule})")
    op.execute("GRANT SELECT, INSERT, UPDATE, DELETE ON tax_counters TO dakflow_app")


def downgrade():
    raise NotImplementedError("Restore a backup instead: going back would delete the tax details of invoices.")
