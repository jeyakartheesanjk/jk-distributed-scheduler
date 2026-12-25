import uuid
import socket
import threading
import random
from sqlalchemy import text
from .db import SessionLocal
from .models import Job
from .tasks import TASKS
from .wake import Listener

WORKER_ID = f"{socket.gethostname()}-{uuid.uuid4()}"
LEASE_SECONDS = 30
POLL_SECONDS = 2

def claim_one():
    with SessionLocal.begin() as session:
        row = session.execute(text("""
            SELECT id
            FROM jobs
            WHERE status IN ('queued', 'retry_wait')
              AND run_at <= NOW()
            ORDER BY run_at, created_at
            FOR UPDATE SKIP LOCKED
            LIMIT 1
        """)).first()

        if row is None:
            return None

        job_id = row[0]
        session.execute(text("""
            UPDATE jobs
            SET status = 'running',
                attempts = attempts + 1,
                lease_owner = :owner,
                lease_expires_at =
                    NOW() + (:lease_seconds * INTERVAL '1 second'),
                updated_at = NOW()
            WHERE id = :job_id
        """), {
            "owner": WORKER_ID,
            "lease_seconds": LEASE_SECONDS,
            "job_id": job_id,
        })
        return job_id

def heartbeat(job_id, stop_event):
    while not stop_event.wait(LEASE_SECONDS / 3):
        with SessionLocal.begin() as session:
            result = session.execute(text("""
                UPDATE jobs
                SET lease_expires_at =
                    NOW() + (:lease_seconds * INTERVAL '1 second'),
                    updated_at = NOW()
                WHERE id = :job_id
                  AND status = 'running'
                  AND lease_owner = :owner
            """), {
                "lease_seconds": LEASE_SECONDS,
                "job_id": job_id,
                "owner": WORKER_ID,
            })
            if result.rowcount != 1:
                print(f"Lease lost: {job_id}")
                return

def retry_delay(attempt):
    base = 2
    maximum = 300
    return min(base * (2 ** max(attempt - 1, 0)), maximum) + random.uniform(0, 1)

def mark_success(job_id):
    with SessionLocal.begin() as session:
        result = session.execute(text("""
            UPDATE jobs
            SET status = 'succeeded',
                lease_owner = NULL,
                lease_expires_at = NULL,
                last_error = NULL,
                updated_at = NOW()
            WHERE id = :job_id
              AND status = 'running'
              AND lease_owner = :owner
        """), {"job_id": job_id, "owner": WORKER_ID})
        return result.rowcount == 1

def mark_failure(job_id, attempts, max_attempts, error):
    delay = retry_delay(attempts)
    next_status = "retry_wait" if attempts < max_attempts else "dead"
    with SessionLocal.begin() as session:
        session.execute(text("""
            UPDATE jobs
            SET status = CAST(:status AS job_status),
                run_at = CASE
                    WHEN CAST(:status AS job_status) = 'retry_wait'
                    THEN NOW() + (:delay * INTERVAL '1 second')
                    ELSE run_at
                END,
                lease_owner = NULL,
                lease_expires_at = NULL,
                last_error = :error,
                updated_at = NOW()
            WHERE id = :job_id
              AND status = 'running'
              AND lease_owner = :owner
        """), {
            "status": next_status,
            "delay": delay,
            "error": error[:4000],
            "job_id": job_id,
            "owner": WORKER_ID,
        })

def execute_job(job_id):
    with SessionLocal() as session:
        job = session.get(Job, job_id)
        if job is None or job.lease_owner != WORKER_ID:
            return
        task_name = job.task_name
        payload = dict(job.payload)
        attempts = job.attempts
        max_attempts = job.max_attempts

    print(f"Claimed {job_id} ({task_name}, attempt {attempts})")
    handler = TASKS.get(task_name)
    if handler is None:
        mark_failure(
            job_id, attempts, max_attempts,
            f"Unknown task handler: {task_name}"
        )
        return

    payload["_attempt"] = attempts
    stop_event = threading.Event()
    beat = threading.Thread(
        target=heartbeat,
        args=(job_id, stop_event),
        daemon=True,
    )
    beat.start()

    try:
        result = handler(payload)
        print(f"Job {job_id}: {result}")
        if not mark_success(job_id):
            print(f"Could not acknowledge {job_id}; lease may be lost")
    except Exception as exc:
        print(f"Job {job_id} failed: {exc}")
        mark_failure(job_id, attempts, max_attempts, str(exc))
    finally:
        stop_event.set()
        beat.join(timeout=2)

def run_worker():
    print(f"Worker started: {WORKER_ID}")
    listener = Listener()
    while True:
        job_id = claim_one()
        if job_id is None:
            listener.wait(POLL_SECONDS)
            continue
        execute_job(job_id)

if __name__ == "__main__":
    run_worker()
