"""Affiliate tracker. Figures are typed in by the owner; there is no Jumia connection."""
import math
import time
from urllib.parse import urlparse

import db

FIELDS = ("clicks", "orders", "commission")


def _numbers(data):
    out = {}
    for key in FIELDS:
        value = float(data.get(key) or 0)
        if not math.isfinite(value) or not 0 <= value <= 1e9:
            raise ValueError(f"{key} must be zero or more.")
        out[key] = value if key == "commission" else int(value)
    return out


def add(name, url):
    name, url = str(name).strip()[:80], str(url).strip()[:500]
    parsed = urlparse(url)
    if not name or parsed.scheme != "https" or not parsed.netloc:
        raise ValueError("Give a product name and a link starting with https://")
    db.run("INSERT INTO affiliate VALUES (?,?,?,0,0,0,?)", (db.new_id(), name, url, time.time()))
    return summary()


def update(item_id, data):
    n = _numbers(data)
    db.run("UPDATE affiliate SET clicks=?, orders=?, commission=?, updated=? WHERE id=?",
           (n["clicks"], n["orders"], n["commission"], time.time(), str(item_id)))
    return summary()


def delete(item_id):
    db.run("DELETE FROM affiliate WHERE id=?", (str(item_id),))
    return summary()


def summary():
    items = db.rows("SELECT * FROM affiliate ORDER BY commission DESC, updated DESC LIMIT 200")
    clicks = sum(i["clicks"] for i in items)
    orders = sum(i["orders"] for i in items)
    return {"source": "entered by you", "items": items,
            "totals": {"clicks": clicks, "orders": orders,
                       "commission": round(sum(i["commission"] for i in items), 2),
                       "conversion_pct": round(100 * orders / clicks, 2) if clicks else None}}
