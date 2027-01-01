from uuid import UUID

from celery import Celery

from .config import settings

celery = Celery("clivoy", broker=settings().redis_url)
celery.conf.update(
    task_ignore_result=True, timezone="Asia/Kolkata", broker_connection_retry_on_startup=True,
    worker_prefetch_multiplier=1, task_time_limit=600,
    beat_schedule={
        "queue": {"task": "app.tasks.tick", "schedule": 10, "options": {"expires": 9}},
        "announcements": {"task": "app.tasks.announcements", "schedule": 10, "options": {"expires": 9}},
        "stuck": {"task": "app.tasks.stuck", "schedule": 120, "options": {"expires": 100}},
        "bounces": {"task": "app.tasks.bounces", "schedule": 300, "options": {"expires": 280}},
        "probes": {"task": "app.tasks.probes", "schedule": 60, "options": {"expires": 50}},
        "checks": {"task": "app.tasks.checks", "schedule": 600, "options": {"expires": 500}},
        "daily_limits": {"task": "app.tasks.daily_limits", "schedule": 3600, "options": {"expires": 3000}},
        "events": {"task": "app.tasks.events", "schedule": 120, "options": {"expires": 100}},
        "outside": {"task": "app.tasks.outside", "schedule": 30, "options": {"expires": 25}},
        "warnings": {"task": "app.tasks.warnings", "schedule": 600, "options": {"expires": 500}},
    },
)


@celery.task
def tick():
    from .sender import due_accounts
    for account_id in due_accounts():
        send_account.apply_async([str(account_id)], expires=60)


@celery.task
def send_account(account_id: str):
    from .sender import run_account
    wait = run_account(UUID(account_id))
    if wait is not None:
        send_account.apply_async([account_id], countdown=wait)


# One email each time, so that our own mail server is not flooded.
@celery.task
def announcements():
    from .announce import send_next
    send_next()


@celery.task
def stuck():
    from . import announce
    from .sender import drop_expired_proposals, drop_late_reminders, mark_stuck
    mark_stuck()
    announce.mark_stuck()
    drop_late_reminders()
    drop_expired_proposals()


@celery.task
def events():
    from .events import send_reminders
    for account_id in send_reminders():
        send_account.apply_async([str(account_id)], expires=60)


@celery.task
def outside():
    from .outside import due
    for id in due():
        sync_appointment.apply_async([str(id)], expires=60)


@celery.task
def sync_appointment(id: str):
    from .outside import sync
    if sync(UUID(id)):
        from .api.appointments import start_sending
        start_sending(UUID(id))


@celery.task
def bounces():
    from .bounces import inbox_accounts
    for account_id in inbox_accounts():
        bounce_inbox.apply_async([str(account_id)], expires=280)


@celery.task
def bounce_inbox(account_id: str):
    from .bounces import poll_account
    poll_account(UUID(account_id))


@celery.task
def probes():
    from .domaincheck import read_checks
    read_checks()


@celery.task
def checks():
    from .domaincheck import due_checks
    for account_id in due_checks():
        check_address.apply_async([str(account_id)], expires=500)


@celery.task
def check_address(account_id: str):
    from .domaincheck import recheck
    recheck(UUID(account_id))


@celery.task
def daily_limits():
    from .pace import review_limits
    review_limits()


@celery.task
def warnings():
    from .sender import usage_warnings
    for email, name, left in usage_warnings():
        system_email.delay(email, "Your Clivoy emails are running low",
                           f"Hello {name},\n\nYou have {left} emails left this month. When they run out, new emails "
                           f"will stop until your next plan month.\n\nTo add extra emails, contact us: "
                           f"{settings().public_url}/contact\n")


# Safe to retry: these are our own notices, not customers' emails, and are never counted.
@celery.task(autoretry_for=(OSError,), retry_backoff=60, max_retries=5)
def system_email(to: str, subject: str, body: str):
    from .services import send_own
    send_own(to, subject, body)
