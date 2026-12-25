"""Three worker processes race for 60 jobs. Uses the database in DATABASE_URL.
Run it with no other workers: python -m examples.claim_race"""
from collections import Counter
from multiprocessing import Pool
from sqlalchemy import text
from app.db import Base, SessionLocal, engine
from app.queue import enqueue
from app.worker import claim_one

JOBS = 60

def race(name):
    claimed = []
    while (job_id := claim_one()) is not None:
        claimed.append(str(job_id))
    return name, claimed

if __name__ == "__main__":
    Base.metadata.create_all(bind=engine)
    with SessionLocal() as session:
        if session.scalar(text("SELECT count(*) FROM jobs WHERE status IN ('queued', 'running', 'retry_wait')")):
            raise SystemExit("Other jobs are waiting or running. Use an empty database.")
    mine = {str(enqueue("generate_report", {})) for _ in range(JOBS)}
    with Pool(3) as pool:
        results = pool.map(race, "ABC", chunksize=1)
    with SessionLocal.begin() as session:
        session.execute(text("DELETE FROM jobs WHERE id = ANY(CAST(:ids AS uuid[]))"), {"ids": list(mine)})
    for name, claimed in results:
        print(f"Worker {name} claimed {len(claimed)} jobs")
    counts = Counter(job for _, claimed in results for job in claimed)
    print(f"Jobs created:       {JOBS}")
    print(f"Jobs claimed:       {len(counts)}")
    print(f"Claimed more than once: {sum(n > 1 for n in counts.values())}")
