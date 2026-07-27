"""
liquidity_recorder.py
MCX option-chain liquidity recorder (Redis-only mode).
Calculates the 5-second rolling mean liquidity directly in memory 
and pushes the payload straight to Redis. No disk storage required.
"""
from __future__ import annotations
import json
import logging
import os
import signal
import sys
import threading
import time
from collections import deque
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any
from kiteconnect import KiteConnect, KiteTicker

import kite_auth
import settings
from config import API_KEY, API_SECRET, PASSWORD, TOTP_KEY, USER_ID
from utils import connect_redis, parse_hms, read_tick, setup_logging

logger = logging.getLogger("recorder")
DEPTH_LEVELS = 5

@dataclass
class InstrumentTracker:
    name: str
    strike_gap: int
    current_future: dict[str, Any]
    token_to_prefix: dict[int, str]
    tokens_to_subscribe: list[int]
    history_buffer: deque = field(default_factory=lambda: deque(maxlen=5))

def resolve_instrument(kite: KiteConnect, instruments: list[dict], name: str, strike_gap: int) -> InstrumentTracker:
    logger.info(f"Resolving instrument matrix for {name} (ATM +/- {settings.STRIKES_EACH_SIDE} strikes)...")
    futures = [i for i in instruments if i["name"] == name and i["segment"] == "MCX-FUT"]
    if not futures: raise RuntimeError(f"{name} ke liye koi FUT contract nahi mila.")
    nearest_fut_expiry = min(i["expiry"] for i in futures)
    current_future = next(i for i in futures if i["expiry"] == nearest_fut_expiry)

    fut_symbol = current_future["tradingsymbol"]
    spot_price = kite.quote(f"MCX:{fut_symbol}")[f"MCX:{fut_symbol}"]["last_price"]
    initial_atm = round(spot_price / strike_gap) * strike_gap

    opts = [i for i in instruments if i["name"] == name and i["segment"] == "MCX-OPT"]
    nearest_opt_expiry = min(i["expiry"] for i in opts)
    nearest_opts = [i for i in opts if i["expiry"] == nearest_opt_expiry]

    low = initial_atm - settings.STRIKES_EACH_SIDE * strike_gap
    high = initial_atm + settings.STRIKES_EACH_SIDE * strike_gap
    selected = [i for i in nearest_opts if low <= i["strike"] <= high]

    token_to_prefix = {}
    
    fut_prefix = f"{name}_FUT"
    token_to_prefix[current_future["instrument_token"]] = fut_prefix

    for inst in sorted(selected, key=lambda x: (x["strike"], x["instrument_type"])):
        prefix = f"{name}_{int(inst['strike'])}_{inst['instrument_type']}"
        token_to_prefix[inst["instrument_token"]] = prefix

    return InstrumentTracker(
        name=name, 
        strike_gap=strike_gap, 
        current_future=current_future, 
        token_to_prefix=token_to_prefix, 
        tokens_to_subscribe=list(token_to_prefix.keys())
    )

def build_row(now_ist: datetime, tracker: InstrumentTracker, r_client, previous_ticks: dict) -> tuple[float, dict]:
    future_tick = read_tick(r_client, tracker.current_future["instrument_token"])
    live_price = future_tick.get("last_price") if future_tick else None
    live_atm = round(live_price / tracker.strike_gap) * tracker.strike_gap if live_price else 0.0

    raw_metrics = {}
    
    for token, prefix in tracker.token_to_prefix.items():
        tick = read_tick(r_client, token) or {}
        depth = tick.get("depth", {})
        curr_bids = depth.get("buy", [])
        curr_asks = depth.get("sell", [])
        
        prev = previous_ticks.get(token, {})
        prev_bids = prev.get("bids", [])
        prev_asks = prev.get("asks", [])
        
        bid_levels_changed = 0
        for i in range(min(len(curr_bids), DEPTH_LEVELS)):
            if i >= len(prev_bids):
                bid_levels_changed += 1
            else:
                curr_lvl = curr_bids[i]
                prev_lvl = prev_bids[i]
                if curr_lvl.get("price") != prev_lvl.get("price") or curr_lvl.get("quantity") != prev_lvl.get("quantity"):
                    bid_levels_changed += 1
                    
        ask_levels_changed = 0
        for i in range(min(len(curr_asks), DEPTH_LEVELS)):
            if i >= len(prev_asks):
                ask_levels_changed += 1
            else:
                curr_lvl = curr_asks[i]
                prev_lvl = prev_asks[i]
                if curr_lvl.get("price") != prev_lvl.get("price") or curr_lvl.get("quantity") != prev_lvl.get("quantity"):
                    ask_levels_changed += 1

        total_levels_changed = bid_levels_changed + ask_levels_changed
        churn_pct = float((total_levels_changed / (DEPTH_LEVELS * 2)) * 100)
        
        previous_ticks[token] = {
            "bids": curr_bids,
            "asks": curr_asks
        }

        raw_metrics[prefix] = {
            "ltp": tick.get("last_price", 0.0),
            "churn": churn_pct
        }
        
    return float(live_atm), raw_metrics

def _build_ticker(access_token: str, all_tokens: list[int], r_client, stop_event: threading.Event) -> KiteTicker:
    def on_ticks(ws, ticks):
        if not ticks: return
        pipe = r_client.pipeline()
        for tick in ticks:
            instrument_token = tick["instrument_token"]
            exchange_ts = tick.get("exchange_timestamp")
            payload = dict(tick)
            payload["exchange_timestamp"] = exchange_ts.isoformat() if isinstance(exchange_ts, datetime) else None
            pipe.set(settings.redis_tick_key(instrument_token), json.dumps(payload, default=str), ex=settings.REDIS_TICK_TTL_SEC)
        try:
            pipe.execute()
        except Exception as e:
            logger.error(f"Redis pipeline write failed: {e}")

    def on_connect(ws, _response):
        logger.info(f"WebSocket connected. Subscribing {len(all_tokens)} tokens.")
        ws.subscribe(all_tokens)
        ws.set_mode(ws.MODE_FULL, all_tokens)

    def on_close(ws, code, reason): logger.warning(f"WebSocket closed: {code} {reason}")
    def on_error(ws, code, reason): logger.error(f"WebSocket error: {code} {reason}")
    def on_reconnect(ws, attempt_count): logger.warning(f"WebSocket reconnecting... {attempt_count}")
    def on_noreconnect(ws):
        logger.error("WebSocket could not reconnect. Stopping.")
        stop_event.set()

    ticker = KiteTicker(API_KEY, access_token, reconnect=True, reconnect_max_tries=settings.WS_RECONNECT_MAX_TRIES, reconnect_max_delay=settings.WS_RECONNECT_MAX_DELAY_SEC)
    ticker.on_ticks, ticker.on_connect, ticker.on_close, ticker.on_error, ticker.on_reconnect, ticker.on_noreconnect = on_ticks, on_connect, on_close, on_error, on_reconnect, on_noreconnect
    return ticker

def _run_sampling_loop(trackers: list[InstrumentTracker], r_client, stop_event: threading.Event) -> int:
    market_end_time = parse_hms(settings.MARKET_END)
    row_count = 0
    previous_ticks = {} 
    interval = getattr(settings, "SNAPSHOT_INTERVAL_SEC", 1.0)
    logger.info(f"Redis-Only Liquidity loop started with {interval}s interval.")
    
    while not stop_event.is_set():
        loop_start = time.monotonic()
        try:
            now_ist = datetime.now(settings.IST)
            if now_ist.time() >= market_end_time:
                break
            
            for tracker in trackers:
                live_atm, raw_metrics = build_row(now_ist, tracker, r_client, previous_ticks)
                
                # Append raw metrics to 5-second rolling window
                tracker.history_buffer.append(raw_metrics)
                
                ui_chain_map = {}
                for prefix, metrics in raw_metrics.items():
                    parts = prefix.split("_")
                    if "FUT" in parts:
                        continue
                    if len(parts) >= 3:
                        try:
                            strike = int(parts[1])
                            opt_type = parts[2]
                            
                            window_size = len(tracker.history_buffer)
                            sum_ltp = sum(snapshot[prefix]["ltp"] for snapshot in tracker.history_buffer if prefix in snapshot)
                            sum_churn = sum(snapshot[prefix]["churn"] for snapshot in tracker.history_buffer if prefix in snapshot)
                            
                            mean_ltp = sum_ltp / window_size
                            mean_churn = sum_churn / window_size
                            
                            if mean_churn < 20:
                                mean_status = "NOT LIQUID"
                            elif mean_churn <= 60:
                                mean_status = "LIQUID"
                            else:
                                mean_status = "HIGH LIQ"
                                
                            if strike not in ui_chain_map:
                                ui_chain_map[strike] = {"strikePrice": strike, "CE": {}, "PE": {}}
                                
                            ui_chain_map[strike][opt_type] = {
                                "ltp": float(mean_ltp),
                                "churn": float(mean_churn),
                                "status": mean_status
                            }
                        except ValueError:
                            continue
                            
                ui_chain_list = list(ui_chain_map.values())
                ui_chain_list.sort(key=lambda x: x["strikePrice"])
                
                ui_payload = {
                    "type": "LIVE_LIQUIDITY_UPDATE",
                    "instrument": tracker.name,
                    "future": {
                        "ltp": float(live_atm),
                        "atm": float(live_atm)
                    },
                    "chain": ui_chain_list
                }
                
                # Push straight to Redis
                r_client.set(f"ui_state:{tracker.name}", json.dumps(ui_payload))
                
            row_count += 1
            sys.stdout.write(f"\r[REDIS PULSE #{row_count}] Streaming live...")
            sys.stdout.flush()
            
        except Exception:
            logger.exception("Error in sampling loop.")
            
        elapsed = time.monotonic() - loop_start
        sleep_time = max(0.0, interval - elapsed)
        
        end_wait = time.monotonic() + sleep_time
        while time.monotonic() < end_wait and not stop_event.is_set():
            time.sleep(0.1)
            
    return row_count

def main() -> None:
    setup_logging()
    stop_event = threading.Event()
    def handle_signal(signum, _frame):
        stop_event.set()
    signal.signal(signal.SIGINT, handle_signal)
    signal.signal(signal.SIGTERM, handle_signal)

    r_client = connect_redis()
    access_token = kite_auth.get_access_token(API_KEY, API_SECRET, USER_ID, PASSWORD, TOTP_KEY)
    kite = KiteConnect(api_key=API_KEY)
    kite.set_access_token(access_token)
    
    all_instruments = kite.instruments("MCX")
    trackers = [resolve_instrument(kite, all_instruments, item.name, item.strike_gap) for item in settings.INSTRUMENTS]
    all_tokens = [token for tracker in trackers for token in tracker.tokens_to_subscribe]

    kws = _build_ticker(access_token, all_tokens, r_client, stop_event)
    kws.connect(threaded=True)
    stop_event.wait(3)

    _run_sampling_loop(trackers, r_client, stop_event)
    try: kws.close()
    except Exception: pass

if __name__ == "__main__":
    main()