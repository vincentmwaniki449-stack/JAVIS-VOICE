"""PAPER execution module. No code here (or anywhere) can place a live order."""
import threading
import time
from datetime import datetime, timezone

import db
import market_data as md
import risk

SIGNAL_TTL = {"15min": 1800, "1h": 7200, "4h": 28800, "1day": 86400}
_lock = threading.Lock()


def save_signal(result):
    sid = db.new_id()
    result["signal_id"] = sid
    import json
    db.run("INSERT INTO signals VALUES (?,?,?,?)",
           (sid, time.time(), result["instrument"], json.dumps(result)))


def day_start(now=None):
    d = datetime.fromtimestamp(now or time.time(), timezone.utc)
    return d.replace(hour=0, minute=0, second=0, microsecond=0).timestamp()


def open_trades():
    return db.rows("SELECT * FROM trades WHERE status='open' ORDER BY opened DESC")


def _reject(reason):
    db.log("order_rejected", reason)
    raise ValueError(reason)


def open_from_signal(signal_id, confirmed):
    """Opens a simulated trade. Values come from the stored signal, never from the browser."""
    import json
    with _lock:
        if confirmed is not True:
            _reject("Explicit confirmation is required.")
        found = db.rows("SELECT * FROM signals WHERE id=?", (signal_id,))
        if not found:
            _reject("Signal not found.")
        sig = json.loads(found[0]["data"])
        s = risk.settings()
        if s["kill_switch"]:
            _reject("Emergency stop is ON. No new trades.")
        if sig["action"] not in ("BUY", "SELL"):
            _reject("A WAIT signal cannot be traded.")
        if time.time() - found[0]["ts"] > SIGNAL_TTL[sig["timeframe"]]:
            _reject("Signal expired. Analyze again.")
        if db.rows("SELECT id FROM trades WHERE signal_id=?", (signal_id,)):
            _reject("Duplicate blocked: this signal was already traded.")
        opened = open_trades()
        if any(t["symbol"] == sig["instrument"] and t["side"] == sig["action"] for t in opened):
            _reject("Duplicate blocked: you already hold this position.")
        if len(opened) >= s["max_positions"]:
            _reject("Maximum open positions reached.")

        raw = md.candles(sig["instrument"], sig["timeframe"])
        if md.status(raw, sig["timeframe"]) != "CURRENT":
            _reject("Price data is stale or the market is closed.")
        price = raw[-1]["c"]
        side = 1 if sig["action"] == "BUY" else -1
        if abs(price - sig["entry"]) > 0.5 * sig["atr"]:
            _reject("Price has moved too far from the signal entry. Analyze again.")
        if (price - sig["stop_loss"]) * side <= 0 or (sig["take_profit"] - price) * side <= 0:
            _reject("Price is already past the stop or target.")
        if (sig["take_profit"] - price) / (price - sig["stop_loss"]) < 1.3:
            _reject("Reward to risk at the current price is now too low.")
        sizing = risk.size(sig["instrument"], price, sig["stop_loss"], s["balance"], s["risk_pct"])
        if not sizing:
            _reject("Position size cannot be calculated for this pair (needs currency conversion).")

        lost = -sum(t["pnl"] for t in db.rows(
            "SELECT pnl FROM trades WHERE status='closed' AND closed>=? AND pnl<0", (day_start(),)))
        at_risk = sum(t["risk"] for t in opened)
        allowed = s["balance"] * s["daily_loss_pct"] / 100
        if lost + at_risk + sizing["risk_usd"] > allowed + 1e-9:
            _reject(f"Daily loss limit: today's losses plus open risk would exceed ${allowed:.2f}.")

        tid = db.new_id()
        db.run("INSERT INTO trades VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
               (tid, signal_id, sig["instrument"], sig["action"], sig["timeframe"], price,
                sig["stop_loss"], sig["take_profit"], sizing["units"], sizing["risk_usd"],
                "open", time.time(), None, None, None, ""))
        db.log("paper_open", f"{tid} {sig['action']} {sig['instrument']} @ {price}")
        return {"id": tid, "entry": price, "units": sizing["units"], "mode": "PAPER"}


def _pnl(t, price):
    side = 1 if t["side"] == "BUY" else -1
    rate = risk.usd_per_quote(t["symbol"], price) or 1.0
    return round((price - t["entry"]) * side * t["units"] * rate, 2)


def _close(t, price, note):
    pnl = _pnl(t, price)
    db.run("UPDATE trades SET status='closed', closed=?, exit_price=?, pnl=?, note=? "
           "WHERE id=? AND status='open'", (time.time(), price, pnl, note, t["id"]))
    db.log("paper_close", f"{t['id']} {t['symbol']} @ {price} pnl {pnl} ({note})")


def close(trade_id):
    with _lock:
        for t in open_trades():
            if t["id"] == trade_id:
                price = md.candles(t["symbol"], t["bar"])[-1]["c"]
                _close(t, price, "manual close")
                return
        raise ValueError("Open trade not found.")


def monitor():
    """Check open trades against stop/target. If both fall in one bar, assume the stop."""
    errors, live = [], {}
    with _lock:
        for t in open_trades():
            try:
                raw = md.candles(t["symbol"], t["bar"])
            except md.MarketError as e:
                errors.append(str(e))
                continue
            side = 1 if t["side"] == "BUY" else -1
            last = raw[-1]["c"]
            hit = None
            for c in (c for c in raw if c["t"] >= t["opened"]):
                if (c["l"] <= t["stop"]) if side > 0 else (c["h"] >= t["stop"]):
                    hit = (t["stop"], "stop-loss hit")
                elif (c["h"] >= t["target"]) if side > 0 else (c["l"] <= t["target"]):
                    hit = (t["target"], "take-profit hit")
                if hit:
                    break
            if not hit and (last - t["stop"]) * side <= 0:
                hit = (last, "stop-loss hit")
            if not hit and (t["target"] - last) * side <= 0:
                hit = (t["target"], "take-profit hit")
            if hit:
                _close(t, *hit)
            else:
                live[t["id"]] = {"price": last, "pnl": _pnl(t, last)}
    return live, errors


def stats(since=0):
    done = db.rows("SELECT * FROM trades WHERE status='closed' AND closed>=? ORDER BY closed", (since,))
    wins = [t["pnl"] for t in done if t["pnl"] > 0]
    losses = [t["pnl"] for t in done if t["pnl"] < 0]
    return {
        "closed_trades": len(done), "wins": len(wins), "losses": len(losses),
        "win_rate_pct": round(100 * len(wins) / len(done), 1) if done else None,
        "net_pnl_usd": round(sum(wins) + sum(losses), 2),
        "profit_factor": round(sum(wins) / -sum(losses), 2) if losses else None,
        "average_r": round(sum(t["pnl"] / t["risk"] for t in done) / len(done), 2) if done else None,
    }


def report():
    today = day_start()
    weekday = datetime.fromtimestamp(today, timezone.utc).weekday()
    return {"mode": "PAPER (simulated; excludes spread, slippage and fees)",
            "today": stats(today), "this_week": stats(today - weekday * 86400), "all_time": stats()}


def portfolio():
    live, errors = monitor()
    s = risk.settings()
    total = stats()["net_pnl_usd"]
    opened = [{**t, **live.get(t["id"], {"price": None, "pnl": None})} for t in open_trades()]
    return {"settings": s, "equity": round(s["balance"] + total + sum(t["pnl"] or 0 for t in opened), 2),
            "open": opened, "open_risk": round(sum(t["risk"] for t in opened), 2),
            "journal": db.rows("SELECT * FROM trades WHERE status='closed' ORDER BY closed DESC LIMIT 50"),
            "report": report(), "errors": errors,
            "logs": db.rows("SELECT ts,event,detail FROM logs ORDER BY ts DESC LIMIT 20")}
