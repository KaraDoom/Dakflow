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


def _calendar(method: str, uid: str, title: str, name: str, email: str, lines: list[str]) -> str:
    organizer = _line(name).replace('"', "")
    return "\r\n".join(map(_fold, [
        "BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//Clivoy//Clivoy//EN", "CALSCALE:GREGORIAN", f"METHOD:{method}", "BEGIN:VEVENT",
        f"UID:{uid}@clivoy", f"DTSTAMP:{_stamp(now())}", f"SUMMARY:{_ics_text(title)}",
        f'ORGANIZER;CN="{organizer}":mailto:{email}', *lines, "END:VEVENT", "END:VCALENDAR"])) + "\r\n"


def _attach_request(m: EmailMessage, ics: str, method: str) -> None:
    """A meeting request goes in twice with the same type and method: mail apps with a calendar read the part inside
    the message, others open the file."""
    m.add_alternative(ics, subtype="calendar", params={"method": method})
    m.add_attachment(ics, subtype="calendar", filename="invite.ics", params={"method": method, "name": "invite.ics"})


def place_line(i: Invitation) -> str:
    """Where the event is, without the link, which only guests who say yes get."""
    return {"video": "Online", "phone": "By phone", "both": f"{_line(i.place)}, or online"}.get(i.mode, _line(i.place))


def join_lines(i: Invitation) -> list[str]:
    """How to join, for guests who are coming."""
    lines = [f"Join online: {i.link}" if i.link else "The link follows later."] if i.mode in ("video", "both") else []
    return [f"Call {_line(i.phone)}"] if i.mode == "phone" and i.phone else lines


def event_file(i: Invitation, name: str, email: str, cancel: bool = False, joining: bool = False) -> str:
    """Guests reply on the page, not in their calendar, so this only adds the event. An invitation without an end time
    gets none, because a made-up one would be wrong."""
    place = i.link if joining and i.link and i.mode == "video" else place_line(i)
    about = " ".join([*(join_lines(i) if joining else []), "See the invitation and reply: " + invitation_url(i)])
    return _calendar("CANCEL" if cancel else "PUBLISH", str(i.id), i.title, name, email, [
        f"DTSTART:{_stamp(i.starts_at)}", *([f"DTEND:{_stamp(i.ends_at)}"] if i.ends_at else []),
        f"SEQUENCE:{i.sequence}", f"STATUS:{'CANCELLED' if cancel else 'CONFIRMED'}", f"LOCATION:{_ics_text(place)}",
        f"DESCRIPTION:{_ics_text(about)}", f"URL:{invitation_url(i)}"])


def _attach_calendar(m: EmailMessage, ics: str, method: str, name: str) -> None:
    """Some mail apps read the part inside the message, others the attached file. This is how Google Calendar does it.
    Spam filters distrust plain text that is hidden in Base64, so that is used only where the text needs it."""
    m.add_alternative(ics, subtype="calendar", params={"method": method})
    m.add_attachment(ics.encode(), maintype="application", subtype="ics", cte="7bit" if ics.isascii() else "base64",
                     filename=name, params={"name": name})


def way_lines(a: Appointment, biz: Business) -> tuple[str, list[str]]:
    """Where the meeting is, in one line for a calendar, and how to take part, for an email. Nothing that a visitor
    typed is in here: not their phone number and not their address."""
    w = a.way
    if w["kind"] == "phone":
        number = w.get("phone") or biz.phone
        text = f"Phone call. Call us at {_line(number)}." if w["caller"] == "client" else "Phone call. We will call you."
        return text.rstrip("."), [f"How: {text}"]
    if w["kind"] == "video":
        # The link is only in the email: a mail server sent invites with a web address in the calendar file back as spam.
        return "Video call", [f"Video call: {w['link']}"] if w["link"] else ["How: Video call. We will send you the link before it starts."]
    if w["kind"] == "client_place":
        return "At your address", ["Where: At your address"]
    place = _line(w.get("address") or biz.address)
    return place, [f"Where: {place}"] if place else []


def calendar_file(a: Appointment, biz: Business, name: str, email: str, to: str, cancel: bool = False) -> str:
    """A meeting request between two people, or its cancellation (RFC 5546). The same UID with a higher SEQUENCE
    moves or removes the event that is already in the calendar. Each person gets a file that names only themselves."""
    place = way_lines(a, biz)[0]
    # The client's name is what a visitor typed, so the address stands in its place.
    guest = f'ATTENDEE;CUTYPE=INDIVIDUAL;ROLE=REQ-PARTICIPANT;PARTSTAT=NEEDS-ACTION;RSVP={"FALSE" if cancel else "TRUE"};CN="{to}":mailto:{to}'
    about = "This appointment is cancelled." if cancel else "To cancel or ask for another time, use the button in our email." if to == a.client_email else "Our email says how to take part."
    return _calendar("CANCEL" if cancel else "REQUEST", str(a.id), f"{a.service_name} with {biz.name}", name, email, [
        guest, f"DTSTART:{_stamp(a.starts_at)}", f"DTEND:{_stamp(a.ends_at)}", f"CREATED:{_stamp(a.created_at)}",
        f"LAST-MODIFIED:{_stamp(now())}", f"SEQUENCE:{a.sequence}", f"STATUS:{'CANCELLED' if cancel else 'CONFIRMED'}", "TRANSP:OPAQUE",
        *([f"LOCATION:{_ics_text(place)}"] if place else []), f"DESCRIPTION:{_ics_text(about)}"])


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
    if send.invitation_id:
        return _event(s, account, send, biz)

    if send.mailing_id:
        letter = s.get_one(Mailing, send.mailing_id)
        return _message(account, send, biz.name, letter.subject, "notice", heading=letter.subject, lines=[], body=letter.body,
                        url=letter.url, button="Choose a time", contact=biz.email, address=_line(biz.address))

    return _appointment(s, account, send, biz)


STATES = {"booking": ("appointment", "is confirmed"), "asked": ("booking request", "has arrived"), "declined": ("booking request", "was not accepted"),
          "change": ("appointment", "has changed"), "cancel": ("appointment", "is cancelled"), "reminder": ("appointment", "is coming up"),
          "kept": ("appointment", "stays at the same time")}


def _appointment(s, account: SmtpAccount, send: Send, biz: Business) -> EmailMessage:
    a = s.get_one(Appointment, send.appointment_id)
    client, over = send.to_email == a.client_email, send.kind in ("cancel", "declined")
    page = "On your appointment page you can tell us that you are coming, cancel, or ask for another time." if client else ""
    body = {"booking": f"A calendar invite is attached. Open it to add this to your calendar.\n\n{page}",
            "change": f"The attached invite updates the event in your calendar.\n\n{page}",
            "cancel": "The attached update removes the event from your calendar.",
            "asked": "This is not booked yet. We will email you when it is accepted.", "declined": "", "reminder": page,
            "kept": "The time you asked for is not possible. You can ask for another one on your appointment page."}[send.kind].strip()
    if send.kind in ("cancel", "declined", "change") and a.message:
        body = f"{a.message}\n\n{body}".strip()
    when, other = nice_time(a.starts_at, biz.timezone), []
    # A call can be between two places with different clocks. The zone is picked from a list, not typed.
    if client and a.client_zone not in ("", biz.timezone) and a.way["kind"] in ("phone", "video"):
        when, other = nice_time(a.starts_at, a.client_zone), [f"Our time: {when}"]
    price = [f"Price: {money(a.price, a.currency)}"] if a.price and client and not over else []
    about = {"cancel": "This was your appointment", "asked": "You asked for this appointment", "declined": "You asked for this appointment"}.get(
        send.kind, "Here are the details of your appointment")
    what, state = STATES[send.kind]
    m = _message(account, send, biz.name, f"Your {what} with {biz.name} {state}: {when.partition(' (')[0]}", "notice", heading=f"Your {what} {state}",
                 lines=[f"{about} with {biz.name}.", f"What: {a.service_name}", f"When: {when}", *other, f"Length: {_length(a)}",
                        *([] if over else way_lines(a, biz)[1]), *price],
                 body=body, url=appointment_url(a) if client else "", button="Open appointment", contact=biz.email)
    if send.kind in ("booking", "change", "cancel"):
        cancel = send.kind == "cancel"
        _attach_request(m, calendar_file(a, biz, account.from_name, account.from_email, send.to_email, cancel), "CANCEL" if cancel else "REQUEST")
    return m


def _event(s, account: SmtpAccount, send: Send, biz: Business) -> EmailMessage:
    i = s.get_one(Invitation, send.invitation_id)
    heading = {"invitation": i.title, "event_remind": f"Coming up: {i.title}", "event_change": f"Changed: {i.title}",
               "event_cancel": f"Cancelled: {i.title}", "event_place": f"You have a place: {i.title}"}[send.kind]
    subject = f"Invitation: {i.title}" if send.kind == "invitation" else heading
    cancel, joining = send.kind == "event_cancel", send.kind in ("event_remind", "event_change", "event_place")
    when = nice_time(i.starts_at, i.timezone)
    if i.ends_at:
        when = f"{when}, until {nice_time(i.ends_at, i.timezone)}"
    lines = [when, place_line(i), *(join_lines(i) if joining else [])]
    if send.kind == "invitation" and i.reply_by:
        lines.append(f"Please reply by {nice_time(i.reply_by, i.timezone)}")
    body = i.message if send.kind == "invitation" else send.message
    m = _message(account, send, biz.name, subject, "notice", heading=heading, lines=lines, body=body, url="" if cancel else invitation_url(i),
                 button="See the invitation and reply" if send.kind == "invitation" else "See the invitation", contact=biz.email)
    _attach_calendar(m, event_file(i, account.from_name, account.from_email, cancel, joining), "CANCEL" if cancel else "PUBLISH", "invitation.ics")
    return m
