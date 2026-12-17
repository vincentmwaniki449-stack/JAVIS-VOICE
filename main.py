"""Web server. Run: uvicorn main:app --host 0.0.0.0 --port 8000"""
import logging
from pathlib import Path

from starlette.applications import Starlette
from starlette.concurrency import run_in_threadpool
from starlette.responses import FileResponse, JSONResponse, Response
from starlette.routing import Route

import affiliate
import alerts
import assistant
import auth
import config
import db
import market_data as md
import paper
import reminders
import risk
import voice

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("jarvis")
ROOT = Path(__file__).parent
db.init()

# Only these files are ever served. Python source is never public.
PUBLIC = {"": "index.html", "app.js": "app.js", "style.css": "style.css",
          "manifest.json": "manifest.json", "icon.svg": "icon.svg"}
HEADERS = {
    "X-Content-Type-Options": "nosniff", "X-Frame-Options": "DENY", "Referrer-Policy": "no-referrer",
    "Content-Security-Policy": "default-src 'self'; media-src 'self' blob: data:; img-src 'self' data:",
    "Cache-Control": "no-cache",
}


async def static(request):
    name = PUBLIC[request.url.path.lstrip("/")]
    return FileResponse(ROOT / name, headers=HEADERS)


def api(path, fn, method="GET", protected=True):
    async def endpoint(request):
        if protected:
            token = request.headers.get("authorization", "").removeprefix("Bearer ")
            if not auth.valid(token):
                return JSONResponse({"error": "Please log in."}, status_code=401)
        body = {}
        if method == "POST":
            if "application/json" not in request.headers.get("content-type", ""):
                return JSONResponse({"error": "JSON required."}, status_code=415)
            raw = await request.body()
            if len(raw) > 20_000:
                return JSONResponse({"error": "Request too large."}, status_code=413)
            try:
                import json
                body = json.loads(raw)
                assert isinstance(body, dict)
            except (ValueError, AssertionError):
                return JSONResponse({"error": "Bad JSON."}, status_code=400)
        try:
            out = await run_in_threadpool(fn, request, body)
        except (ValueError, TypeError, md.MarketError) as e:
            return JSONResponse({"error": str(e)}, status_code=400)
        except (assistant.AIError, voice.VoiceError) as e:
            return JSONResponse({"error": str(e)}, status_code=502)
        except Exception:
            log.exception("Unhandled error on %s", path)
            return JSONResponse({"error": "Server error. Check the logs."}, status_code=500)
        return out if isinstance(out, Response) else JSONResponse(out)
    return Route(path, endpoint, methods=[method])


def do_login(request, body):
    ip = request.headers.get("x-forwarded-for", "").split(",")[-1].strip() or (
        request.client.host if request.client else "?")
    return {"token": auth.login(body.get("password", ""), ip)}


def status(request, body):
    return {"ai": assistant.provider() is not None, "ai_provider": assistant.provider(),
            "voice": bool(config.ELEVENLABS_API_KEY and config.ELEVENLABS_VOICE_ID),
            "market": bool(config.TWELVEDATA_API_KEY),
            "database": "Postgres (permanent)" if config.DATABASE_URL else "SQLite file (temporary on free hosting)",
            "live_trading": False,
            "ai_model": assistant.model_name(), "voice_model": config.ELEVENLABS_MODEL,
            "voice_key": bool(voice.clean_setting(config.ELEVENLABS_API_KEY)),
            "voice_id": voice.clean_setting(config.ELEVENLABS_VOICE_ID),
            # Anything other than the real provider address is labelled as a test feed.
            "test_feed": config.TWELVEDATA_URL != "https://api.twelvedata.com"}


def market(request, body):
    q = request.query_params
    symbol, interval = md.normalize(q.get("symbol", "XAU/USD")), q.get("interval", "1h")
    signal = assistant.run_analysis(symbol, interval)
    return {"signal": signal, "candles": md.candles(symbol, interval)[-80:]}


def speak(request, body):
    audio = voice.speak(body.get("text", ""), body.get("speed", 1.0), body.get("voice_id"))
    return Response(audio, media_type="audio/mpeg")


def trade_close(request, body):
    paper.close(str(body.get("id", "")))
    return {"ok": True}


def reminder_done(request, body):
    reminders.done(str(body.get("id", "")))
    return {"ok": True}


routes = [Route("/" + p, static) for p in PUBLIC] + [
    api("/health", lambda r, b: {"ok": True}, protected=False),
    api("/api/login", do_login, "POST", protected=False),
    api("/api/status", status),
    api("/api/chat", lambda r, b: assistant.chat(b.get("text", ""), b.get("tz", "UTC")), "POST"),
    api("/api/tts", speak, "POST"),
    api("/api/market", market),
    api("/api/scan", lambda r, b: {"results": assistant.scan()}),
    api("/api/portfolio", lambda r, b: paper.portfolio()),
    api("/api/trade/open", lambda r, b: paper.open_from_signal(str(b.get("signal_id", "")), b.get("confirmed")), "POST"),
    api("/api/trade/close", trade_close, "POST"),
    api("/api/risk", lambda r, b: risk.update(b), "POST"),
    api("/api/reminders", lambda r, b: {"reminders": reminders.pending()}),
    api("/api/reminders/add", lambda r, b: reminders.create(b.get("text", ""), b.get("due", "")), "POST"),
    api("/api/reminders/done", reminder_done, "POST"),
    api("/api/affiliate", lambda r, b: affiliate.summary()),
    api("/api/affiliate/add", lambda r, b: affiliate.add(b.get("name", ""), b.get("url", "")), "POST"),
    api("/api/affiliate/update", lambda r, b: affiliate.update(b.get("id", ""), b), "POST"),
    api("/api/affiliate/delete", lambda r, b: affiliate.delete(b.get("id", "")), "POST"),
    api("/api/alerts", lambda r, b: alerts.listing()),
    api("/api/alerts/add", lambda r, b: alerts.add(b.get("symbol", ""), b.get("direction"), b.get("price")), "POST"),
    api("/api/alerts/delete", lambda r, b: alerts.delete(b.get("id", "")), "POST"),
    api("/api/alerts/check", lambda r, b: alerts.check()),
]

app = Starlette(routes=routes)
