import logging
from datetime import timedelta
from functools import lru_cache
from typing import Annotated, Any
from uuid import UUID

import redis
from fastapi import Cookie, Depends, Request, Response
from sqlalchemy import select

from .. import ledger
from ..config import settings
from ..db import new_session, system_session
from ..errors import Problem
from ..models import Admin, Business, LoginSession, User
from ..security import hash_token, new_token
from ..timeutil import now

log = logging.getLogger(__name__)
SESSION_LIFE = timedelta(days=7)
ADMIN_SESSION_LIFE = timedelta(hours=12)
OPENED_LIFE = timedelta(hours=2)  # the admin in a customer's account
# Features the admin can turn off for a business, and the start of their addresses. "booking" and "bulk" are also
# checked where a page is opened to clients and where many emails are queued.
FEATURES = {"proposals": ("proposals",), "invoices": ("invoices", "csv"),
            "appointments": ("appointments", "calendar", "connections", "services", "blocked-dates"), "booking": (),
            "invitations": ("invitations",), "bulk": ("mailings", "csv", "appointments/csv")}


@lru_cache
def _redis():
    return redis.Redis.from_url(settings().redis_url, socket_timeout=3)


def client_ip(request: Request) -> str:
    """The web server in front must overwrite X-Forwarded-For; see the README."""
    forwarded = request.headers.get("x-forwarded-for", "").split(",")[0].strip()
    return forwarded or (request.client.host if request.client else "unknown")


def rate_limit(name: str, who: str, most: int, seconds: int) -> None:
    key = f"rate:{name}:{hash_token(who.lower())[:24]}"
    pipe = _redis().pipeline()
    pipe.incr(key)
    pipe.expire(key, seconds, nx=True)
    if pipe.execute()[0] > most:
        raise Problem("Too many tries. Wait a few minutes and try again.", 429)


def start_task(task, *args) -> bool:
    """Background work must not fail the request: the scheduler picks up queued emails anyway."""
    try:
        task.delay(*args)
        return True
    except Exception:
        log.exception("could not start %s", task.name)
        return False


def open_login(response: Response, s, *, user_id=None, admin_id=None) -> None:
    """With both ids, it is the admin who opened a customer's account."""
    token = new_token()
    life = OPENED_LIFE if admin_id and user_id else ADMIN_SESSION_LIFE if admin_id else SESSION_LIFE
    s.add(LoginSession(token_hash=hash_token(token), user_id=user_id, admin_id=admin_id, expires_at=now() + life))
    response.set_cookie("df_session" if user_id else "df_admin", token, max_age=int(life.total_seconds()),
                        httponly=True, secure=settings().production, samesite="lax", path="/api")


def _login(token: str | None):
    if not token:
        raise Problem("Please sign in.", 401)
    with system_session() as s:
        row = s.scalar(select(LoginSession).where(
            LoginSession.token_hash == hash_token(token), LoginSession.expires_at > now()))
        if not row:
            raise Problem("Please sign in again.", 401)
        return row


def current_business(request: Request, df_session: Annotated[str | None, Cookie()] = None) -> UUID:
    row = _login(df_session)
    if not row.user_id:
        raise Problem("Please sign in.", 401)
    with system_session() as s:
        business_id, status, off = s.execute(select(Business.id, Business.status, Business.features_off).join(User, User.business_id == Business.id)
                                        .where(User.id == row.user_id)).one()
    if status != "active" and request.method != "GET":
        raise Problem("Your account is suspended. You can view your records, but not make changes.", 403)
    path = request.url.path.removeprefix("/api/") + "/"
    if request.method != "GET" and any(path.startswith(f"{start}/") for f in off for start in FEATURES[f]):
        raise Problem("This is turned off for your account. Contact us.", 403)
    request.state.by_admin = row.admin_id is not None
    return business_id


def tenant_db(request: Request, business_id: Annotated[UUID, Depends(current_business)]):
    with new_session("tenant", business_id) as s:
        s.info["by_admin"] = request.state.by_admin
        yield s


def admin_login(df_admin: Annotated[str | None, Cookie()] = None) -> LoginSession:
    """Password accepted, second step maybe not done yet."""
    row = _login(df_admin)
    if not row.admin_id or row.user_id:
        raise Problem("Please sign in.", 401)
    return row


def full_admin(row: Annotated[LoginSession, Depends(admin_login)]) -> UUID:
    if not row.two_step_done:
        raise Problem("Enter your two-step code first.", 401)
    return row.admin_id


def admin_db(_: Annotated[UUID, Depends(full_admin)]):
    with new_session("system") as s:
        yield s


AdminId = Annotated[UUID, Depends(full_admin)]
BusinessId = Annotated[UUID, Depends(current_business)]
TenantDb = Annotated[Any, Depends(tenant_db)]
AdminDb = Annotated[Any, Depends(admin_db)]
AdminLogin = Annotated[LoginSession, Depends(admin_login)]


def find(s, model, id: UUID, **match):
    """A row this session may see, or a plain 404."""
    row = s.get(model, id)
    if row is None or any(getattr(row, k) != v for k, v in match.items()):
        raise Problem("Not found.", 404)
    return row


def usage_of(s, business_id: UUID) -> dict:
    ledger.lock_business(s, business_id)
    ledger.refresh(s, business_id)
    result = ledger.usage(s, business_id).as_dict()
    s.commit()
    return result


def page(s, query, number: int, size: int = 50) -> tuple[list, bool]:
    rows = s.execute(query.limit(size + 1).offset((max(number, 1) - 1) * size)).all()
    return rows[:size], len(rows) > size
