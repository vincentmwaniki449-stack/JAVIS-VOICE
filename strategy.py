"""Rule-based signal engine. The AI model never decides BUY/SELL; these rules do.
Not backtested: treat output as a structured second opinion, not a prediction."""
import time
from datetime import datetime, timezone

import indicators as ind
import market_data as md

HIGHER = {"15min": "1h", "1h": "4h", "4h": "1day", "1day": None}
MIN_BARS = 210
MIN_SCORE = 4  # out of 6
MIN_RR = 1.5


def iso(ts):
    return datetime.fromtimestamp(ts, timezone.utc).strftime("%Y-%m-%d %H:%M UTC")


def trend_of(closes):
    fast, slow = ind.ema_series(closes, 20), ind.ema_series(closes, 50)
    if not fast or not slow:
        return 0
    if fast[-1] > slow[-1] and closes[-1] > slow[-1]:
        return 1
    if fast[-1] < slow[-1] and closes[-1] < slow[-1]:
        return -1
    return 0


def rnd(x, price):
    return round(x, 2 if price >= 500 else 3 if price >= 20 else 5)


def evaluate(symbol, interval, raw, higher_raw=None, now=None):
    now = now or time.time()
    data = md.closed_only(raw, interval, now)
    latest = raw[-1]
    status = md.status(raw, interval, now)
    result = {
        "instrument": symbol, "note": md.PROXIES.get(symbol), "timeframe": interval,
        "price": latest["c"], "data_timestamp": iso(latest["t"]) + " (bar open time)",
        "data_status": status, "action": "WAIT", "direction": "unclear",
        "entry": None, "stop_loss": None, "take_profit": None, "risk_reward": None,
        "reasoning": [], "confidence": "none", "invalidation": [], "levels": {},
    }
    why = result["reasoning"]
    if len(data) < MIN_BARS:
        why.append(f"Only {len(data)} closed candles; need {MIN_BARS} for a reliable read.")
        return result

    closes = [c["c"] for c in data]
    price = closes[-1]
    atr = ind.atr(data)
    if not atr or atr <= 0:
        why.append("No volatility in the data; cannot place a stop.")
        return result
    rsi = ind.rsi(closes)
    macd = ind.macd(closes)
    ema20, ema50 = ind.ema_series(closes, 20)[-1], ind.ema_series(closes, 50)[-1]
    sma200 = ind.sma(closes, 200)
    support, resistance = ind.levels(data, atr * 0.5)
    found = ind.patterns(data)
    prior = data[-21:-1]
    breakout = 1 if price > max(c["h"] for c in prior) else -1 if price < min(c["l"] for c in prior) else 0
    trend = trend_of(closes)

    higher = None
    if higher_raw:
        h = md.closed_only(higher_raw, HIGHER[interval], now)
        if len(h) >= 50:
            higher = trend_of([c["c"] for c in h])

    result["direction"] = {1: "bullish", -1: "bearish", 0: "sideways / mixed"}[trend]
    result["levels"] = {"support": [rnd(x, price) for x in support],
                        "resistance": [rnd(x, price) for x in resistance]}
    result["indicators"] = {"rsi14": round(rsi, 1), "macd_hist": rnd(macd["hist"], price),
                            "ema20": rnd(ema20, price), "ema50": rnd(ema50, price),
                            "sma200": rnd(sma200, price), "atr14": rnd(atr, price)}
    why.append(f"Trend (EMA20/EMA50): {result['direction']}.")
    why.append(f"Price is {'above' if price > sma200 else 'below'} the 200 SMA; RSI {rsi:.1f}; "
               f"MACD histogram {'positive' if macd['hist'] > 0 else 'negative'}.")
    if found:
        why.append("Candle pattern: " + ", ".join(n for n, _ in found) + ".")
    if breakout:
        why.append(f"{'Upward' if breakout > 0 else 'Downward'} breakout of the 20-bar range.")
    if higher is not None:
        why.append(f"{HIGHER[interval]} trend: {({1: 'bullish', -1: 'bearish', 0: 'mixed'})[higher]}.")
    if rsi > 70 or rsi < 30:
        why.append("RSI is stretched: reversal or pullback risk.")

    blockers = []
    if status != "CURRENT":
        blockers.append("Data is stale or the market is closed.")
    if abs(latest["c"] - price) > 0.5 * atr:
        blockers.append("Price has already moved away from the last closed candle.")
    if trend == 0:
        blockers.append("No clear trend.")
    if HIGHER[interval] and higher != trend:
        blockers.append("Higher timeframe does not confirm.")

    score = 0
    if trend:
        checks = [
            (price - sma200) * trend > 0,
            macd["hist"] * trend > 0,
            (macd["hist"] - macd["prev_hist"]) * trend > 0,
            (50 < rsi < 70) if trend > 0 else (30 < rsi < 50),
            breakout == trend or any(d == trend for _, d in found),
            higher == trend,
        ]
        score = sum(checks)
        if score < MIN_SCORE:
            blockers.append(f"Only {score} of 6 confirmations (need {MIN_SCORE}).")
        if (trend > 0 and rsi >= 70) or (trend < 0 and rsi <= 30):
            blockers.append("Momentum is overextended; do not chase.")
        if any(d == -trend for _, d in found):
            blockers.append("Latest candle pattern points the other way.")

    if trend and not blockers:
        # Stop: 1.5 ATR, widened to sit beyond a nearby swing level (max 3 ATR).
        distance = 1.5 * atr
        behind = support if trend > 0 else resistance
        if behind:
            beyond = abs(price - behind[0]) + 0.25 * atr
            if distance < beyond <= 3 * atr:
                distance = beyond
        reward = 2 * distance
        ahead = resistance if trend > 0 else support
        if ahead:
            room = abs(ahead[0] - price) - 0.1 * atr
            reward = min(reward, room)
        if reward / distance < MIN_RR - 1e-9:
            blockers.append(f"Opposing level is too close for {MIN_RR}:1 reward to risk.")
        else:
            result.update(
                action="BUY" if trend > 0 else "SELL",
                entry=rnd(price, price),
                stop_loss=rnd(price - trend * distance, price),
                take_profit=rnd(price + trend * reward, price),
                risk_reward=round(reward / distance, 2),
                atr=atr,
                confidence=f"{'moderate' if score >= 5 else 'low'} ({score}/6 checks; "
                           "not a win probability)",
                invalidation=[
                    f"A {interval} candle closes beyond {rnd(price - trend * distance, price)}.",
                    f"A {interval} candle closes back {'below' if trend > 0 else 'above'} EMA50 ({rnd(ema50, price)}).",
                    f"Price moves more than {rnd(0.5 * atr, price)} from entry before you act.",
                    "Two candles pass without entry, or high-impact news is due (check a calendar).",
                ])
    if result["action"] == "WAIT":
        why.extend("WAIT: " + b for b in blockers)
        watch = []
        if resistance:
            watch.append(f"A close above resistance {rnd(resistance[0], price)}")
        if support:
            watch.append(f"a close below support {rnd(support[0], price)}")
        result["entry"] = " or ".join(watch) + " (then re-analyze)." if watch else "Re-analyze after more candles close."
        result["invalidation"] = ["No trade is proposed."]
    return result


def analyze(symbol, interval="1h"):
    symbol = md.normalize(symbol)
    raw = md.candles(symbol, interval)
    higher_raw, warn = None, None
    if HIGHER.get(interval):
        try:
            higher_raw = md.candles(symbol, HIGHER[interval])
        except md.MarketError as e:
            warn = str(e)
    result = evaluate(symbol, interval, raw, higher_raw)
    if warn:
        result["reasoning"].append("Higher timeframe unavailable: " + warn)
    return result
