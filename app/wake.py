"""Optional Redis wake-up. PostgreSQL still holds every job."""
import os
import time
import redis

CHANNEL = "jk_jobs"
client = redis.Redis.from_url(
    os.getenv("REDIS_URL", "redis://127.0.0.1:6379/0"),
    socket_connect_timeout=1,
)

def notify():
    try:
        client.publish(CHANNEL, "ready")
    except redis.RedisError:
        pass  # Workers will find the job on their next poll.

class Listener:
    def __init__(self):
        self.pubsub = None

    def wait(self, seconds):
        """Return after a notification, or after the poll interval."""
        try:
            if self.pubsub is None:
                pubsub = client.pubsub(ignore_subscribe_messages=True)
                pubsub.subscribe(CHANNEL)
                self.pubsub = pubsub
            self.pubsub.get_message(timeout=seconds)
        except redis.RedisError:
            self.pubsub = None
            time.sleep(seconds)
