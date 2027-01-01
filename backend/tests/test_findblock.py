"""The command that finds what a spam filter stops. No real email or inbox is used."""
from datetime import timedelta
from uuid import uuid4

import pytest

from app import bounces, findblock
from app.bounces import Bounce, apply
from app.cli import main
from app.db import system_session
from app.models import SmtpAccount
from app.sender import run_account
from app.timeutil import now


class Box:
    """An inbox that gets a bounce for one of the emails."""
    def __init__(self, server, bad):
        self.sent, self.bad = server.messages[1:], bad

    def logout(self):
        pass

    def uid(self, command, *rest):
        if command == "FETCH":
            words = b"The following address(es) failed:\r\n\r\n  x@example.org\r\n    Message discarded as high-probability spam\r\n"
            return "OK", [(b"1", b'Content-Type: multipart/report; boundary="b"\r\n\r\n--b\r\nContent-Type: text/plain\r\n\r\n' + words
                           + b"--b\r\nContent-Type: message/rfc822\r\n\r\n" + self.sent[int(rest[0]) - 1][1] + b"\r\n--b--\r\n"), b")"]
        if rest == ("ALL",):
            return "OK", [b" ".join(str(n + 1).encode() for n in range(len(self.sent)))]
        return "OK", [str(self.bad).encode() if len(self.sent) == self.bad else b""]


@pytest.mark.parametrize("bad", [1, 2, 0])
def test_it_stops_at_the_first_email_that_comes_back(tenant, smtp, monkeypatch, capsys, bad):
    service = tenant.http.post("/api/services", json={"name": "Haircut", "minutes": 30}).json()["id"]
    assert tenant.http.post("/api/appointments", json={
        "key": uuid4().hex, "service_id": service, "start": (now() + timedelta(days=4)).isoformat(), "smtp_account_id": str(tenant.account),
        "client_name": "Ravi", "client_email": "x@example.org"}).status_code == 200
    run_account(tenant.account)
    assert main(["find-block"]) == 1 and len(smtp.messages) == 1  # nothing came back yet
    apply(tenant.id, Bounce(next(x.id for x in tenant.sends() if x.kind == "booking"), "soft", "5.0.0"))
    with system_session() as s:
        s.get_one(SmtpAccount, tenant.account).imap_host = "mail.example.org"
        s.commit()
    monkeypatch.setattr(bounces, "open_inbox", lambda account: Box(smtp, bad))
    monkeypatch.setattr(findblock.time, "sleep", lambda seconds: None)
    used = tenant.usage()
    assert main(["find-block"]) == 0
    out = capsys.readouterr().out
    assert len(smtp.messages) == 1 + (bad or 2) and tenant.usage() == used
    assert (f"stopped at step {bad}" in out and "high-probability spam" in out) if bad else "neither came back" in out
    assert "smtp-secret-pw" not in out
    has_file = [b"BEGIN:VCALENDAR" in m[1] for m in smtp.messages[1:]]
    assert has_file == [False, True][:bad or 2]
