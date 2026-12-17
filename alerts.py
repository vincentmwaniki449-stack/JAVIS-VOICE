"""Price alerts. Checked only when the app asks (while it is open)."""
import math
import time

import db
import market_data as md

MAX_ACTIVE_SYMBOLS = 3  # protects the free data plan


def active():
    return db.rows("SELECT * FROM alerts WHERE triggered IS NULL ORDER BY created")


def listing():
    done = db.rows("SELECT * FROM alerts WHERE triggered IS NOT NULL ORDER BY triggered DESC LIMIT 10")
    return {"active": active(), "triggered": done}


def add(symbol, direction, price):
    symbol, price = md.normalize(symbol), float(price)
    if direction not in ("above", "below") or not math.isfinite(price) or price <= 0:
        raise ValueError("Choose above or below, and a price greater than zero.")
    symbols = {a["symbol"] for a in active()} | {symbol}
    if len(symbols) > MAX_ACTIVE_SYMBOLS:
        raise ValueError(f"Alerts can cover {MAX_ACTIVE_SYMBOLS} instruments at once.")
    db.run("INSERT INTO alerts VALUES (?,?,?,?,?,NULL,NULL)",
           (db.new_id(), symbol, direction, price, time.time()))
    return listing()


def delete(alert_id):
    db.run("DELETE FROM alerts WHERE id=?", (str(alert_id),))
    return listing()


def check():
    fired, errors, prices = [], [], {}
    pending = active()
    for symbol in sorted({a["symbol"] for a in pending}):
        try:
            data = md.candles(symbol, "15min")
        except md.MarketError as e:
            errors.append(str(e))
            continue
        if md.status(data, "15min") != "CURRENT":
            errors.append(f"{symbol}: data is stale or the market is closed.")
            continue
        prices[symbol] = data[-1]["c"]
    for a in pending:
        price = prices.get(a["symbol"])
        if price is None:
            continue
        if (price >= a["price"]) if a["direction"] == "above" else (price <= a["price"]):
            db.run("UPDATE alerts SET triggered=?, hit_price=? WHERE id=?", (time.time(), price, a["id"]))
            fired.append({**a, "hit_price": price})
    return {**listing(), "fired": fired, "errors": errors}
