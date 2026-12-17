"""Market data provider (Twelve Data). Swap this file to change providers.
Never invents prices: if data cannot be fetched, an error is raised."""
import threading
import time
from datetime import datetime, timezone

import requests

import config

INTERVALS = {"15min": 900, "1h": 3600, "4h": 14400, "1day": 86400}

ALIASES = {
    "GOLD": "XAU/USD", "XAUUSD": "XAU/USD", "SILVER": "XAG/USD", "OIL": "WTI/USD",
    "EURUSD": "EUR/USD", "GBPUSD": "GBP/USD", "USDJPY": "USD/JPY", "AUDUSD": "AUD/USD",
    "BITCOIN": "BTC/USD", "BTC": "BTC/USD", "BTCUSD": "BTC/USD", "ETHEREUM": "ETH/USD",
    "ETH": "ETH/USD", "ETHUSD": "ETH/USD",
    # Free data plans do not include cash indices, so US ETFs stand in (labelled in output).
    "SP500": "SPY", "S&P500": "SPY", "NASDAQ": "QQQ", "NAS100": "QQQ", "DOW": "DIA", "US30": "DIA",
}
PROXIES = {"SPY": "ETF proxy for the S&P 500", "QQQ": "ETF proxy for the Nasdaq 100",
           "DIA": "ETF proxy for the Dow Jones"}

_cache = {}
_lock = threading.Lock()


class MarketError(Exception):
    pass


def normalize(symbol):
    s = str(symbol).upper().replace(" ", "")
    s = ALIASES.get(s, s)
    if not s or len(s) > 15 or not all(c.isalnum() or c in "/.&" for c in s):
        raise MarketError("Unrecognised symbol.")
    return s


def _parse_time(text):
    fmt = "%Y-%m-%d %H:%M:%S" if " " in text else "%Y-%m-%d"
    return datetime.strptime(text, fmt).replace(tzinfo=timezone.utc).timestamp()


def candles(symbol, interval="1h", size=300):
    """Oldest-first list of candles. Cached 60s to save free-plan credits."""
    symbol = normalize(symbol)
    if interval not in INTERVALS:
        raise MarketError("Unsupported timeframe.")
    if not config.TWELVEDATA_API_KEY:
        raise MarketError("Market data unavailable: TWELVEDATA_API_KEY is not set.")
    key = (symbol, interval)
    with _lock:
        hit = _cache.get(key)
        if hit and time.time() - hit[0] < 60:
            return hit[1]
    try:
        res = requests.get(f"{config.TWELVEDATA_URL}/time_series", timeout=20, params={
            "symbol": symbol, "interval": interval, "outputsize": size, "timezone": "UTC"},
            headers={"Authorization": f"apikey {config.TWELVEDATA_API_KEY}"})
        body = res.json()
    except (requests.RequestException, ValueError):
        raise MarketError("Market data unavailable: could not reach the provider.")
    if body.get("status") == "error" or "values" not in body:
        raise MarketError(f"Data unavailable for {symbol}: {body.get('message', 'no data returned')[:200]}")
    data = [{"t": _parse_time(v["datetime"]), "o": float(v["open"]), "h": float(v["high"]),
             "l": float(v["low"]), "c": float(v["close"])} for v in body["values"]]
    data.sort(key=lambda c: c["t"])
    with _lock:
        _cache[key] = (time.time(), data)
    return data


def status(data, interval, now=None):
    """Say honestly how fresh the newest bar is."""
    now = now or time.time()
    age = now - data[-1]["t"]
    sec = INTERVALS[interval]
    # Daily bars are stamped at midnight, so they get one extra bar of slack.
    if age <= sec * (2 if interval == "1day" else 1) + 180:
        return "CURRENT"
    return "STALE / MARKET CLOSED"


def closed_only(data, interval, now=None):
    """Drop the still-forming bar so indicators never repaint."""
    now = now or time.time()
    return [c for c in data if c["t"] + INTERVALS[interval] <= now]
