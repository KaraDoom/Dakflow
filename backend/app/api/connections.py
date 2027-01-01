"""The Google, Microsoft and Zoom accounts of a business."""
import json
from typing import Annotated, Literal
from urllib.parse import urlencode

from fastapi import APIRouter
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, StringConstraints
from sqlalchemy import select

from .. import activity, outside
from ..config import settings
from ..errors import Problem
from ..models import Connection, Service
from ..security import hash_token, new_token
from ..services import live
from .common import BusinessId, TenantDb, _redis, find, rate_limit

router = APIRouter(prefix="/connections")
Name = Literal["google", "microsoft", "zoom"]


def _used_by(s, provider: str) -> list[str]:
    return [x.name for x in s.scalars(select(Service).where(Service.active).order_by(Service.created_at))
            if any(w.get("make") == provider for w in x.ways)]


@router.get("")
def connections(s: TenantDb):
    have, c = {x.provider: x for x in s.scalars(select(Connection))}, live()
    return [{"provider": k, "name": p.name, "video": p.video, "calendar": p.calendar, "ready": all(outside.keys(c, k)), "connected": k in have,
             "used_by": _used_by(s, k)} | ({f: getattr(have[k], f) for f in ("account", "use_busy", "add_events", "problem")} if k in have else {})
            for k, p in outside.PROVIDERS.items()]


@router.post("/{provider}/start")
def start(provider: Name, business_id: BusinessId):
    """The address of the page where the business says yes. The state works once, for this business."""
    rate_limit("connect", str(business_id), 20, 3600)
    c = live()
    if not all(outside.keys(c, provider)):
        raise Problem("This is not switched on yet. Contact us.", 409)
    state = new_token()
    _redis().set(f"connect:{hash_token(state)}", json.dumps([str(business_id), provider]), ex=900)
    return {"url": outside.connect_url(c, provider, state)}


@router.get("/{provider}/callback")
def callback(provider: Name, s: TenantDb, business_id: BusinessId, state: Annotated[str, StringConstraints(max_length=200)] = "", code: str = "", error: str = ""):
    """The other side sends the browser back here."""
    def back(**query):
        return RedirectResponse(f"{settings().public_url}/app/appointments/settings/connections?{urlencode(query)}", 303)
    started = _redis().getdel(f"connect:{hash_token(state)}")
    # Without this check, another person could tie their own account to this business.
    if not started or json.loads(started) != [str(business_id), provider]:
        return back(problem="old")
    if error or not code or len(code) > 5000:
        return back(problem="no")
    try:
        account = outside.finish_connecting(live(), business_id, provider, code)
    except Problem as e:
        return back(problem="scopes" if "permission" in e.message else "failed")
    activity.record(s, "customer", f"{outside.PROVIDERS[provider].name} connected", account, business_id)
    s.commit()
    return back(done=provider)


class Choices(BaseModel):
    use_busy: bool
    add_events: bool


def _mine(s, business_id, provider: str) -> Connection:
    return find(s, Connection, (business_id, provider))


@router.put("/{provider}")
def change(provider: Name, data: Choices, s: TenantDb, business_id: BusinessId):
    x = _mine(s, business_id, provider)
    if provider == "zoom":
        raise Problem("Zoom has no calendar.", 409)
    x.use_busy, added = data.use_busy, data.add_events != x.add_events
    x.add_events = data.add_events
    s.flush()
    if added:
        outside.sync_all(s, business_id)
    s.commit()
    return {"ok": True}


@router.delete("/{provider}")
def disconnect(provider: Name, s: TenantDb, business_id: BusinessId):
    x = _mine(s, business_id, provider)
    if used := _used_by(s, provider):
        raise Problem(f"These meeting types use it for their video link: {', '.join(used)}. Change them first.", 409)
    outside.disconnect(live(), x)
    s.delete(x)
    activity.record(s, "customer", f"{outside.PROVIDERS[provider].name} disconnected", x.account, business_id)
    s.commit()
    return {"ok": True}
