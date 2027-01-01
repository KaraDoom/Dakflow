"""One email from Clivoy to all its customers. It goes out one by one in the background, from Clivoy's own address.

Nobody gets it twice: a result that is not clear is shown to the admin and never tried again. When the mail server
itself refuses to work, the rest waits until the admin continues.
"""
from datetime import timedelta
from smtplib import SMTPRecipientsRefused

from sqlalchemy import func, select, update

from . import services, sysmail
from .config import settings
from .db import system_session
from .models import Announcement, AnnouncementSend, Business, CompanyDetails, User
from .security import sign
from .timeutil import now


def audience(news: bool):
    """Active customers. News and offers leave out the people who stopped them."""
    query = select(User.id, User.email).join(Business, Business.id == User.business_id).where(Business.status == "active")
    return query.where(User.news) if news else query


def size(s, news: bool) -> int:
    return s.scalar(select(func.count()).select_from(audience(news).subquery()))


def _letter(s, a: Announcement, user: User, business: str) -> tuple[str, dict]:
    company = s.get(CompanyDetails, 1)
    address = (company.details if company else {}).get("address", "")
    end, headers = [f"You get this email because {business} has a Clivoy account.", f"Contact us: {settings().public_url}/contact"], {}
    if a.news:
        token = sign("news", str(user.id))
        end.append(f"Stop news and offers from Clivoy: {settings().public_url}/opt-out/{token}")
        headers = {"List-Unsubscribe": f"<{settings().public_url}/api/public/opt-out/{token}>",
                   "List-Unsubscribe-Post": "List-Unsubscribe=One-Click"}
    if address:
        end.append(f"Clivoy, {' '.join(address.split())}")
    return a.message + "\n\n-- \n" + "\n".join(end) + "\n", headers


def send_next() -> bool:
    """Send one waiting email. False if there is none."""
    with system_session() as s:
        while True:
            found = s.execute(
                select(AnnouncementSend, Announcement, User, Business)
                .join(Announcement, Announcement.id == AnnouncementSend.announcement_id)
                .join(User, User.id == AnnouncementSend.user_id).join(Business, Business.id == User.business_id)
                .where(AnnouncementSend.status == "queued", Announcement.paused_reason == "")
                .order_by(Announcement.created_at, AnnouncementSend.id).limit(1)
                .with_for_update(of=AnnouncementSend, skip_locked=True)).first()
            if not found:
                return False
            x, a, user, business = found
            if business.status == "active" and (user.news or not a.news):
                break
            x.status, x.at = "skipped", now()  # changed after the admin pressed Send
            s.commit()
        x.status, x.at, x.detail, x.to_email = "sending", now(), "", user.email
        id, to, subject = x.id, user.email, a.subject
        body, headers = _letter(s, a, user, business.name)
        s.commit()  # from here on it is never sent a second time by itself

    status, detail, problem = "accepted", "", ""
    try:
        services.send_own(to, subject, body, headers)
    except (SMTPRecipientsRefused, UnicodeError) as e:
        status, detail = "failed", sysmail.explain(e, "") if isinstance(e, SMTPRecipientsRefused) else "This address cannot be used."
    except sysmail.Unclear as e:
        status, detail = "unknown", str(e)
    except OSError as e:
        status, problem = "queued", sysmail.explain(e, services.live().system_smtp_host)
    with system_session() as s:
        x = s.get(AnnouncementSend, id)
        if x:  # the customer can be deleted in the meantime
            x.status, x.detail, x.at = status, detail, now()
            if problem:
                s.get_one(Announcement, x.announcement_id).paused_reason = problem
            s.commit()
    return True


def mark_stuck() -> None:
    """The worker stopped in the middle, so nobody knows if the email left. Longer than a task may run."""
    with system_session() as s:
        s.execute(update(AnnouncementSend).where(AnnouncementSend.status == "sending", AnnouncementSend.at < now() - timedelta(minutes=15))
                  .values(status="unknown", detail="Clivoy was stopped before the answer came."))
        s.commit()
