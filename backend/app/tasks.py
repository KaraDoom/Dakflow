from uuid import UUID

from celery import Celery

from .config import settings

celery = Celery("dakflow", broker=settings().redis_url)
celery.conf.update(
    task_ignore_result=True, timezone="Asia/Kolkata", broker_connection_retry_on_startup=True,
    worker_prefetch_multiplier=1, task_time_limit=600,
    beat_schedule={
        "queue": {"task": "app.tasks.tick", "schedule": 30, "options": {"expires": 25}},
        "stuck": {"task": "app.tasks.stuck", "schedule": 120, "options": {"expires": 100}},
        "bounces": {"task": "app.tasks.bounces", "schedule": 300, "options": {"expires": 280}},
        "probes": {"task": "app.tasks.probes", "schedule": 60, "options": {"expires": 50}},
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
    if run_account(UUID(account_id)):
        send_account.delay(account_id)


@celery.task
def stuck():
    from .sender import drop_expired_proposals, drop_late_reminders, mark_stuck
    mark_stuck()
    drop_late_reminders()
    drop_expired_proposals()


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
    from .domaincheck import poll_probes
    poll_probes()


@celery.task
def warnings():
    from .sender import usage_warnings
    for email, name, left in usage_warnings():
        system_email.delay(email, "Your DakFlow emails are running low",
                           f"Hello {name},\n\nYou have {left} emails left this month. When they run out, new emails "
                           f"will stop until your next plan month.\n\nTo add extra emails, contact us at "
                           f"{settings().support_email or settings().admin_notify_email}.\n")


# Safe to retry: these are our own notices, not customers' emails, and are never counted.
@celery.task(autoretry_for=(OSError,), retry_backoff=60, max_retries=5)
def system_email(to: str, subject: str, body: str):
    from .sysmail import deliver
    deliver(to, subject, body)
