from uuid import UUID

from .models import Activity


def record(s, actor: str, action: str, detail: str = "", business_id: UUID | None = None) -> None:
    """actor is 'admin', 'customer', 'system' or 'visitor'. Never put secrets in detail."""
    # A plain INSERT: customers may add to the log but not read it back.
    s.execute(Activity.__table__.insert().inline().values(
        actor=actor, action=action, detail=detail[:500], business_id=business_id))
