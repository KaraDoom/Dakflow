"""Builds each kind of email. Text that a visitor typed on a public page (such as their name)
is never put into an email, so the booking page cannot be used to send someone's message."""
from datetime import datetime, timezone
from email.message import EmailMessage
from email.utils import format_datetime, formataddr
from zoneinfo import ZoneInfo

from .config import settings
from .mime import MAIL
from .models import Appointment, Business, Invitation, Mailing, Invoice, InvoiceFile, ProposalVersion, Send, SmtpAccount
from .render import invoice_url, money, open_until, pdf_name, proposal_pdf_name, templates
from .security import sign
from .timeutil import now, zone_label


def _line(text: str) -> str:
    return " ".join(text.split())


def nice_time(moment: datetime, zone: str) -> str:
    """Thursday 7 January 2027, 10:30 am (India time). Other places: (New York time, GMT-5)."""
    d = moment.astimezone(ZoneInfo(zone))
    return f"{d:%A} {d.day} {d:%B %Y}, {d.hour % 12 or 12}:{d:%M} {'am' if d.hour < 12 else 'pm'} ({zone_label(zone, moment)})"


def appointment_url(a: Appointment) -> str:
    return f"{settings().public_url}/a/{a.public_token}"


def invitation_url(i: Invitation) -> str:
    return f"{settings().public_url}/v/{i.public_token}"


def proposal_url(v: ProposalVersion) -> str:
    return f"{settings().public_url}/p/{v.public_token}"


def _ics_text(value: str) -> str:
    return _line(value).replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,")


def _fold(line: str) -> str:
    """iCalendar lines are at most 75 bytes; longer ones continue on the next line after a space."""
    out, current = [], ""
    for ch in line:
        if len((current + ch).encode()) > 73:
            out.append(current)
            current = " "
        current += ch
    return "\r\n".join([*out, current])


def _stamp(d: datetime) -> str:
    return d.astimezone(timezone.utc).strftime("%Y%m%dT%H%M%SZ")


def _calendar(method: str, uid: str, title: str, account: SmtpAccount, lines: list[str]) -> str:
    organizer = _line(account.from_name).replace('"', "")
    return "\r\n".join(map(_fold, [
        "BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//Clivoy//Clivoy//EN", "CALSCALE:GREGORIAN", f"METHOD:{method}", "BEGIN:VEVENT",
        f"UID:{uid}@clivoy", f"DTSTAMP:{_stamp(now())}", f"SUMMARY:{_ics_text(title)}",
        f'ORGANIZER;CN="{organizer}":mailto:{account.from_email}', *lines, "END:VEVENT", "END:VCALENDAR"])) + "\r\n"


def event_file(i: Invitation, account: SmtpAccount) -> str:
    """Guests reply on the page, not in their calendar, so this only adds the event. An invitation has no end time,
    so none is made up."""
    return _calendar("PUBLISH", str(i.id), i.title, account, [
        f"DTSTART:{_stamp(i.starts_at)}", "SEQUENCE:0", "STATUS:CONFIRMED", f"LOCATION:{_ics_text(i.place)}",
        f"DESCRIPTION:{_ics_text('See the invitation and reply: ' + invitation_url(i))}", f"URL:{invitation_url(i)}"])


def _attach_calendar(m: EmailMessage, ics: str, method: str, name: str) -> None:
    """Some mail apps read the part inside the message, others the attached file. This is how Google Calendar does it.
    Spam filters distrust plain text that is hidden in Base64, so that is used only where the text needs it."""
    m.add_alternative(ics, subtype="calendar", params={"method": method})
    m.add_attachment(ics.encode(), maintype="application", subtype="ics", cte="7bit" if ics.isascii() else "base64",
                     filename=name, params={"name": name})


def calendar_file(a: Appointment, account: SmtpAccount, business: str, cancel: bool) -> str:
    return _calendar("CANCEL" if cancel else "REQUEST", str(a.id), f"{a.service_name} with {business}", account, [
        f"DTSTART:{_stamp(a.starts_at)}", f"DTEND:{_stamp(a.ends_at)}", f"SEQUENCE:{a.sequence}",
        f"STATUS:{'CANCELLED' if cancel else 'CONFIRMED'}",
        f"ATTENDEE;ROLE=REQ-PARTICIPANT;PARTSTAT=NEEDS-ACTION;RSVP=FALSE:mailto:{a.client_email}",
        f"DESCRIPTION:{_ics_text('Confirm, cancel or ask for another time: ' + appointment_url(a))}"])


def _message(account: SmtpAccount, send: Send, business: str, subject: str, template: str, **values) -> EmailMessage:
    token = sign("optout", str(send.id))
    values = {"url": "", "address": ""} | values | {"business": business, "optout": f"{settings().public_url}/opt-out/{token}"}
    m = EmailMessage(policy=MAIL)
    m["Subject"] = _line(subject)
    # An address as the name looks like a fake sender to spam filters.
    m["From"] = formataddr((_line(business) if "@" in account.from_name else account.from_name, account.from_email))
    m["To"] = send.to_email
    m["Date"] = format_datetime(now())
    m["Message-ID"] = send.message_id
    m["X-Clivoy-ID"] = str(send.id)
    m["List-Unsubscribe"] = f"<{settings().public_url}/api/public/opt-out/{token}>"
    m["List-Unsubscribe-Post"] = "List-Unsubscribe=One-Click"
    m.set_content(templates.get_template(f"{template}.txt").render(**values))
    m.add_alternative(templates.get_template(f"{template}.html").render(**values), subtype="html")
    return m


def build(s, account: SmtpAccount, send: Send) -> bytes:
    m = _build(s, account, send)
    for part in m.walk():
        if part is not m:
            del part["MIME-Version"]  # Python repeats it in every part, but it belongs at the top only
    return m.as_bytes(policy=MAIL)


def _build(s, account: SmtpAccount, send: Send) -> EmailMessage:
    if send.kind == "invoice":
        file = s.get_one(InvoiceFile, send.file_id)
        snap = file.snapshot
        name = snap["business"]["name"]
        m = _message(account, send, name, f"Invoice {snap['number']} from {name}", "invoice_email",
                     inv={"currency": "INR"} | snap, url=invoice_url(s.get_one(Invoice, send.invoice_id)))
        m.add_attachment(file.pdf, maintype="application", subtype="pdf", filename=pdf_name(snap["number"]))
        return m

    if send.kind == "proposal":
        v = s.get_one(ProposalVersion, send.proposal_version_id)
        biz = v.snapshot["business"]
        m = _message(account, send, biz["name"], f"Proposal: {v.title}", "notice", heading=v.title,
                     lines=[f"Total: {money(v.total, v.currency)}", f"Open until {open_until(v.snapshot)}"], body=send.message,
                     url=proposal_url(v), button="View proposal", contact=biz["email"])
        if send.attach_pdf:
            m.add_attachment(v.pdf, maintype="application", subtype="pdf", filename=proposal_pdf_name(v.title))
        return m

    biz = s.get_one(Business, send.business_id)
    if send.kind == "invitation":
        i = s.get_one(Invitation, send.invitation_id)
        m = _message(account, send, biz.name, f"Invitation: {i.title}", "notice", heading=i.title,
                     lines=[nice_time(i.starts_at, i.timezone), i.place], body=i.message, url=invitation_url(i),
                     button="See the invitation and reply", contact=biz.email)
        _attach_calendar(m, event_file(i, account), "PUBLISH", "invitation.ics")
        return m

    if send.kind == "mailing":
        letter = s.get_one(Mailing, send.mailing_id)
        return _message(account, send, biz.name, letter.subject, "notice", heading=letter.subject, lines=[], body=letter.body,
                        contact=biz.email, address=_line(biz.address))

    a = s.get_one(Appointment, send.appointment_id)
    zone = biz.timezone
    heading = {"booking": "Your appointment is booked", "change": "Your appointment has a new time",
               "cancel": "Your appointment is cancelled", "reminder": "Your appointment is coming up",
               "kept": "Your appointment time stays the same"}[send.kind]
    body = {"cancel": "", "kept": "The time you asked for is not possible. You can ask for another one on your appointment page."}.get(
        send.kind, "You can confirm, cancel or ask for another time on your appointment page.")
    m = _message(account, send, biz.name, f"{heading}: {a.service_name} with {biz.name}", "notice", heading=heading,
                 lines=[a.service_name, nice_time(a.starts_at, zone), *(_line(x) for x in [biz.address] if x)],
                 body=body,
                 url=appointment_url(a), button="Open appointment", contact=biz.email)
    if send.kind not in ("reminder", "kept"):
        cancel = send.kind == "cancel"
        method = "CANCEL" if cancel else "REQUEST"
        _attach_calendar(m, calendar_file(a, account, biz.name, cancel), method, "appointment.ics")
    return m
