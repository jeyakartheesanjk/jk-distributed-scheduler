import time
from sqlalchemy import text
from .db import SessionLocal

REAP_SECONDS = 5

def reap_expired():
    with SessionLocal.begin() as session:
        rows = session.execute(text("""
            UPDATE jobs
            SET status = CAST(CASE
                    WHEN attempts < max_attempts THEN 'retry_wait'
                    ELSE 'dead'
                END AS job_status),
                run_at = CASE
                    WHEN attempts < max_attempts
                    THEN NOW() + INTERVAL '2 seconds'
                    ELSE run_at
                END,
                lease_owner = NULL,
                lease_expires_at = NULL,
                last_error = COALESCE(last_error, 'Worker lease expired'),
                updated_at = NOW()
            WHERE status = 'running'
              AND lease_expires_at < NOW()
            RETURNING id, status
        """)).all()
        return [(row.id, row.status) for row in rows]

if __name__ == "__main__":
    print("Reaper started")
    while True:
        for job_id, status in reap_expired():
            print(f"Lease expired: {job_id} -> {status}")
        time.sleep(REAP_SECONDS)
