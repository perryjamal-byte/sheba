"""
trade_engine.py — Live Trading Engine for Sheba
─────────────────────────────────────────────────
Feed     : Coinbase Advanced Trade WebSocket (real-time ticks, no polling)
Strategy : Volume Profile — VAH/VAL/POC breakout/breakdown
Execution: ccxt coinbaseadvanced (CDP keys)
Alerts   : Local web UI only — no third parties
Risk     : Configurable % of account per trade (default 4%)
"""

import os, json, time, logging, threading, hmac, hashlib, base64
from pathlib import Path
from datetime import datetime, timezone

log = logging.getLogger("sheba.trade")

BASE        = Path(__file__).parent.parent
LEVELS_FILE = BASE / "workspace" / "watchlists" / "crypto_levels.json"
CONFIG_FILE = BASE / "configs" / "auto_config.json"
JOURNAL     = BASE / "data" / "journal" / "live_trades.jsonl"
JOURNAL.parent.mkdir(parents=True, exist_ok=True)

# ── Injected by sheba_agent on startup ───────────────────────────────────────
_web_send   = None   # fn(text) — push message to web UI
_web_trade  = None   # fn(trade_dict) — push trade card to UI
_coinbase_key = None
_coinbase_sec = None

# ── State ─────────────────────────────────────────────────────────────────────
_open_positions: dict = {}   # symbol → position info
_engine_running = False


def init(web_send_fn, web_trade_fn, cb_key: str, cb_sec: str):
    """Called once by sheba_agent at startup."""
    global _web_send, _web_trade, _coinbase_key, _coinbase_sec
    _web_send   = web_send_fn
    _web_trade  = web_trade_fn
    _coinbase_key = cb_key
    _coinbase_sec = cb_sec.replace("\\n", "\n")


# ── Config ────────────────────────────────────────────────────────────────────

def _cfg() -> dict:
    try:
        return json.loads(CONFIG_FILE.read_text())
    except Exception:
        return {"auto_mode": False, "risk_pct": 0.04, "leverage": 3,
                "max_daily_auto_trades": 5, "paper_trading": False}


def _levels() -> list:
    try:
        return json.loads(LEVELS_FILE.read_text()).get("assets", [])
    except Exception:
        return []


# ── Exchange ──────────────────────────────────────────────────────────────────

def _exchange():
    import ccxt
    return ccxt.coinbaseadvanced({
        "apiKey":          _coinbase_key,
        "secret":          _coinbase_sec,
        "enableRateLimit": True,
    })


def _account_balance() -> float:
    try:
        ex  = _exchange()
        bal = ex.fetch_balance()
        return float(bal.get("total", {}).get("USDC", 0))
    except Exception as e:
        log.warning(f"Balance fetch failed: {e}")
        return 0.0


def _trades_today() -> int:
    if not JOURNAL.exists():
        return 0
    today = datetime.now(timezone.utc).date().isoformat()
    count = 0
    for line in JOURNAL.read_text().splitlines():
        try:
            e = json.loads(line)
            if e.get("date", "") == today and e.get("event") == "entry":
                count += 1
        except Exception:
            pass
    return count


# ── Signal Evaluation ─────────────────────────────────────────────────────────

def _evaluate_signal(symbol: str, price: float, levels: dict) -> dict | None:
    """
    Returns a signal dict if price triggers an entry, else None.

    Rules (from trade_plan_rules.json):
      LONG  — price breaks above VAH + buffer → target VAH + 0.5×range, VAH + 1.0×range
      SHORT — price breaks below VAL - buffer → target VAL - 0.5×range, VAL - 1.0×range
    """
    from json import loads
    try:
        rules_file = BASE / "workspace" / "watchlists" / "trade_plan_rules.json"
        settings   = json.loads((BASE / "workspace" / "watchlists" / "trade_engine_settings.json").read_text())
        cfg        = _cfg()
    except Exception:
        return None

    vah     = levels["vah"]
    val     = levels["val"]
    poc     = levels["poc"]
    rng     = vah - val
    min_rr  = settings.get("min_risk_reward", 1.5)
    buf_pct = settings.get("breakout_buffer_pct", 0.0025)
    bdn_pct = settings.get("breakdown_buffer_pct", 0.0025)

    # ── LONG: breakout above VAH ──────────────────────────────────────────────
    breakout_trigger = vah * (1 + buf_pct)
    if price >= breakout_trigger:
        entry   = price
        stop    = vah * (1 - 0.003)        # just below VAH
        t1      = vah + rng * 0.5
        t2      = vah + rng * 1.0
        risk    = entry - stop
        reward  = t1 - entry
        if risk > 0 and (reward / risk) >= min_rr:
            return {
                "symbol":    symbol,
                "side":      "long",
                "price":     price,
                "entry":     entry,
                "stop":      round(stop, 4),
                "target_1":  round(t1, 4),
                "target_2":  round(t2, 4),
                "rr":        round(reward / risk, 2),
                "trigger":   "breakout_above_vah",
                "vah": vah, "val": val, "poc": poc,
            }

    # ── SHORT: breakdown below VAL ────────────────────────────────────────────
    breakdown_trigger = val * (1 - bdn_pct)
    if price <= breakdown_trigger:
        entry   = price
        stop    = val * (1 + 0.003)        # just above VAL
        t1      = val - rng * 0.5
        t2      = val - rng * 1.0
        risk    = stop - entry
        reward  = entry - t1
        if risk > 0 and (reward / risk) >= min_rr:
            return {
                "symbol":    symbol,
                "side":      "short",
                "price":     price,
                "entry":     entry,
                "stop":      round(stop, 4),
                "target_1":  round(t1, 4),
                "target_2":  round(t2, 4),
                "rr":        round(reward / risk, 2),
                "trigger":   "breakdown_below_val",
                "vah": vah, "val": val, "poc": poc,
            }

    return None


# ── Execution ─────────────────────────────────────────────────────────────────

def _execute_trade(signal: dict) -> dict:
    """Size and place a live order. Returns result dict."""
    cfg     = _cfg()
    balance = _account_balance()
    risk_pct = cfg.get("risk_pct", 0.04)
    leverage = cfg.get("leverage", 3)

    risk_usd    = balance * risk_pct
    entry       = signal["entry"]
    stop        = signal["stop"]
    risk_per_unit = abs(entry - stop)

    if risk_per_unit <= 0:
        return {"ok": False, "error": "zero risk per unit"}

    qty = round((risk_usd / risk_per_unit), 6)

    symbol_map = {
        "BTC": "BTC/USD:USD", "ETH": "ETH/USD:USD", "SOL": "SOL/USD:USD",
        "XRP": "XRP/USD:USD", "DOGE":"DOGE/USD:USD","SUI": "SUI/USD:USD",
        "ADA": "ADA/USD:USD", "HYPE":"HYPE/USD:USD","TAO": "TAO/USD:USD",
    }
    perp_symbol = symbol_map.get(signal["symbol"])
    if not perp_symbol:
        return {"ok": False, "error": f"No perp symbol for {signal['symbol']}"}

    try:
        ex = _exchange()
        ex.load_markets()

        side   = "buy" if signal["side"] == "long" else "sell"
        order  = ex.create_market_order(perp_symbol, side, qty)
        filled = float(order.get("average") or order.get("price") or entry)

        # Place stop-loss
        sl_side = "sell" if side == "buy" else "buy"
        ex.create_order(perp_symbol, "stop_market", sl_side, qty,
                        params={"stopPrice": signal["stop"], "reduceOnly": True})

        return {
            "ok":       True,
            "order_id": order.get("id"),
            "filled":   filled,
            "qty":      qty,
            "risk_usd": round(risk_usd, 2),
            "balance":  round(balance, 2),
        }
    except Exception as e:
        return {"ok": False, "error": str(e)}


# ── Journal ───────────────────────────────────────────────────────────────────

def _journal(event: str, data: dict):
    record = {
        "event": event,
        "date":  datetime.now(timezone.utc).date().isoformat(),
        "ts":    datetime.now(timezone.utc).isoformat(),
        **data,
    }
    with open(JOURNAL, "a") as f:
        f.write(json.dumps(record) + "\n")


# ── Alert to Web UI ───────────────────────────────────────────────────────────

def _alert(signal: dict, result: dict):
    """Push a formatted trade card to the local web UI."""
    sym    = signal["symbol"]
    side   = signal["side"].upper()
    emoji  = "🟢" if side == "LONG" else "🔴"
    status = "EXECUTED" if result.get("ok") else "SIGNAL (exec failed)"

    msg = (
        f"{emoji} TRADE {status}\n"
        f"{'─'*24}\n"
        f"  {sym}  {side}  @ ${signal['entry']:,.4f}\n"
        f"  Stop   → ${signal['stop']:,.4f}\n"
        f"  T1     → ${signal['target_1']:,.4f}\n"
        f"  T2     → ${signal['target_2']:,.4f}\n"
        f"  R:R    → {signal['rr']}:1\n"
        f"  Trigger: {signal['trigger']}\n"
    )
    if result.get("ok"):
        msg += (
            f"  Filled @ ${result['filled']:,.4f}\n"
            f"  Size   : {result['qty']} {sym}\n"
            f"  Risk   : ${result['risk_usd']} of ${result['balance']} USDC\n"
        )
    else:
        msg += f"  Error  : {result.get('error')}\n"

    if _web_send:
        _web_send(msg)
    if _web_trade:
        _web_trade({**signal, **result, "status": status,
                    "ts": datetime.now(timezone.utc).isoformat()})

    log.info(f"Trade alert: {sym} {side} {status}")


# ── Price Feed (WebSocket) ────────────────────────────────────────────────────

def _price_feed_loop():
    """
    Connect to Coinbase Advanced Trade WebSocket for real-time ticks.
    Falls back to REST polling if WebSocket fails.
    """
    import websocket, ssl

    symbols = [a["symbol"] for a in _levels()]
    product_ids = [f"{s}-USD" for s in symbols]

    def _on_message(ws, raw):
        try:
            msg = json.loads(raw)
            if msg.get("channel") != "ticker":
                return
            for event in msg.get("events", []):
                for tick in event.get("tickers", []):
                    product = tick.get("product_id", "")
                    price   = float(tick.get("price", 0))
                    if not price or not product:
                        continue
                    symbol = product.replace("-USD", "")
                    _handle_tick(symbol, price)
        except Exception as e:
            log.debug(f"Tick parse error: {e}")

    def _on_error(ws, err):
        log.warning(f"WebSocket error: {err}")

    def _on_close(ws, *_):
        log.info("WebSocket closed — will reconnect in 5s")
        time.sleep(5)
        _start_ws()

    def _on_open(ws):
        sub = {
            "type":        "subscribe",
            "product_ids": product_ids,
            "channel":     "ticker",
        }
        ws.send(json.dumps(sub))
        log.info(f"WebSocket subscribed: {product_ids}")
        if _web_send:
            _web_send(f"⚡ Live price feed connected — watching {', '.join(symbols)}")

    def _start_ws():
        ws = websocket.WebSocketApp(
            "wss://advanced-trade-ws.coinbase.com",
            on_open=_on_open,
            on_message=_on_message,
            on_error=_on_error,
            on_close=_on_close,
        )
        ws.run_forever(sslopt={"cert_reqs": ssl.CERT_NONE},
                       ping_interval=30, ping_timeout=10)

    _start_ws()


def _rest_fallback_loop():
    """Fallback: poll CoinGecko every 60s if WebSocket is unavailable."""
    import urllib.request
    ids = {"BTC":"bitcoin","ETH":"ethereum","SOL":"solana",
           "XRP":"ripple","DOGE":"dogecoin"}
    symbols = [a["symbol"] for a in _levels()]
    query   = ",".join(ids[s] for s in symbols if s in ids)

    while _engine_running:
        try:
            url = f"https://api.coingecko.com/api/v3/simple/price?ids={query}&vs_currencies=usd"
            req = urllib.request.Request(url, headers={"User-Agent":"Sheba/2.0"})
            with urllib.request.urlopen(req, timeout=10) as r:
                data = json.loads(r.read())
            rev = {v: k.upper() for k, v in ids.items()}
            for cg_id, vals in data.items():
                sym   = rev.get(cg_id)
                price = vals.get("usd", 0)
                if sym and price:
                    _handle_tick(sym, price)
        except Exception as e:
            log.debug(f"REST fallback error: {e}")
        time.sleep(60)


# ── Tick Handler ──────────────────────────────────────────────────────────────

_last_signal_time: dict = {}   # symbol → timestamp, prevents signal spam

def _handle_tick(symbol: str, price: float):
    cfg = _cfg()
    if not cfg.get("auto_mode", False):
        return

    # Cooldown — don't re-signal same symbol within 5 minutes
    now = time.time()
    if now - _last_signal_time.get(symbol, 0) < 300:
        return

    # Skip if already in a position for this symbol
    if symbol in _open_positions:
        return

    # Daily trade limit
    if _trades_today() >= cfg.get("max_daily_auto_trades", 5):
        return

    # Load levels for this symbol
    asset = next((a for a in _levels() if a["symbol"] == symbol), None)
    if not asset:
        return

    signal = _evaluate_signal(symbol, price, asset)
    if not signal:
        return

    _last_signal_time[symbol] = now
    log.info(f"Signal fired: {symbol} {signal['side']} @ {price}")
    _journal("signal", signal)

    # Execute
    result = _execute_trade(signal)
    _journal("entry", {**signal, **result})

    if result.get("ok"):
        _open_positions[symbol] = {**signal, **result, "entry_ts": now}

    _alert(signal, result)


# ── Public: Start Engine ──────────────────────────────────────────────────────

def start():
    """Start the trading engine in background threads."""
    global _engine_running
    if _engine_running:
        return
    _engine_running = True

    cfg = _cfg()
    if not cfg.get("auto_mode", False):
        log.info("Trade engine: auto_mode=false, standing by")
        if _web_send:
            _web_send("📊 Trade engine standing by — auto_mode is off in configs/auto_config.json")
        return

    log.info("Trade engine starting — live mode")

    # Try WebSocket first, REST as backup
    try:
        import websocket  # noqa
        t = threading.Thread(target=_price_feed_loop, daemon=True, name="trade-ws")
    except ImportError:
        log.warning("websocket-client not installed — using REST fallback (60s intervals)")
        t = threading.Thread(target=_rest_fallback_loop, daemon=True, name="trade-rest")

    t.start()
    log.info("Trade engine running")


def status() -> dict:
    """Return current engine status — called by sheba_agent for status queries."""
    cfg = _cfg()
    return {
        "running":         _engine_running,
        "auto_mode":       cfg.get("auto_mode"),
        "paper_trading":   cfg.get("paper_trading"),
        "risk_pct":        cfg.get("risk_pct"),
        "leverage":        cfg.get("leverage"),
        "open_positions":  len(_open_positions),
        "trades_today":    _trades_today(),
        "max_daily":       cfg.get("max_daily_auto_trades"),
        "watching":        [a["symbol"] for a in _levels()],
    }
