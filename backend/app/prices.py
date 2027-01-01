"""What customers pay Clivoy: settings/plans.json, and over it what the admin changed in the admin panel.

A new price counts for the next payment. Payments that are recorded and plans that are running stay as they are.
"""
from copy import deepcopy

from .config import plans
from .models import PriceSettings


def current(s) -> dict:
    row, now = s.get(PriceSettings, 1), deepcopy(plans())
    saved = row.changes if row else {}
    for p in now["plans"]:
        p.update(saved.get("plans", {}).get(p["code"], {}))
    now["extra"].update(saved.get("extra", {}))
    return now | {k: saved[k] for k in ("yearly_months_charged", "smtp_setup_price") if k in saved}


def plan(s, code: str) -> dict | None:
    return next((p for p in current(s)["plans"] if p["code"] == code), None)
