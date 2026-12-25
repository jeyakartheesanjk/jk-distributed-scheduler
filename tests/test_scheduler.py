"""Needs a throwaway database in TEST_DATABASE_URL. The jobs table is emptied."""
import os
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

import pytest

os.environ["DATABASE_URL"] = os.environ["TEST_DATABASE_URL"]

from fastapi.testclient import TestClient
from sqlalchemy import text

from app import reaper, worker
from app.api import app
from app.db import SessionLocal
from app.models import Job
from app.queue import enqueue

client = TestClient(app)


def sql(statement, **values):
    with SessionLocal.begin() as session:
        session.execute(text(statement), values)


def load(job_id):
    with SessionLocal() as session:
        return session.get(Job, job_id)


@pytest.fixture(autouse=True)
def empty_table():
    sql("TRUNCATE jobs")


def test_api_runs_a_job():
    reply = client.post("/jobs", json={"task_name": "slow_task", "payload": {"seconds": 0}})
    assert reply.status_code == 202
    worker.execute_job(worker.claim_one())
    assert client.get(f"/jobs/{reply.json()['job_id']}").json()["status"] == "succeeded"


def test_api_refuses_bad_requests():
    assert client.post("/jobs", json={"task_name": "os.system"}).status_code == 400
    assert client.post("/jobs", json={"task_name": "slow_task", "max_attempts": 0}).status_code == 422
    assert client.post("/jobs", json={"task_name": "slow_task", "run_at": "2030-01-01T00:00:00"}).status_code == 422
    assert client.get("/jobs/not-an-id").status_code == 422


def test_every_job_is_claimed_once():
    jobs = {enqueue("slow_task", {}) for _ in range(60)}
    with ThreadPoolExecutor(8) as pool:
        claimed = list(pool.map(lambda _: worker.claim_one(), range(80)))
    claimed = [job for job in claimed if job]
    assert len(claimed) == len(set(claimed)) and set(claimed) <= jobs
    while job := worker.claim_one():
        claimed.append(job)
    assert sorted(claimed) == sorted(jobs)


def test_delayed_job_waits():
    enqueue("slow_task", {}, run_at=datetime.now(timezone.utc) + timedelta(hours=1))
    assert worker.claim_one() is None


def test_retries_then_dead():
    job_id = enqueue("flaky_task", {"fail_until": 9}, max_attempts=2)
    worker.execute_job(worker.claim_one())
    assert load(job_id).status.value == "retry_wait"
    assert worker.claim_one() is None  # still backing off
    sql("UPDATE jobs SET run_at = NOW()")
    worker.execute_job(worker.claim_one())
    job = load(job_id)
    assert (job.status.value, job.attempts) == ("dead", 2)
    assert job.last_error == "Simulated failure on attempt 2"


def test_expired_lease_is_recovered_and_old_worker_cannot_finish(monkeypatch):
    job_id = enqueue("slow_task", {"seconds": 0})
    worker.claim_one()
    assert reaper.reap_expired() == []
    sql("UPDATE jobs SET lease_expires_at = NOW() - INTERVAL '1 second'")
    assert reaper.reap_expired() == [(job_id, "retry_wait")]
    sql("UPDATE jobs SET run_at = NOW()")
    old = worker.WORKER_ID
    monkeypatch.setattr(worker, "WORKER_ID", "another-worker")
    assert worker.claim_one() == job_id
    monkeypatch.setattr(worker, "WORKER_ID", old)
    assert worker.mark_success(job_id) is False
    assert load(job_id).lease_owner == "another-worker"


def test_works_without_redis(monkeypatch):
    import redis
    from app import wake
    monkeypatch.setattr(wake, "client", redis.Redis(port=1, socket_connect_timeout=1))
    enqueue("slow_task", {"seconds": 0})
    wake.Listener().wait(0.1)
    assert worker.claim_one()
