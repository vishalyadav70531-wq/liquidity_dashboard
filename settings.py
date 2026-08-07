"""
settings.py
Sab runtime settings environment variables se override ho sakte hain.
Credentials yahan NAHI hain -- wo config.py/config.txt me hi rehte hain.
"""
from __future__ import annotations
import os
from dataclasses import dataclass
from zoneinfo import ZoneInfo

IST = ZoneInfo("Asia/Kolkata")

@dataclass(frozen=True)
class InstrumentConfig:
    name: str
    strike_gap: int

def _parse_instruments(raw: str) -> list[InstrumentConfig]:
    instruments = []
    for chunk in raw.split(","):
        chunk = chunk.strip()
        if not chunk: continue
        name, gap = chunk.split(":")
        instruments.append(InstrumentConfig(name=name.strip(), strike_gap=int(gap.strip())))
    return instruments

# ---- Instrument selection (Updated with Crudeoil Mini, Gold, Gold Mini, Silver, Silver Mini) ----
_DEFAULT_INSTRUMENTS = "CRUDEOIL:100,CRUDEOILM:100,GOLD:500,GOLDM:500,SILVER:1000,SILVERM:1000,NATURALGAS:5,NATGASMINI:5"

INSTRUMENTS: list[InstrumentConfig] = _parse_instruments(
    os.getenv("INSTRUMENTS", _DEFAULT_INSTRUMENTS)
)
STRIKES_EACH_SIDE = int(os.getenv("STRIKES_EACH_SIDE", "10"))

# ---- Timing ----
SNAPSHOT_INTERVAL_SEC = float(os.getenv("SNAPSHOT_INTERVAL_SEC", "1"))
MARKET_START = os.getenv("MARKET_START", "09:00:00")
MARKET_END = os.getenv("MARKET_END", "23:30:00")

# ---- Redis (tick cache) ----
REDIS_HOST = os.getenv("REDIS_HOST", "localhost")
REDIS_PORT = int(os.getenv("REDIS_PORT", "6379"))
REDIS_DB = int(os.getenv("REDIS_DB", "0"))
REDIS_TICK_TTL_SEC = int(os.getenv("REDIS_TICK_TTL_SEC", "300"))
REDIS_CONNECT_RETRIES = int(os.getenv("REDIS_CONNECT_RETRIES", "5"))
REDIS_CONNECT_RETRY_DELAY_SEC = float(os.getenv("REDIS_CONNECT_RETRY_DELAY_SEC", "3"))
_REDIS_TICK_KEY_PREFIX = "tick:"

def redis_tick_key(instrument_token: int) -> str:
    return f"{_REDIS_TICK_KEY_PREFIX}{instrument_token}"

# ---- Output (Parquet) - Updated default to liquidity folder ----
OUTPUT_DIR = os.getenv("OUTPUT_DIR", "liquidity")
FLUSH_INTERVAL_SEC = float(
    os.getenv("FLUSH_INTERVAL_SEC", os.getenv("FEATHER_FLUSH_INTERVAL_SEC", "15"))
)

# ---- Logging ----
LOG_DIR = os.getenv("LOG_DIR", "logs")
LOG_TO_FILE = os.getenv("LOG_TO_FILE", "0")
LOG_LEVEL = os.getenv("LOG_LEVEL", "INFO")
LOG_EVERY_N_ROWS = int(os.getenv("LOG_EVERY_N_ROWS", "30"))

# ---- WebSocket resilience ----
WS_RECONNECT_MAX_TRIES = int(os.getenv("WS_RECONNECT_MAX_TRIES", "300"))
WS_RECONNECT_MAX_DELAY_SEC = int(os.getenv("WS_RECONNECT_MAX_DELAY_SEC", "30"))