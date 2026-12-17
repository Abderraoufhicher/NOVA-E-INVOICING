"""Background automation worker for recurring invoices and payment reminders.

Run as a separate container/process. Redis coordinates multiple worker replicas;
database row locks and unique constraints remain the final idempotency boundary.
"""
import logging
import os
import signal
import time
import uuid
from datetime import date, datetime, timedelta, timezone

import redis
from . import config
from .db import SessionLocal
from .models import Company, Recurring, User
from .services import company_today, local_today
from .routers.finance import generate_recurring_document, process_due_reminders

logging.basicConfig(
    level=getattr(logging, os.getenv("LOG_LEVEL", "INFO").upper(), logging.INFO),
    format="%(asctime)s %(levelname)s %(name)s %(message)s",
)
logger = logging.getLogger("nova.automation")
running = True


def stop(*_args):
    global running
    running = False


def acquire(redis_client, key, ttl=55):
    token = uuid.uuid4().hex
    try:
        return token if redis_client.set(key, token, nx=True, ex=ttl) else None
    except redis.RedisError:
        logger.exception("Redis lock acquisition failed for %s", key)
        return None


def extend_lock(redis_client, key, token, ttl):
    script = """
    if redis.call('get', KEYS[1]) == ARGV[1] then
      return redis.call('expire', KEYS[1], ARGV[2])
    end
    return 0
    """
    try:
        return bool(redis_client.eval(script, 1, key, token, ttl))
    except redis.RedisError:
        logger.exception("Redis lock extension failed for %s", key)
        return False


def find_operator(db, company_id):
    return (db.query(User)
            .filter(User.company_id == company_id, User.role.in_(("owner", "admin")))
            .order_by(User.id.asc()).first())


def run_recurring_jobs(redis_client, today=None):
    # Include tomorrow relative to UTC so tenants ahead of UTC are not missed.
    utc_today = today or datetime.now(timezone.utc).date()
    cutoff = utc_today + timedelta(days=1)
    with SessionLocal() as db:
        due = (db.query(Recurring.id, Recurring.next_date, Company.timezone)
               .join(Company, Company.id == Recurring.company_id)
               .filter(Recurring.active.is_(True), Recurring.next_date <= cutoff)
               .order_by(Recurring.next_date.asc(), Recurring.id.asc()).all())
    for recurring_id, scheduled_date, timezone_name in due:
        tenant_today = today or local_today(timezone_name)
        if scheduled_date > tenant_today:
            continue
        key = f"nova:automation:recurring:{recurring_id}:{scheduled_date.isoformat()}"
        token = acquire(redis_client, key)
        if not token:
            continue
        with SessionLocal() as db:
            try:
                schedule = (db.query(Recurring)
                            .filter(Recurring.id == recurring_id)
                            .with_for_update().first())
                if not schedule or not schedule.active or not schedule.next_date:
                    db.rollback()
                    continue
                company = db.get(Company, schedule.company_id)
                effective_today = today or company_today(company)
                if schedule.next_date > effective_today:
                    db.rollback()
                    continue
                operator = find_operator(db, schedule.company_id)
                if not operator:
                    logger.error("No owner/admin available for recurring schedule %s", recurring_id)
                    db.rollback()
                    extend_lock(redis_client, key, token, 15 * 60)
                    continue
                document, created = generate_recurring_document(db, operator, schedule, effective_today)
                if document:
                    db.commit()
                    if created:
                        logger.info("Generated recurring document %s for schedule %s",
                                    document.id, recurring_id)
                else:
                    db.rollback()
            except Exception:
                db.rollback()
                extend_lock(redis_client, key, token, 15 * 60)
                logger.exception("Recurring schedule %s failed; retry delayed for 15 minutes", recurring_id)


def run_reminder_jobs(redis_client, today=None):
    with SessionLocal() as db:
        companies = db.query(Company.id, Company.timezone).order_by(Company.id.asc()).all()
    for company_id, timezone_name in companies:
        tenant_today = today or local_today(timezone_name)
        key = f"nova:automation:reminders:{company_id}:{tenant_today.isoformat()}"
        token = acquire(redis_client, key, ttl=600)
        if not token:
            continue
        with SessionLocal() as db:
            try:
                operator = find_operator(db, company_id)
                if not operator:
                    logger.warning("No owner/admin available for reminder company %s", company_id)
                    db.rollback()
                    extend_lock(redis_client, key, token, 15 * 60)
                    continue
                created = process_due_reminders(db, operator, tenant_today)
                db.commit()
                # Run once per company-local day after success; failures use a short retry backoff.
                extend_lock(redis_client, key, token, 25 * 60 * 60)
                if created:
                    logger.info("Created %s reminder(s) for company %s", len(created), company_id)
            except Exception:
                db.rollback()
                extend_lock(redis_client, key, token, 5 * 60)
                logger.exception("Reminder automation failed for company %s; retry delayed", company_id)


def main():
    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    client = redis.Redis.from_url(config.REDIS_URL, decode_responses=True)
    client.ping()
    logger.info("NOVA automation worker started")
    while running:
        try:
            run_recurring_jobs(client)
            run_reminder_jobs(client)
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
