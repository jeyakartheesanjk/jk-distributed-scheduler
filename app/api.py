import uuid
from fastapi import FastAPI, HTTPException
from pydantic import AwareDatetime, BaseModel, Field
from .db import Base, engine, SessionLocal
from .models import Job
from .queue import enqueue
from .tasks import TASKS

app = FastAPI(title="JK Distributed Scheduler")
Base.metadata.create_all(bind=engine)

class EnqueueRequest(BaseModel):
    task_name: str
    payload: dict = Field(default_factory=dict)
    run_at: AwareDatetime | None = None
    max_attempts: int = Field(default=5, ge=1, le=20)

@app.post("/jobs", status_code=202)
def create_job(request: EnqueueRequest):
    if request.task_name not in TASKS:
        raise HTTPException(400, "Unknown task")
    job_id = enqueue(
        request.task_name, request.payload,
        request.run_at, request.max_attempts
    )
    return {"job_id": str(job_id), "status": "queued"}

@app.get("/jobs/{job_id}")
def get_job(job_id: uuid.UUID):
    with SessionLocal() as session:
        job = session.get(Job, job_id)
        if job is None:
            raise HTTPException(404, "Job not found")
        return {
            "id": str(job.id),
            "task_name": job.task_name,
            "status": job.status.value,
            "attempts": job.attempts,
            "run_at": job.run_at,
            "last_error": job.last_error,
        }
