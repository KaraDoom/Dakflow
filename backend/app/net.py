"""Connections to servers that customers type in.

The name is looked up once, every address is checked, and the connection goes to that exact
address. A later DNS change therefore cannot redirect DakFlow to an internal machine.
"""
import imaplib
import ipaddress
import smtplib
import socket
import ssl
from urllib.parse import urlsplit

from .config import settings
from .errors import Problem

SMTP_PORTS = {465, 587, 2525}
IMAP_PORTS = {993}
TIMEOUT = 25


def safe_address(host: str, port: int, allowed_ports: set[int]) -> str:
    local_test = settings().allow_private_smtp
    if port not in allowed_ports and not local_test:
        raise Problem(f"Use port {' or '.join(map(str, sorted(allowed_ports)))}.", field="port")
    try:
        found = {i[4][0] for i in socket.getaddrinfo(host, port, socket.AF_INET, socket.SOCK_STREAM)}
    except (socket.gaierror, UnicodeError):
        raise Problem("That server name was not found. Check the spelling.", field="host")
    for address in found:
        ip = ipaddress.ip_address(address)
        if not local_test and (not ip.is_global or ip.is_multicast):
            raise Problem("That server is on a private network, which is not allowed.", field="host")
    return sorted(found)[0]


def _tls() -> ssl.SSLContext:
    return ssl.create_default_context()


class PinnedSMTP(smtplib.SMTP):
    """Connects to a checked address while still verifying the certificate for the real name."""

    def __init__(self, host: str, port: int, security: str):
        self._address = safe_address(host, port, SMTP_PORTS)
        self._security = security
        if security == "none" and not settings().allow_private_smtp:
            raise Problem("An encrypted connection is required.", field="security")
        super().__init__(host, port, local_hostname=urlsplit(settings().public_url).hostname, timeout=TIMEOUT)
        if security == "starttls":
            self.ehlo()
            self.starttls(context=_tls())

    def _get_socket(self, host, port, timeout):
        sock = socket.create_connection((self._address, port), timeout)
        return _tls().wrap_socket(sock, server_hostname=host) if self._security == "ssl" else sock


class PinnedIMAP(imaplib.IMAP4):
    def __init__(self, host: str, port: int):
        self._address = safe_address(host, port, IMAP_PORTS)
        super().__init__(host, port, timeout=TIMEOUT)

    def _create_socket(self, timeout):
        return _tls().wrap_socket(socket.create_connection((self._address, self.port), timeout),
                                  server_hostname=self.host)
