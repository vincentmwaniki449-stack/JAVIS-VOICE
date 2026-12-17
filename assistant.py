"""Conversation engine: Claude (or Gemini) with tools. No tool can open, change or close a trade."""
import json
import time
from datetime import datetime
from zoneinfo import ZoneInfo

import requests

import config
import db
import market_data as md
import paper
import reminders
import risk
import strategy

WATCHLIST = ["XAU/USD", "EUR/USD", "GBP/USD", "BTC/USD"]


class AIError(Exception):
    pass


def run_analysis(symbol, interval="1h"):
    result = strategy.analyze(symbol, interval)
    if result["action"] != "WAIT":
        s = risk.settings()
        result["position_size"] = risk.size(result["instrument"], result["entry"],
                                            result["stop_loss"], s["balance"], s["risk_pct"])
        paper.save_signal(result)
    return result


def scan():
    out = []
    for symbol in WATCHLIST:  # 4 symbols x 2 timeframes = 8 free-plan credits
        try:
            out.append(run_analysis(symbol))
        except md.MarketError as e:
            out.append({"instrument": symbol, "action": "UNAVAILABLE", "error": str(e)})
    return out


def _fn(name, description, props=None, required=()):
    d = {"name": name, "description": description}
    if props:
        d["parameters"] = {"type": "object", "required": list(required),
                           "properties": {k: {"type": "string", "description": v} for k, v in props.items()}}
    return d


TOOLS = [
    _fn("analyze_market", "Run the rule-based technical analysis for one instrument.",
        {"symbol": "e.g. XAU/USD, EUR/USD, BTC/USD, SPY", "interval": "15min, 1h, 4h or 1day"}, ["symbol"]),
    _fn("scan_markets", "Scan the watchlist (gold, EUR/USD, GBP/USD, bitcoin) for setups."),
    _fn("trading_performance", "Paper-trading daily, weekly and all-time results."),
    _fn("create_reminder", "Save a reminder.",
        {"text": "What to remind", "due_iso": "ISO 8601 with UTC offset"}, ["text", "due_iso"]),
    _fn("list_reminders", "List pending reminders."),
]


def call_tool(name, args, charts):
    try:
        if name == "analyze_market":
            r = run_analysis(args.get("symbol", ""), args.get("interval") or "1h")
            charts.append(r)
            return r
        if name == "scan_markets":
            found = scan()
            charts.extend(r for r in found if r["action"] in ("BUY", "SELL"))
            return {"results": found}
        if name == "trading_performance":
            return paper.report()
        if name == "create_reminder":
            return reminders.create(args.get("text", ""), args.get("due_iso", ""))
        if name == "list_reminders":
            return {"reminders": reminders.pending()}
        return {"error": "unknown tool"}
    except (md.MarketError, ValueError) as e:
        return {"error": str(e)}


def system_prompt(tz):
    try:
        now = datetime.now(ZoneInfo(tz))
    except Exception:
        tz, now = "UTC", datetime.now(ZoneInfo("UTC"))
    return f"""You are JARVIS, a personal AI operator with a calm female voice. Address your owner as "{config.OWNER_TITLE}".
Current time: {now.isoformat(timespec='minutes')} ({tz}).
Replies are read aloud: be brief and plain, no markdown tables.
Trading rules:
- Never state a price or signal unless a tool returned it in this turn. Never override a WAIT.
- For a recommendation give: instrument, price and data timestamp, direction, entry or condition, stop-loss, take-profit, risk-to-reward, reasoning, confidence, invalidation.
- Never promise profit. You cannot place trades; the owner may open PAPER trades using the button on a signal.
- You have no news feed, economic calendar or web search yet. Say so if asked about news or current events.
Other limits: you cannot control the phone, send messages, make calls or access Jumia. You can draft messages, product descriptions, captions and video scripts, and give guided steps. Do not invent product sales data or commissions.
Reminders only alert while the app is open; suggest the calendar button for a reliable phone alert."""


def _generate(contents, tz):
    if not config.GEMINI_API_KEY:
        raise AIError("The AI brain is not connected yet: set GEMINI_API_KEY on the server.")
    body = {"systemInstruction": {"parts": [{"text": system_prompt(tz)}]},
            "contents": contents, "tools": [{"functionDeclarations": TOOLS}]}
    last = "no response"
    models = [config.GEMINI_MODEL]
    # Do not switch models mid-way through a tool call (signatures are model-specific).
    if not any("functionResponse" in p for c in contents for p in c["parts"]):
        models.append(config.GEMINI_FALLBACK_MODEL)
    for model in dict.fromkeys(m for m in models if m):
        try:
            res = requests.post(f"{config.GEMINI_URL}/models/{model}:generateContent",
                                headers={"x-goog-api-key": config.GEMINI_API_KEY}, json=body, timeout=60)
            data = res.json()
        except (requests.RequestException, ValueError):
            last = "could not reach Google"
            continue
        if res.ok and data.get("candidates"):
            return data["candidates"][0].get("content", {})
        last = data.get("error", {}).get("message", f"HTTP {res.status_code}")[:200]
    raise AIError(f"AI request failed: {last}")


def provider():
    """Which AI brain is active, or None if no key is set."""
    if config.AI_PROVIDER == "gemini" and config.GEMINI_API_KEY:
        return "gemini"
    if config.ANTHROPIC_API_KEY and config.AI_PROVIDER != "gemini":
        return "claude"
    return "gemini" if config.GEMINI_API_KEY else None


def model_name():
    return {"claude": config.ANTHROPIC_MODEL, "gemini": config.GEMINI_MODEL}.get(provider(), "")


# ---------- Claude (Anthropic Messages API) ----------
CLAUDE_TOOLS = [
    {"name": t["name"], "description": t["description"],
     "input_schema": t.get("parameters") or {"type": "object", "properties": {}}}
    for t in TOOLS
]
used = {"model": "", "requested": ""}  # the model that answered most recently


def _claude_error(status, body):
    err = body.get("error", {}) if isinstance(body, dict) else {}
    kind, message = str(err.get("type", "")), str(err.get("message", ""))[:200]
    if status == 401:
        return "Anthropic rejected the API key. Check ANTHROPIC_API_KEY in Render."
    if "credit balance" in message.lower():
        return "Your Anthropic account has no credit. Add credit in the Anthropic Console under Billing."
    if status == 403:
        return "This Anthropic key is not allowed to use that model or service. " + message
    if status == 429:
        return "Anthropic says you are sending too many requests or hit a limit. Wait a minute and try again."
    if status in (500, 529):
        return "Anthropic is overloaded or having a problem. Try again shortly."
    return f"Anthropic refused the request ({status} {kind}). {message}".strip()


def _generate_claude(messages, tz, pinned=None):
    key = config.ANTHROPIC_API_KEY
    if not key:
        raise AIError("The AI brain is not connected yet: set ANTHROPIC_API_KEY on the server.")
    # Once a model has answered, stay on it for the rest of that tool call: switching would break thinking blocks.
    models = [pinned] if pinned else [config.ANTHROPIC_MODEL, config.ANTHROPIC_FALLBACK_MODEL]
    last = "no response"
    for model in dict.fromkeys(m for m in models if m):
        # No temperature or thinking fields: Opus 5.5 rejects them.
        body = {"model": model, "max_tokens": 4096, "system": system_prompt(tz),
                "messages": messages, "tools": CLAUDE_TOOLS}
        try:
            res = requests.post(f"{config.ANTHROPIC_URL}/messages", json=body, timeout=(10, 120),
                                headers={"x-api-key": key, "anthropic-version": "2023-06-01"})
            data = res.json()
        except requests.Timeout:
            last = "Claude took too long to answer. Try again."
            continue
        except (requests.RequestException, ValueError):
            last = "Could not reach Anthropic. Check your internet and the API key."
            continue
        if res.ok and isinstance(data.get("content"), list):
            used["model"], used["requested"] = data.get("model") or model, model
            return data
        last = _claude_error(res.status_code, data)
        # Only an unavailable model is worth retrying with the fallback model.
        if res.status_code not in (403, 404):
            break
    raise AIError(last)


def _chat_claude(history, text, tz, charts):
    messages = [{"role": "assistant" if m["role"] == "model" else "user", "content": m["text"]} for m in history]
    messages.append({"role": "user", "content": text})
    pinned = None
    for _ in range(5):
        data = _generate_claude(messages, tz, pinned)
        pinned = used["requested"]
        blocks = data["content"]
        calls = [b for b in blocks if b.get("type") == "tool_use"]
        if data.get("stop_reason") != "tool_use" or not calls:
            if data.get("stop_reason") == "refusal":
                return "I cannot help with that request."
            return "".join(b.get("text", "") for b in blocks if b.get("type") == "text").strip()
        messages.append({"role": "assistant", "content": blocks})  # exactly as received, thinking blocks included
        messages.append({"role": "user", "content": [
            {"type": "tool_result", "tool_use_id": c["id"],
             "content": json.dumps(call_tool(c["name"], c.get("input") or {}, charts), default=str)}
            for c in calls]})
    return ""


def _chat_gemini(history, text, tz, charts):
    contents = [{"role": m["role"], "parts": [{"text": m["text"]}]} for m in history]
    contents.append({"role": "user", "parts": [{"text": text}]})
    for _ in range(4):
        content = _generate(contents, tz)
        parts = content.get("parts", [])
        calls = [p["functionCall"] for p in parts if "functionCall" in p]
        if not calls:
            return "".join(p.get("text", "") for p in parts if not p.get("thought")).strip()
        contents.append(content)  # keep untouched: Gemini needs its thought signatures back
        answers = []
        for c in calls:
            response = {"name": c["name"], "response": call_tool(c["name"], c.get("args") or {}, charts)}
            if c.get("id"):
                response["id"] = c["id"]
            answers.append({"functionResponse": response})
        contents.append({"role": "user", "parts": answers})
    return ""


def chat(text, tz="UTC"):
    text = str(text).strip()[:4000]
    if not text:
        raise AIError("Say or type something first.")
    brain = provider()
    if brain is None:
        raise AIError("The AI brain is not connected yet: set ANTHROPIC_API_KEY on the server.")
    history = db.rows("SELECT role,text FROM messages ORDER BY ts DESC LIMIT 12")[::-1]
    while history and history[0]["role"] != "user":
        history.pop(0)
    charts = []
    reply = (_chat_claude if brain == "claude" else _chat_gemini)(history, text, tz, charts)
    reply = reply or "I could not complete that. Please try again."
    now = time.time()
    db.run("INSERT INTO messages VALUES (?,?,?,?)", (db.new_id(), now, "user", text))
    db.run("INSERT INTO messages VALUES (?,?,?,?)", (db.new_id(), now + 0.001, "model", reply))
    return {"reply": reply, "signals": charts,
            "model": (used["model"] if brain == "claude" else config.GEMINI_MODEL)}
