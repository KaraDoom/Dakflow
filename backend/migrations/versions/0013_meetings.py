"""meeting types, a booking page with a readable address, and bigger invitations"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql
revision = '0013'
down_revision = '0012'
branch_labels = None
depends_on = None

J = postgresql.JSONB
OLD_KINDS = "'invoice','booking','change','cancel','reminder','kept','invitation','proposal','mailing'"
KINDS = ("'invoice','booking','asked','declined','change','cancel','reminder','kept','invitation','event_remind',"
         "'event_change','event_cancel','event_place','proposal','mailing','meet'")
LIVE = "status in ('queued','sending','unknown','accepted') and bounced_at is null"

# Table, column, type, and what the rows that exist get. None means that the column may be empty.
COLUMNS = [
    ("sends", "remind_minutes", sa.Integer, None),
    ("calendars", "title", sa.Text, "''"), ("calendars", "intro", sa.Text, "''"), ("calendars", "color", sa.String(7), "''"),
    ("calendars", "photo", sa.LargeBinary, None), ("calendars", "notify", sa.Boolean, "true"),
    ("services", "description", sa.Text, "''"), ("services", "ways", J, """'[{"kind": "in_person"}]'"""),
    ("services", "price", sa.Numeric(12, 2), None), ("services", "show_payment", sa.Boolean, "false"),
    ("services", "listed", sa.Boolean, "true"), ("services", "hours", J, None), ("services", "step_minutes", sa.Integer, None),
    ("services", "notice_minutes", sa.Integer, None), ("services", "days_ahead", sa.Integer, None), ("services", "per_day", sa.Integer, None),
    ("services", "gap_minutes", sa.Integer, "0"), ("services", "needs_approval", sa.Boolean, "false"),
    ("services", "client_moves", sa.Boolean, "false"), ("services", "change_minutes", sa.Integer, "0"),
    ("services", "questions", J, "'[]'"), ("services", "reminders", J, "'[1440]'"), ("services", "after_url", sa.Text, "''"),
    ("appointments", "way", J, """'{"kind": "in_person"}'"""), ("appointments", "guests", J, "'[]'"), ("appointments", "answers", J, "'[]'"),
    ("appointments", "client_zone", sa.Text, "''"), ("appointments", "price", sa.Numeric(12, 2), None),
    ("appointments", "currency", sa.String(3), "'INR'"), ("appointments", "reminders", J, "'[1440]'"), ("appointments", "message", sa.Text, "''"),
    ("invitations", "ends_at", sa.DateTime(timezone=True), None), ("invitations", "mode", sa.String(9), "'in_person'"),
    ("invitations", "link", sa.Text, "''"), ("invitations", "phone", sa.Text, "''"), ("invitations", "reply_by", sa.DateTime(timezone=True), None),
    ("invitations", "capacity", sa.Integer, None), ("invitations", "waiting_list", sa.Boolean, "false"), ("invitations", "questions", J, "'[]'"),
    ("invitations", "color", sa.String(7), "''"), ("invitations", "layout", sa.String(7), "'classic'"), ("invitations", "reminders", J, "'[]'"),
    ("invitations", "reminded", J, "'[]'"), ("invitations", "remind_from", sa.Uuid, None), ("invitations", "remind_problem", sa.Text, "''"),
    ("invitations", "sequence", sa.Integer, "0"), ("invitations", "changed", sa.Boolean, "false"),
    ("invitations", "cancelled_at", sa.DateTime(timezone=True), None),
    ("rsvps", "waiting", sa.Boolean, "false"), ("rsvps", "answers", J, "'[]'"),
    ("mailings", "url", sa.Text, "''"),
]
CHECKS = [("invitations_mode_check", "mode in ('in_person','video','phone','both')"),
          ("invitations_layout_check", "layout in ('classic','side','bold')"), ("invitations_check", "ends_at > starts_at")]


def _slug(name, empty):
    return f"coalesce(nullif(left(trim(both '-' from regexp_replace(lower({name}), '[^a-z0-9]+', '-', 'g')), 40), ''), '{empty}')"


def _check(table, name, rule):
    op.drop_constraint(name, table, type_="check")
    op.create_check_constraint(name, table, rule)


def _one_invitation(where):
    op.drop_index("sends_one_invitation", table_name="sends")
    op.create_index("sends_one_invitation", "sends", ["invitation_id", "to_email"], unique=True, postgresql_where=sa.text(where))


def upgrade():
    for table, name, kind, value in COLUMNS:
        op.add_column(table, sa.Column(name, kind, nullable=value is None, server_default=sa.text(value) if value else None))
        if value:  # from now on the app gives the value, as in the other tables
            op.alter_column(table, name, server_default=None)
    op.add_column("blocked_dates", sa.Column("hours", J, nullable=False, server_default="[]"))

    op.add_column("calendars", sa.Column("slug", sa.Text()))
    op.add_column("services", sa.Column("slug", sa.Text()))
    # The same name twice gets a number, or the first letters of the id.
    op.execute(f"""UPDATE calendars c SET slug = x.slug || CASE WHEN x.n > 1 THEN '-' || left(c.business_id::text, 8) ELSE '' END
        FROM (SELECT id, {_slug('name', 'book')} AS slug, row_number() OVER (PARTITION BY {_slug('name', 'book')} ORDER BY created_at, id) AS n
              FROM businesses) x WHERE x.id = c.business_id""")
    op.execute(f"""UPDATE services s SET slug = x.slug || CASE WHEN x.n > 1 THEN '-' || left(s.id::text, 8) ELSE '' END
        FROM (SELECT id, {_slug('name', 'meeting')} AS slug,
                     row_number() OVER (PARTITION BY business_id, {_slug('name', 'meeting')} ORDER BY active DESC, created_at, id) AS n
              FROM services) x WHERE x.id = s.id""")
    op.alter_column("calendars", "slug", nullable=False)
    op.alter_column("services", "slug", nullable=False)
    op.create_unique_constraint("calendars_slug_key", "calendars", ["slug"])
    op.create_unique_constraint("services_business_id_slug_key", "services", ["business_id", "slug"])
    op.execute("UPDATE appointments a SET currency = b.currency FROM businesses b WHERE b.id = a.business_id")
    op.create_foreign_key("invitations_business_id_remind_from_fkey", "invitations", "smtp_accounts", ["business_id", "remind_from"], ["business_id", "id"])

    op.execute("UPDATE sends SET remind_minutes = 1440 WHERE kind = 'reminder'")
    op.drop_index("sends_one_reminder", table_name="sends")
    op.create_index("sends_one_reminder", "sends", ["appointment_id", "to_email", "remind_minutes"], unique=True,
                    postgresql_where=sa.text("kind = 'reminder' and status <> 'cancelled'"))
    _one_invitation(f"kind = 'invitation' and {LIVE}")
    _check("sends", "sends_kind", f"kind in ({KINDS})")
    _check("appointments", "appointments_status_check", "status in ('pending','booked','confirmed','cancelled')")
    for name, rule in CHECKS:
        op.create_check_constraint(name, "invitations", rule)


def downgrade():
    # Emails that the version before does not know. The ledger refuses changes, so its guard is off for a moment.
    gone = (f"SELECT id FROM sends WHERE kind NOT IN ({OLD_KINDS}) OR (kind = 'reminder' AND (remind_minutes <> 1440 OR to_email <> "
            "(SELECT client_email FROM appointments a WHERE a.id = appointment_id)))")
    op.execute("ALTER TABLE ledger DISABLE TRIGGER no_change")
    op.execute(f"DELETE FROM ledger WHERE send_id IN ({gone})")
    op.execute("ALTER TABLE ledger ENABLE TRIGGER no_change")
    op.execute(f"DELETE FROM sends WHERE id IN ({gone})")
    op.execute("UPDATE appointments SET status = 'booked' WHERE status = 'pending'")
    for name, _ in CHECKS:
        op.drop_constraint(name, "invitations", type_="check")
    _check("appointments", "appointments_status_check", "status in ('booked','confirmed','cancelled')")
    _check("sends", "sends_kind", f"kind in ({OLD_KINDS})")
    _one_invitation(LIVE)
    op.drop_index("sends_one_reminder", table_name="sends")
    op.create_index("sends_one_reminder", "sends", ["appointment_id"], unique=True,
                    postgresql_where=sa.text("kind = 'reminder' and status <> 'cancelled'"))
    op.drop_constraint("invitations_business_id_remind_from_fkey", "invitations", type_="foreignkey")
    op.execute("DELETE FROM blocked_dates WHERE hours <> '[]'")  # special hours, not a closed day
    op.drop_column("calendars", "slug")
    op.drop_column("services", "slug")
    op.drop_column("blocked_dates", "hours")
    for table, name, _, _ in reversed(COLUMNS):
        op.drop_column(table, name)
