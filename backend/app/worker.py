"""Background automation worker for recurring invoices and payment reminders.

Run as a separate container/process. Redis coordinates multiple worker replicas;
database row locks and unique constraints remain the final idempotency boundary.
"""
import logging
import signal
import time
from datetime import date

import redis
from sqlalchemy import and_

from . import config
from .db import SessionLocal
from .models import Company, Recurring, User
from .routers.finance import generate_recurring_document, process_due_reminders

logging.basicConfig(
    level=getattr(logging, config.__import__("os").getenv("LOG_LEVEL", "INFO").upper(), logging.INFO),
    format="%(asctime)s %(levelname)s %(name)s %(message)s",
)
logger = logging.getLogger("nova.automation")
running = True


def stop(*_args):
    global running
    running = False


def acquire(redis_client, key, ttl=55):
    try:
        return bool(redis_client.set(key, "1", nx=True, ex=ttl))
    except redis.RedisError:
        logger.exception("Redis lock acquisition failed for %s", key)
        return False


def find_operator(db, company_id):
    return (db.query(User)
            .filter(User.company_id == company_id, User.role.in_(("owner", "admin")))
            .order_by(User.id.asc()).first())


def run_recurring_jobs(redis_client, today):
    with SessionLocal() as db:
        due = (db.query(Recurring.id, Recurring.next_date)
               .filter(Recurring.active.is_(True), Recurring.next_date <= today)
               .order_by(Recurring.next_date.asc(), Recurring.id.asc()).all())
    for recurring_id, scheduled_date in due:
        key = f"nova:automation:recurring:{recurring_id}:{scheduled_date.isoformat()}"
        if not acquire(redis_client, key):
            continue
        with SessionLocal() as db:
            try:
                schedule = (db.query(Recurring)
                            .filter(Recurring.id == recurring_id)
                            .with_for_update().first())
                if not schedule or not schedule.active or not schedule.next_date or schedule.next_date > today:
                    db.rollback()
                    continue
                operator = find_operator(db, schedule.company_id)
                if not operator:
                    logger.error("No owner/admin available for recurring schedule %s", recurring_id)
                    db.rollback()
                    continue
                document, created = generate_recurring_document(db, operator, schedule, today)
                if document:
                    db.commit()
                    if created:
                        logger.info("Generated recurring document %s for schedule %s",
                                    document.id, recurring_id)
                else:
                    db.rollback()
            except Exception:
                db.rollback()
                logger.exception("Recurring schedule %s failed", recurring_id)


def run_reminder_jobs(redis_client, today):
    with SessionLocal() as db:
        company_ids = [row[0] for row in db.query(Company.id).order_by(Company.id.asc()).all()]
    for company_id in company_ids:
        key = f"nova:automation:reminders:{company_id}:{today.isoformat()}"
        if not acquire(redis_client, key, ttl=23 * 60 * 60):
            continue
        with SessionLocal() as db:
            try:
                operator = find_operator(db, company_id)
                if not operator:
                    logger.warning("No owner/admin available for reminder company %s", company_id)
                    db.rollback()
                    continue
                created = process_due_reminders(db, operator, today)
                db.commit()
                if created:
                    logger.info("Created %s reminder(s) for company %s", len(created), company_id)
            except Exception:
                db.rollback()
                logger.exception("Reminder automation failed for company %s", company_id)


def main():
    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    client = redis.Redis.from_url(config.REDIS_URL, decode_responses=True)
    client.ping()
    logger.info("NOVA automation worker started")
    while running:
        today = date.today()
        try:
            run_recurring_jobs(client, today)
            run_reminder_jobs(client, today)
        except Exception:
            logger.exception("Automation cycle failed")
        for _ in range(30):
            if not running:
                break
            time.sleep(1)
    client.close()
    logger.info("NOVA automation worker stopped")


if __name__ == "__main__":
    main()
