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


def _length(a: Appointment) -> str:
    """30 minutes, 1 hour, 2 hours 15 minutes."""
    hours, minutes = divmod(int((a.ends_at - a.starts_at).total_seconds()) // 60, 60)
    return " ".join(f"{n} {word}{'' if n == 1 else 's'}" for n, word in ((hours, "hour"), (minutes, "minute")) if n)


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


def _attach_request(m: EmailMessage, ics: str, method: str) -> None:
    """A meeting request goes in twice with the same type and method: mail apps with a calendar read the part inside
    the message, others open the file."""
    m.add_alternative(ics, subtype="calendar", params={"method": method})
    m.add_attachment(ics, subtype="calendar", filename="invite.ics", params={"method": method, "name": "invite.ics"})


def calendar_file(a: Appointment, account: SmtpAccount, biz: Business, cancel: bool) -> str:
    """A meeting request between two people, or its cancellation (RFC 5546). The same UID with a higher SEQUENCE
    moves or removes the event that is already in the client's calendar."""
    # The client's name is what a visitor typed, so the address stands in its place.
    guest = f'ATTENDEE;CUTYPE=INDIVIDUAL;ROLE=REQ-PARTICIPANT;PARTSTAT=NEEDS-ACTION;RSVP={"FALSE" if cancel else "TRUE"};CN="{a.client_email}":mailto:{a.client_email}'
    return _calendar("CANCEL" if cancel else "REQUEST", str(a.id), f"{a.service_name} with {biz.name}", account, [
        guest, f"DTSTART:{_stamp(a.starts_at)}", f"DTEND:{_stamp(a.ends_at)}", f"CREATED:{_stamp(a.created_at)}",
        f"LAST-MODIFIED:{_stamp(now())}", f"SEQUENCE:{a.sequence}", f"STATUS:{'CANCELLED' if cancel else 'CONFIRMED'}", "TRANSP:OPAQUE",
        *([f"LOCATION:{_ics_text(biz.address)}"] if biz.address.strip() else []),
        f"DESCRIPTION:{_ics_text('This appointment is cancelled.' if cancel else 'To cancel or ask for another time, use the button in our email.')}"])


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
    state = {"booking": "is confirmed", "change": "has a new time", "cancel": "is cancelled", "reminder": "is coming up",
             "kept": "stays at the same time"}[send.kind]
    page = "On your appointment page you can tell us that you are coming, cancel, or ask for another time."
    body = {"booking": f"A calendar invite is attached. Open it to add this to your calendar.\n\n{page}",
            "change": f"The attached invite moves the event in your calendar.\n\n{page}",
            "cancel": "The attached update removes the event from your calendar.",
            "reminder": page,
            "kept": "The time you asked for is not possible. You can ask for another one on your appointment page."}[send.kind]
    when = nice_time(a.starts_at, zone)
    m = _message(account, send, biz.name, f"Your appointment with {biz.name} {state}: {when.partition(' (')[0]}", "notice",
                 heading=f"Your appointment {state}",
                 lines=[f"{'This was your' if send.kind == 'cancel' else 'Here are the details of your'} appointment with {biz.name}.",
                        f"What: {a.service_name}", f"When: {when}", f"Length: {_length(a)}",
                        *(f"Where: {_line(x)}" for x in [biz.address] if x)],
                 body=body, url=appointment_url(a), button="Open appointment", contact=biz.email)
    if send.kind not in ("reminder", "kept"):
        cancel = send.kind == "cancel"
        method = "CANCEL" if cancel else "REQUEST"
        _attach_request(m, calendar_file(a, account, biz, cancel), method)
    return m
