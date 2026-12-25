# JK Distributed Scheduler

A small distributed job scheduler for learning: FastAPI accepts jobs, PostgreSQL stores them, several workers run them, and a reaper recovers jobs from crashed workers. Redis is an optional wake-up signal.

It is a teaching project, not a replacement for Celery or Temporal. Jobs run **at least once**, so every task must be safe to run twice.

## Run it

You need Python 3.11 or newer (tested on 3.14) and Docker Desktop, running.

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
docker compose up -d
export DATABASE_URL="postgresql+psycopg://scheduler:local_dev_only@127.0.0.1:5432/jk_scheduler"
uvicorn app.api:app
```

Open more terminals. In each one, activate `.venv`, run the same `export` line, then start one of these:

```bash
python -m app.worker     # run this in two or three terminals
python -m app.reaper     # one is enough
```

**Port already in use?** If this computer already runs PostgreSQL or Redis, choose other ports and use them in every terminal:

```bash
PG_PORT=5433 REDIS_PORT=6380 docker compose up -d
export DATABASE_URL="postgresql+psycopg://scheduler:local_dev_only@127.0.0.1:5433/jk_scheduler"
export REDIS_URL="redis://127.0.0.1:6380/0"
```

## Try it

```bash
curl -X POST http://127.0.0.1:8000/jobs -H "Content-Type: application/json" \
  -d '{"task_name":"flaky_task","payload":{"fail_until":2},"max_attempts":5}'
curl http://127.0.0.1:8000/jobs/JOB_ID
```

Tasks: `generate_report`, `flaky_task`, `slow_task`. For a delayed job, add `"run_at": "2030-01-01T09:00:00Z"` (a time zone is required).

To see recovery, submit `{"task_name":"slow_task","payload":{"seconds":30}}` and run `kill -9` on the worker that claims it. Another worker takes over after the 30-second lease expires and the reaper runs.

To race three workers for 60 jobs, stop your other workers and make sure no jobs are waiting, then run:

```bash
python -m examples.claim_race
```

## Test

The tests empty the `jobs` table, so give them their own database:

```bash
pip install -r requirements-dev.txt
docker compose exec postgres createdb -U scheduler jk_test
TEST_DATABASE_URL="postgresql+psycopg://scheduler:local_dev_only@127.0.0.1:5432/jk_test" python -m pytest
```

## Licence

MIT. See [LICENSE](LICENSE).
