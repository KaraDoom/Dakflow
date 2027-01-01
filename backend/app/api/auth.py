from datetime import timedelta
from typing import Annotated

import pyotp
import segno
from fastapi import APIRouter, Cookie, Request, Response
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import delete, select, update

from .. import activity
from ..db import system_session
from ..config import settings
from ..errors import Problem
from ..models import Admin, AuthToken, Business, LoginSession, User
from ..security import decrypt, encrypt, hash_password, hash_token, new_token, verify_password
from ..tasks import system_email
from ..timeutil import now, read_zone, zones
from .common import AdminLogin, BusinessId, client_ip, open_login, rate_limit, start_task

router = APIRouter()


class Login(BaseModel):
    email: str = Field(max_length=320)
    password: str = Field(max_length=200)


class Email(BaseModel):
    email: str = Field(max_length=320)


class NewPassword(BaseModel):
    token: str = Field(max_length=200)
    password: str = Field(min_length=10, max_length=200)
    timezone: str | None = Field(default=None, max_length=60)  # asked with the first password of a business

    _timezone = field_validator("timezone")(lambda v: v and read_zone(v))


class Code(BaseModel):
    code: str = Field(min_length=6, max_length=8)


def send_password_link(s, person: User | Admin, *, first: bool) -> bool:
    """A single-use link. Older unused links stop working. The link goes only to the person, never to the admin panel."""
    column = AuthToken.admin_id if isinstance(person, Admin) else AuthToken.user_id
    s.execute(update(AuthToken).where(column == person.id, AuthToken.used_at.is_(None)).values(used_at=now()))
    token = new_token()
    life = timedelta(hours=48) if first else timedelta(hours=1)
    s.add(AuthToken(token_hash=hash_token(token), expires_at=now() + life, **{column.key: person.id}))
    s.commit()
    new = isinstance(person, User) and not person.password_hash
    link = f"{settings().public_url}/set-password{'?new=1' if new else ''}#{token}"
    if first:
        subject, intro, valid = "Set your Clivoy password", "Your Clivoy account is ready. Choose your password here:", "48 hours"
    else:
        subject, intro, valid = "Reset your Clivoy password", "Choose a new password here:", "1 hour"
    return start_task(system_email, person.email, subject,
                      f"Hello,\n\n{intro}\n{link}\n\nThe link works once and expires in {valid}. "
                      "If you did not expect this, ignore this email.\n")


@router.post("/auth/login")
def login(data: Login, request: Request, response: Response):
    email = data.email.strip().lower()
    rate_limit("login-ip", client_ip(request), 30, 900)
    rate_limit("login-email", email, 10, 900)
    with system_session() as s:
        user = s.scalar(select(User).where(User.email == email))
        if not verify_password(user.password_hash if user else None, data.password):
            raise Problem("The email or password is not correct.", 401)
        open_login(response, s, user_id=user.id)
        s.commit()
    return {"ok": True}


@router.get("/me")
def me(request: Request, business_id: BusinessId):
    with system_session() as s:
        name, status, zone, off, email = s.execute(select(Business.name, Business.status, Business.timezone, Business.features_off, User.email)
                                        .join(User, User.business_id == Business.id)
                                        .where(Business.id == business_id)).one()
        return {"business": name, "status": status, "email": email, "timezone": zone, "test_mail": settings().allow_private_smtp,
                "features_off": off, "opened_by_admin": business_id if request.state.by_admin else None}


@router.post("/auth/logout")
def logout(response: Response, df_session: Annotated[str | None, Cookie()] = None,
           df_admin: Annotated[str | None, Cookie()] = None, admin: bool = False):
    token = df_admin if admin else df_session
    if token:
        with system_session() as s:
            row = s.get(LoginSession, hash_token(token))
            if row and admin and row.admin_id:  # also leaves every customer's account that the admin opened
                s.execute(delete(LoginSession).where(LoginSession.admin_id == row.admin_id, LoginSession.user_id.is_not(None)))
            s.execute(delete(LoginSession).where(LoginSession.token_hash == hash_token(token)))
            s.commit()
    response.delete_cookie("df_admin" if admin else "df_session", path="/api")
    return {"ok": True}


@router.post("/auth/forgot")
def forgot(data: Email, request: Request):
    email = data.email.strip().lower()
    rate_limit("forgot-ip", client_ip(request), 10, 3600)
    rate_limit("forgot-email", email, 3, 3600)
    with system_session() as s:
        person = s.scalar(select(User).where(User.email == email)) or s.scalar(select(Admin).where(Admin.email == email))
        if person:
            send_password_link(s, person, first=False)
    # The same answer either way, so nobody can test which emails have accounts.
    return {"ok": True}


@router.get("/public/time-zones")
def time_zones():
    names, old = zones()
    return {"names": names, "old": old}


@router.post("/auth/set-password")
def set_password(data: NewPassword, request: Request):
    rate_limit("set-password", client_ip(request), 20, 3600)
    with system_session() as s:
        token = s.scalar(select(AuthToken).where(
            AuthToken.token_hash == hash_token(data.token), AuthToken.used_at.is_(None),
            AuthToken.expires_at > now()).with_for_update())
        if not token:
            raise Problem("This link was already used or has expired. Ask for a new one.", 410)
        token.used_at = now()
        admin = token.admin_id is not None
        person = s.get_one(Admin, token.admin_id) if admin else s.get_one(User, token.user_id)
        if data.timezone and not admin and not person.password_hash:
            s.get_one(Business, person.business_id).timezone = data.timezone
        person.password_hash = hash_password(data.password)
        column = LoginSession.admin_id if admin else LoginSession.user_id
        s.execute(delete(LoginSession).where(column == person.id))
        activity.record(s, "admin" if admin else "customer", "Password set", "", None if admin else person.business_id)
        s.commit()
    return {"admin": admin}


# --- Super admin: password first, then a code from an authenticator app -------------------

@router.post("/admin/auth/login")
def admin_login(data: Login, request: Request, response: Response):
    email = data.email.strip().lower()
    rate_limit("admin-ip", client_ip(request), 20, 900)
    rate_limit("admin-email", email, 10, 900)
    with system_session() as s:
        admin = s.scalar(select(Admin).where(Admin.email == email))
        if not verify_password(admin.password_hash if admin else None, data.password):
            raise Problem("The email or password is not correct.", 401)
        open_login(response, s, admin_id=admin.id)
        s.commit()
        return {"needs_setup": not admin.totp_confirmed}


@router.get("/admin/auth/me")
def admin_me(row: AdminLogin):
    with system_session() as s:
        admin = s.get_one(Admin, row.admin_id)
        return {"email": admin.email, "two_step_done": row.two_step_done, "needs_setup": not admin.totp_confirmed}


@router.post("/admin/auth/two-step/setup")
def two_step_setup(row: AdminLogin):
    with system_session() as s:
        admin = s.scalars(select(Admin).where(Admin.id == row.admin_id).with_for_update()).one()
        if admin.totp_confirmed:
            raise Problem("Two-step verification is already on.", 409)
        secret = pyotp.random_base32()
        admin.totp_secret_enc = encrypt(secret)
        s.commit()
        uri = pyotp.TOTP(secret).provisioning_uri(admin.email, issuer_name="Clivoy")
        return {"secret": secret, "qr": segno.make(uri).svg_data_uri(scale=5, border=2)}


@router.post("/admin/auth/two-step/verify")
def two_step_verify(data: Code, row: AdminLogin):
    rate_limit("two-step", str(row.admin_id), 8, 900)
    with system_session() as s:
        admin = s.scalars(select(Admin).where(Admin.id == row.admin_id).with_for_update()).one()
        if not admin.totp_secret_enc:
            raise Problem("Set up two-step verification first.", 409)
        totp = pyotp.TOTP(decrypt(admin.totp_secret_enc))
        step = int(now().timestamp()) // 30
        # One step either side allows for clock drift. A code cannot be used twice.
        match = next((n for n in (step, step - 1, step + 1)
                      if n > admin.totp_last_step and pyotp.utils.strings_equal(totp.at(n * 30), data.code.strip())), None)
        if match is None:
            raise Problem("That code is not correct. Wait for a new code and try again.", 401, "code")
        admin.totp_last_step, admin.totp_confirmed = match, True
        s.get_one(LoginSession, row.token_hash).two_step_done = True
        activity.record(s, "admin", "Admin signed in")
        s.commit()
    return {"ok": True}
