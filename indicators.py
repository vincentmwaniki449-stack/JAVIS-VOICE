"""Pure-Python technical indicators. Lists are oldest-first."""


def sma(values, n):
    return sum(values[-n:]) / n if len(values) >= n else None


def ema_series(values, n):
    if len(values) < n:
        return []
    k = 2 / (n + 1)
    out = [sum(values[:n]) / n]
    for v in values[n:]:
        out.append(v * k + out[-1] * (1 - k))
    return out


def rsi(closes, n=14):
    if len(closes) <= n:
        return None
    diffs = [b - a for a, b in zip(closes, closes[1:])]
    gain = sum(max(d, 0) for d in diffs[:n]) / n
    loss = sum(max(-d, 0) for d in diffs[:n]) / n
    for d in diffs[n:]:
        gain = (gain * (n - 1) + max(d, 0)) / n
        loss = (loss * (n - 1) + max(-d, 0)) / n
    if loss == 0:
        return 100.0 if gain else 50.0
    return 100 - 100 / (1 + gain / loss)


def macd(closes, fast=12, slow=26, signal=9):
    if len(closes) < slow + signal:
        return None
    f, s = ema_series(closes, fast), ema_series(closes, slow)
    line = [a - b for a, b in zip(f[-len(s):], s)]
    sig = ema_series(line, signal)
    return {"macd": line[-1], "signal": sig[-1], "hist": line[-1] - sig[-1],
            "prev_hist": line[-2] - sig[-2] if len(sig) > 1 else 0.0}


def atr(candles, n=14):
    if len(candles) <= n:
        return None
    tr = [max(c["h"] - c["l"], abs(c["h"] - p["c"]), abs(c["l"] - p["c"]))
          for p, c in zip(candles, candles[1:])]
    value = sum(tr[:n]) / n
    for x in tr[n:]:
        value = (value * (n - 1) + x) / n
    return value


def levels(candles, tolerance, wing=3, lookback=150):
    """Support/resistance from swing highs and lows, merged when close together."""
    c = candles[-lookback:]
    points = []
    for i in range(wing, len(c) - wing):
        window = c[i - wing:i + wing + 1]
        if c[i]["h"] == max(x["h"] for x in window):
            points.append(c[i]["h"])
        if c[i]["l"] == min(x["l"] for x in window):
            points.append(c[i]["l"])
    groups = []
    for p in sorted(points):
        if groups and p - groups[-1][-1] <= tolerance:
            groups[-1].append(p)
        else:
            groups.append([p])
    price = c[-1]["c"]
    merged = [sum(g) / len(g) for g in groups]
    support = sorted((x for x in merged if x < price), reverse=True)[:3]
    resistance = sorted(x for x in merged if x > price)[:3]
    return support, resistance


def patterns(candles):
    """Returns [(name, +1 bullish / -1 bearish)] for the latest closed bar."""
    p, c = candles[-2], candles[-1]
    out = []
    body = abs(c["c"] - c["o"])
    rng = c["h"] - c["l"]
    if c["c"] > c["o"] and p["c"] < p["o"] and c["c"] >= p["o"] and c["o"] <= p["c"]:
        out.append(("bullish engulfing", 1))
    if c["c"] < c["o"] and p["c"] > p["o"] and c["c"] <= p["o"] and c["o"] >= p["c"]:
        out.append(("bearish engulfing", -1))
    if rng > 0 and body < rng * 0.35:
        if min(c["o"], c["c"]) - c["l"] > rng * 0.6:
            out.append(("bullish pin bar", 1))
        if c["h"] - max(c["o"], c["c"]) > rng * 0.6:
            out.append(("bearish pin bar", -1))
    return out
