from datetime import datetime, timezone
from .db import SessionLocal
from .models import Job, JobStatus
from .wake import notify

def enqueue(task_name, payload, run_at=None, max_attempts=5):
    now = datetime.now(timezone.utc)
    with SessionLocal.begin() as session:
        job = Job(
            task_name=task_name,
            payload=payload,
            status=JobStatus.QUEUED,
            run_at=run_at or now,
            attempts=0,
            max_attempts=max_attempts,
            created_at=now,
            updated_at=now,
        )
        session.add(job)
        session.flush()
        job_id = job.id
    notify()  # Only after the job is safely committed.
    return job_id
