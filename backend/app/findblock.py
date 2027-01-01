"""python -m app.cli find-block
Finds what a spam filter stops. Takes the last appointment or invitation email that came back and sends it again to the
same address: first without its calendar file, and with it only if the first one did not come back.
It is run by hand, uses the saved email account, and never shows its password. Clivoy does not count these emails."""
import re
import time
from email import message_from_bytes, policy
from email.message import EmailMessage
from email.utils import make_msgid
from uuid import uuid4

from sqlalchemy import select

from . import bounces, messages, sender
from .db import system_session
from .mime import MAIL
from .models import Send, SmtpAccount


def _new_id(account) -> str:
    return make_msgid(domain=account.from_email.split("@")[1])


def _without_calendar(account, full: bytes) -> tuple[str, bytes]:
    m, old = EmailMessage(policy=MAIL), message_from_bytes(full, policy=MAIL)
    for k, v in old.items():
        if not k.lower().startswith(("content-", "mime-", "message-id", "x-clivoy")):
            m[k] = v
    m["Message-ID"] = _new_id(account)
    m.set_content(old.get_body(("plain",)).get_content())
    m.add_alternative(old.get_body(("html",)).get_content(), subtype="html")
    return m["Message-ID"], m.as_bytes(policy=MAIL)


def _whole(account, full: bytes) -> tuple[str, bytes]:
    """The exact bytes, with new ids: a bounce of this copy must not touch the real email's record."""
    new = _new_id(account)
    data = re.sub(rb"(?m)^Message-ID: .*\r$", b"Message-ID: " + new.encode() + b"\r", full, count=1)
    return new, re.sub(rb"(?m)^X-Clivoy-ID: .*\r$", b"X-Clivoy-ID: " + str(uuid4()).encode() + b"\r", data, count=1)


def _newest(account) -> int:
    box = bounces.open_inbox(account)
    try:
        return max(map(int, (box.uid("SEARCH", "ALL")[1][0] or b"").split()), default=0)
    finally:
        box.logout()


def _returned(account, after: int, message_id: str) -> str:
    """The reason, if this email came back. Only messages from a mail server are opened, and nothing is changed."""
    box = bounces.open_inbox(account)
    try:
        found = (box.uid("SEARCH", "UID", f"{after + 1}:*", "FROM", "mailer-daemon")[1][0] or b"").split()
        for uid in (u for u in found if int(u) > after):
            raw = b"".join(p[1] for p in box.uid("FETCH", uid.decode(), "(BODY.PEEK[])")[1] if isinstance(p, tuple))
            if message_id.strip("<>").encode() in raw:
                return bounces._words(message_from_bytes(raw, policy=policy.default)) or "no reason given"
        return ""
    finally:
        box.logout()


def run() -> int:
    with system_session() as s:
        x = s.scalar(select(Send).where(Send.bounced_at.is_not(None), Send.kind.in_(["booking", "change", "invitation"]))
                     .order_by(Send.bounced_at.desc()).limit(1))
        if not x:
            print("No returned appointment or invitation was found. Nothing was sent.")
            return 1
        account = s.get_one(SmtpAccount, x.smtp_account_id)
        if account.deleted_at or not account.imap_host:
            print("The email account was removed, or its bounce inbox is not connected. Nothing was sent.")
            return 1
        full, to = messages.build(s, account, x), x.to_email
        s.expunge(account)
    steps = [
        ("Without the .ics file", lambda: _without_calendar(account, full), "the words or design of the email, not the .ics file."),
        ("With the .ics file", lambda: _whole(account, full), "the .ics file."),
    ]
    print(f"Sending from {account.from_email} through {account.host}. This takes up to 5 minutes.", flush=True)
    for n, (name, make, cause) in enumerate(steps, 1):
        before, (message_id, data) = _newest(account), make()
        server = sender.connect(account)
        try:
            r = sender.transmit(server, account.from_email, to, data)
        finally:
            server.close()
        print(f"{n}. {name}: {r.kind} {r.code or ''} {r.response}", flush=True)
        why = r.response if r.kind != "accepted" else ""
        for _ in range(12 if r.kind == "accepted" else 0):
            time.sleep(10)
            why = _returned(account, before, message_id)
            if why:
                break
        if r.kind != "accepted" or why:
            print(f"   Refused or returned: {why}\nRESULT: stopped at step {n}. The cause is {cause}")
            return 0
        print("   Not returned after 2 minutes.", flush=True)
    print("RESULT: neither came back. Look in the recipient's inbox and spam folder to see if both arrived.")
    return 0
