"""Cloudflare Turnstile check for public booking."""
import json
import logging
import urllib.parse
import urllib.request

from .config import settings
from .errors import Problem

log = logging.getLogger(__name__)
VERIFY_URL = "https://challenges.cloudflare.com/turnstile/v0/siteverify"


def _ask(token: str, ip: str) -> dict:
    body = urllib.parse.urlencode({"secret": settings().turnstile_secret_key, "response": token, "remoteip": ip}).encode()
    with urllib.request.urlopen(VERIFY_URL, body, timeout=8) as r:
        return json.load(r)


def check(token: str, ip: str) -> None:
    if not settings().turnstile_secret_key:
        if settings().captcha_ready:  # local testing only; production needs the keys
            return
        raise Problem("Online booking is closed for now.", 503)
    if not token:
        raise Problem("Tick the box that shows you are a person.", field="captcha")
    try:
        ok = _ask(token, ip).get("success") is True
    except (OSError, ValueError):
        log.exception("captcha service not reachable")
        raise Problem("We could not check that you are a person. Try again in a minute.", 503)
    if not ok:
        raise Problem("The check ran out. Do it again and press the button once more.", field="captcha")
