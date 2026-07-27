"""
utils.py
Common helper functions with resilient Redis connection and fallback.
"""
from __future__ import annotations
import logging
import os
from datetime import datetime
import time
import redis
import settings

logger = logging.getLogger("utils")

class MockRedis:
    def set(self, *args, **kwargs): return True
    def get(self, *args, **kwargs): return None
    def ping(self): return True
    def pipeline(self): return self
    def execute(self): return True

def connect_redis() -> redis.Redis | MockRedis:
    try:
        pool = redis.ConnectionPool(
            host=settings.REDIS_HOST,
            port=settings.REDIS_PORT,
            db=settings.REDIS_DB,
            socket_timeout=3.0,
            socket_connect_timeout=3.0,
            decode_responses=True,
            max_connections=50
        )
        r = redis.Redis(connection_pool=pool)
        for attempt in range(1, settings.REDIS_CONNECT_RETRIES + 1):
            try:
                r.ping()
                logger.info(f"Connected to Redis at {settings.REDIS_HOST}:{settings.REDIS_PORT}")
                return r
            except (redis.ConnectionError, redis.TimeoutError) as exc:
                logger.warning(f"Redis connection attempt {attempt}/{settings.REDIS_CONNECT_RETRIES} failed: {exc}")
                if attempt == settings.REDIS_CONNECT_RETRIES:
                    raise exc
                time.sleep(settings.REDIS_CONNECT_RETRY_DELAY_SEC)
    except Exception as exc:
        logger.warning(f"Real Redis connection failed: {exc}. Switching to MockRedis fallback.")
        return MockRedis()
    return MockRedis()

def read_tick(r_client, instrument_token: int) -> dict | None:
    try:
        raw = r_client.get(settings.redis_tick_key(instrument_token))
        if not raw: return None
        import json
        return json.loads(raw)
    except Exception:
        return None

def compute_age_ms(tick: dict | None, now_naive: datetime) -> float | None:
    if not tick: return None
    exchange_ts_str = tick.get("exchange_timestamp")
    if not exchange_ts_str: return None
    try:
        if isinstance(exchange_ts_str, str):
            exchange_dt = datetime.fromisoformat(exchange_ts_str)
        elif isinstance(exchange_ts_str, datetime):
            exchange_dt = exchange_ts_str
        else:
            return None
        diff = now_naive - exchange_dt.replace(tzinfo=None)
        return max(0.0, diff.total_seconds() * 1000.0)
    except Exception:
        return None

def parse_hms(hms_str: str):
    from datetime import time as dtime
    parts = list(map(int, hms_str.split(":")))
    return dtime(parts[0], parts[1], parts[2] if len(parts) > 2 else 0)

def setup_logging() -> None:
    log_level = getattr(logging, settings.LOG_LEVEL.upper(), logging.INFO)
    root_logger = logging.getLogger()
    root_logger.setLevel(log_level)
    if root_logger.handlers:
        root_logger.handlers.clear()
    formatter = logging.Formatter("%(asctime)s | %(levelname)-8s | %(name)s | %(message)s", datefmt="%Y-%m-%d %H:%M:%S")
    ch = logging.StreamHandler()
    ch.setLevel(log_level)
    ch.setFormatter(formatter)
    root_logger.addHandler(ch)
    if str(settings.LOG_TO_FILE).lower() == "1" or (str(settings.LOG_TO_FILE).lower() == "auto" and not os.getenv("JOURNAL_STREAM")):
        os.makedirs(settings.LOG_DIR, exist_ok=True)
        from logging.handlers import RotatingFileHandler
        log_path = os.path.join(settings.LOG_DIR, "recorder.log")
        fh = RotatingFileHandler(log_path, maxBytes=10 * 1024 * 1024, backupCount=5, encoding="utf-8")
        fh.setLevel(log_level)
        fh.setFormatter(formatter)
        root_logger.addHandler(fh)