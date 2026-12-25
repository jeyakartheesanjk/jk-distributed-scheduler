import time

def generate_report(payload):
    name = payload.get("report_name", "daily")
    print(f"Generating report: {name}")
    time.sleep(2)
    return {"report": name, "status": "generated"}

def flaky_task(payload):
    fail_until = int(payload.get("fail_until", 2))
    attempt = int(payload.get("_attempt", 1))
    if attempt <= fail_until:
        raise RuntimeError(f"Simulated failure on attempt {attempt}")
    return {"status": "eventually succeeded", "attempt": attempt}

def slow_task(payload):
    seconds = min(int(payload.get("seconds", 15)), 60)
    time.sleep(seconds)
    return {"slept_seconds": seconds}

TASKS = {
    "generate_report": generate_report,
    "flaky_task": flaky_task,
    "slow_task": slow_task,
}
