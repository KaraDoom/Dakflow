import json
from functools import lru_cache
from pathlib import Path

from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    environment: str = "development"
    database_url: str
    migration_database_url: str = ""
    redis_url: str = "redis://localhost:6379/0"
    # Comma-separated Fernet keys. The first encrypts; all of them can decrypt, which allows rotation.
    encryption_keys: str
    link_signing_key: str
    public_url: str = "http://localhost:3000"
    plans_file: str = str(Path(__file__).parent.parent / "settings" / "plans.json")

    # Clivoy's own messages (password links, new applications, warnings).
    system_smtp_host: str = "localhost"
    system_smtp_port: int = 1025
    system_smtp_security: str = "none"  # none | starttls | ssl
    system_smtp_username: str = ""
    system_smtp_password: str = ""
    system_from_email: str = "clivoy@example.com"
    admin_notify_email: str = "admin@example.com"

    # Inbox that receives domain-check emails, so DKIM can be read from a real delivery.
    check_inbox_email: str = ""
    check_inbox_imap_host: str = ""
    check_inbox_imap_port: int = 993
    check_inbox_username: str = ""
    check_inbox_password: str = ""
    # The name that inbox's server writes at the start of Authentication-Results. Only its results are trusted.
    check_inbox_auth_server: str = ""
    # Off only for a test copy, whose mail server cannot check senders. Refused in production.
    sender_checks: bool = True

    # Cloudflare Turnstile, the CAPTCHA on public booking pages. In production, booking pages
    # stay closed until both keys are set.
    turnstile_site_key: str = ""
    turnstile_secret_key: str = ""

    # The accounts that businesses can connect. Each is offered once its two keys are set.
    google_client_id: str = ""
    google_client_secret: str = ""
    microsoft_client_id: str = ""
    microsoft_client_secret: str = ""
    zoom_client_id: str = ""
    zoom_client_secret: str = ""
    # A server that plays Google, Microsoft and Zoom in local tests. Refused in production.
    outside_test_url: str = ""

    # Only for local testing with Mailpit. Refused in production.
    allow_private_smtp: bool = False

    @property
    def production(self) -> bool:
        return self.environment == "production"

    @property
    def check_inbox_ready(self) -> bool:
        return bool(self.check_inbox_email and self.check_inbox_imap_host and self.check_inbox_auth_server)

    @property
    def captcha_ready(self) -> bool:
        return bool(self.turnstile_site_key and self.turnstile_secret_key) or not self.production

    @model_validator(mode="after")
    def check_production(self):
        if self.production:
            if self.allow_private_smtp:
                raise ValueError("ALLOW_PRIVATE_SMTP must be off in production")
            if self.outside_test_url:
                raise ValueError("OUTSIDE_TEST_URL must be empty in production")
            if not self.sender_checks:
                raise ValueError("SENDER_CHECKS must be on in production")
            if not self.public_url.startswith("https://"):
                raise ValueError("PUBLIC_URL must start with https:// in production")
            if self.system_smtp_security == "none":
                raise ValueError("SYSTEM_SMTP_SECURITY must be starttls or ssl in production")
            if len(self.link_signing_key) < 32:
                raise ValueError("LINK_SIGNING_KEY must be at least 32 characters")
        return self


@lru_cache
def settings() -> Settings:
    return Settings()


@lru_cache
def plans() -> dict:
    return json.loads(Path(settings().plans_file).read_text())


def limits() -> dict:
    return plans()["limits"]


def plan(code: str) -> dict | None:
    return next((p for p in plans()["plans"] if p["code"] == code), None)
