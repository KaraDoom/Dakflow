"""Database sessions.

Every session declares its scope. PostgreSQL row rules use it, so a query that forgets to
filter by business still returns nothing from another business.
"""
from contextlib import contextmanager
from functools import lru_cache
from uuid import UUID

from sqlalchemy import create_engine, event, text
from sqlalchemy.orm import Session

from .config import settings


@lru_cache
def engine():
    return create_engine(settings().database_url, pool_pre_ping=True, pool_size=10)


@event.listens_for(Session, "after_begin")
def _set_scope(session, _transaction, connection):
    connection.execute(
        text("SELECT set_config('app.scope', :s, true), set_config('app.business_id', :b, true)"),
        {"s": session.info.get("scope", ""), "b": str(session.info.get("business_id") or "")},
    )


def new_session(scope: str, business_id: UUID | None = None) -> Session:
    return Session(engine(), expire_on_commit=False, info={"scope": scope, "business_id": business_id})


@contextmanager
def tenant_session(business_id: UUID):
    """Sees one business only."""
    with new_session("tenant", business_id) as s:
        yield s


@contextmanager
def system_session():
    """Sees everything. Only for the admin panel, sign-in, workers and signed public links."""
    with new_session("system") as s:
        yield s
