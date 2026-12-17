"""Risk limits and position sizing (account currency: USD)."""
import db

DEFAULTS = {"balance": 1000.0, "risk_pct": 1.0, "daily_loss_pct": 3.0,
            "max_positions": 3, "kill_switch": False}
# Hard ceilings the app will not let you exceed.
LIMITS = {"balance": (10, 10_000_000), "risk_pct": (0.1, 2.0),
          "daily_loss_pct": (0.5, 6.0), "max_positions": (1, 5)}
CONTRACTS = {"XAU/USD": 100, "XAG/USD": 5000}


def settings():
    return {**DEFAULTS, **(db.get("risk") or {})}


def update(changes):
    s = settings()
    for key, (low, high) in LIMITS.items():
        if key in changes:
            value = float(changes[key])
            if not low <= value <= high:
                raise ValueError(f"{key} must be between {low} and {high}.")
            s[key] = int(value) if key == "max_positions" else value
    if "kill_switch" in changes:
        s["kill_switch"] = changes["kill_switch"] is True
    db.put("risk", s)
    db.log("risk_settings", s)
    return s


def usd_per_quote(symbol, price):
    """USD value of one unit of the quote currency, or None if unknown."""
    if "/" not in symbol or symbol.endswith("/USD"):
        return 1.0
    if symbol.startswith("USD/"):
        return 1.0 / price
    return None


def size(symbol, entry, stop, balance, risk_pct):
    rate = usd_per_quote(symbol, entry)
    distance = abs(entry - stop)
    if rate is None or distance <= 0:
        return None
    amount = balance * risk_pct / 100
    units = amount / (distance * rate)
    contract = CONTRACTS.get(symbol)
    if contract is None and "/" in symbol and symbol.split("/")[0] not in ("BTC", "ETH"):
        contract = 100_000
    out = {"risk_usd": round(amount, 2), "units": round(units, 6)}
    if contract:
        out["standard_lots"] = round(units / contract, 4)
        out["note"] = (f"Assumes 1 lot = {contract:,} units. Check your broker's contract size and "
                       "minimum lot; if the minimum is bigger than this, skip the trade.")
    return out
