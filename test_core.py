"""Offline safety tests. Run: python -m unittest test_core -v
Uses made-up candles purely to exercise the code; the app itself never does."""
import os
import tempfile
import time
import unittest
from unittest import mock

os.environ["SQLITE_PATH"] = os.path.join(tempfile.mkdtemp(), "test.db")
os.environ.pop("DATABASE_URL", None)

import affiliate
import assistant
import alerts
import db
import indicators as ind
import market_data as md
import paper
import risk
import strategy
import voice


def series(step, n=300, end=None, sec=3600, start=100.0):
    """A zig-zag series drifting by `step` per bar, newest bar still forming."""
    end = end or time.time()
    first = end - (n - 1) * sec - 60
    out, price = [], start
    for i in range(n):
        o = price
        price = start + step * i + [0, .6, 1.0, .4, -.3][i % 5]
        out.append({"t": first + i * sec, "o": o, "h": max(o, price) + .3, "l": min(o, price) - .3, "c": price})
    return out


def signal(symbol="EUR/USD", **over):
    s = {"instrument": symbol, "action": "BUY", "timeframe": "1h", "entry": 100.0,
         "stop_loss": 98.0, "take_profit": 104.0, "atr": 1.0}
    s.update(over)
    paper.save_signal(s)
    return s["signal_id"]


def bar(price, t=None, h=None, l=None):
    return {"t": t or time.time() - 60, "o": price, "h": h or price, "l": l or price, "c": price}


class Indicators(unittest.TestCase):
    def test_basics(self):
        self.assertEqual(ind.sma([1, 2, 3, 4], 2), 3.5)
        self.assertEqual(ind.rsi(list(range(1, 40))), 100.0)
        self.assertEqual(ind.rsi([5.0] * 40), 50.0)
        flat = [{"o": 10, "h": 11, "l": 9, "c": 10}] * 30
        self.assertAlmostEqual(ind.atr(flat), 2.0)
        self.assertAlmostEqual(ind.macd([7.0] * 60)["hist"], 0.0)


class Strategy(unittest.TestCase):
    def test_waits_when_evidence_is_missing(self):
        self.assertEqual(strategy.evaluate("X", "1h", series(.1, n=50))["action"], "WAIT")
        old = series(.1, end=time.time() - 3 * 86400)
        r = strategy.evaluate("X", "1h", old, series(.4, sec=14400))
        self.assertEqual((r["action"], r["data_status"]), ("WAIT", "STALE / MARKET CLOSED"))
        no_higher = strategy.evaluate("X", "1h", series(.1), None)
        self.assertEqual(no_higher["action"], "WAIT")

    def test_any_signal_is_internally_consistent(self):
        seen = set()
        for step in (-.3, -.2, -.12, -.08, -.04, 0, .04, .08, .12, .2, .3):
            for n in range(260, 300):
                r = strategy.evaluate("X", "1h", series(step, n=n, start=200),
                                      series(step * 4, sec=14400, start=500))
                seen.add(r["action"])
                if r["action"] != "WAIT":
                    side = 1 if r["action"] == "BUY" else -1
                    self.assertGreater((r["entry"] - r["stop_loss"]) * side, 0)
                    self.assertGreater((r["take_profit"] - r["entry"]) * side, 0)
                    self.assertGreaterEqual(r["risk_reward"], 1.5)
        self.assertEqual(seen, {"BUY", "SELL", "WAIT"})


class Risk(unittest.TestCase):
    def test_sizing(self):
        self.assertEqual(risk.size("EUR/USD", 1.10, 1.095, 1000, 1)["standard_lots"], 0.02)
        self.assertEqual(risk.size("XAU/USD", 2000, 1990, 1000, 1)["standard_lots"], 0.01)
        self.assertIsNone(risk.size("EUR/GBP", .85, .84, 1000, 1))


class Paper(unittest.TestCase):
    def setUp(self):
        db.init()
        for t in ("trades", "signals", "kv", "logs"):
            db.run(f"DELETE FROM {t}")
        self.price = 100.0
        p = mock.patch.object(md, "candles", lambda *a, **k: [bar(self.price)])
        p.start()
        self.addCleanup(p.stop)

    def refused(self, sid, text, confirmed=True):
        with self.assertRaisesRegex(ValueError, text):
            paper.open_from_signal(sid, confirmed)

    def test_confirmation_and_duplicates(self):
        sid = signal()
        self.refused(sid, "confirmation", confirmed="yes")
        paper.open_from_signal(sid, True)
        self.refused(sid, "Duplicate")
        self.refused(signal(), "already hold")

    def test_kill_switch_and_limits(self):
        risk.update({"kill_switch": True})
        self.refused(signal(), "Emergency")
        risk.update({"kill_switch": False, "max_positions": 1})
        paper.open_from_signal(signal(), True)
        self.refused(signal("GBP/USD"), "Maximum open")
        with self.assertRaises(ValueError):
            risk.update({"risk_pct": 50})

    def test_daily_loss_limit(self):
        risk.update({"daily_loss_pct": 2, "risk_pct": 1, "max_positions": 5})
        paper.open_from_signal(signal("EUR/USD"), True)
        paper.open_from_signal(signal("GBP/USD"), True)
        self.refused(signal("AUD/USD"), "Daily loss")

    def test_price_moved(self):
        sid = signal()
        self.price = 101.0
        self.refused(sid, "moved too far")

    def test_stop_loss_closes_and_is_journalled(self):
        paper.open_from_signal(signal(), True)
        self.price = 97.5
        paper.monitor()
        s = paper.stats()
        self.assertEqual((s["closed_trades"], s["losses"]), (1, 1))
        self.assertLess(s["net_pnl_usd"], 0)

    def test_both_levels_in_one_bar_counts_as_stop(self):
        paper.open_from_signal(signal(), True)
        with mock.patch.object(md, "candles", lambda *a, **k: [bar(100, t=time.time() + 1, h=105, l=97)]):
            paper.monitor()
        self.assertEqual(db.rows("SELECT note FROM trades")[0]["note"], "stop-loss hit")


class Additions(unittest.TestCase):
    def setUp(self):
        db.init()
        for t in ("affiliate", "alerts"):
            db.run(f"DELETE FROM {t}")

    def test_affiliate_totals_and_validation(self):
        with self.assertRaises(ValueError):
            affiliate.add("Bad", "javascript:alert(1)")
        item = affiliate.add("Phone", "https://example.com/p")["items"][0]
        t = affiliate.update(item["id"], {"clicks": 200, "orders": 5, "commission": 750})["totals"]
        self.assertEqual((t["conversion_pct"], t["commission"]), (2.5, 750))
        for bad in (-1, "nan", "inf"):
            with self.assertRaises(ValueError):
                affiliate.update(item["id"], {"clicks": bad})

    def test_alert_fires_once_and_never_on_stale_data(self):
        alerts.add("gold", "above", 100)
        with mock.patch.object(md, "candles", lambda *a: [bar(101, t=time.time() - 86400)]):
            self.assertEqual(alerts.check()["fired"], [])
        with mock.patch.object(md, "candles", lambda *a: [bar(101)]):
            self.assertEqual(len(alerts.check()["fired"]), 1)
            self.assertEqual(alerts.check()["fired"], [])

    def test_alert_symbol_limit(self):
        for s in ("gold", "EURUSD", "BTC"):
            alerts.add(s, "below", 1)
        with self.assertRaises(ValueError):
            alerts.add("ETH", "below", 1)


class Voice(unittest.TestCase):
    ID = "AbCdEf123456GhIj7890"

    def call(self, status=200, body=None, ctype="audio/mpeg", key="k", env_id=None, **kw):
        res = mock.Mock(ok=status < 400, status_code=status, content=b"mp3",
                        headers={"content-type": ctype})
        res.json.return_value = body or {}
        with mock.patch.object(voice.config, "ELEVENLABS_API_KEY", key), \
             mock.patch.object(voice.config, "ELEVENLABS_VOICE_ID", self.ID if env_id is None else env_id), \
             mock.patch.object(voice.requests, "post", return_value=res) as post:
            return voice.speak("Hello.", **kw), post

    def refused(self, text, **kw):
        with self.assertRaisesRegex(voice.VoiceError, text):
            self.call(**kw)

    def test_uses_exactly_the_selected_voice(self):
        audio, post = self.call(env_id=f' "{self.ID}" ', speed=9)
        self.assertEqual(audio, b"mp3")
        self.assertTrue(post.call_args[0][0].endswith("/text-to-speech/" + self.ID))
        self.assertEqual(post.call_args[1]["json"]["voice_settings"]["speed"], 1.2)
        _, post = self.call(voice_id="Zz" * 10)
        self.assertTrue(post.call_args[0][0].endswith("Zz" * 10))

    def test_missing_and_invalid_settings(self):
        self.refused("ELEVENLABS_API_KEY", key="")
        self.refused("ELEVENLABS_VOICE_ID", env_id="")
        for bad in ("Rachel", "../../v1/user", "a b c d e f g h i j"):
            self.refused("not valid", voice_id=bad)

    def test_provider_errors_are_explained(self):
        d = lambda **kw: {"detail": kw}
        self.refused("rejected the API key", status=401, body=d(code="invalid_api_key"))
        self.refused("cannot find this voice", status=404, body=d(code="voice_not_found"))
        self.refused("credits are used up", status=401, body=d(status="quota_exceeded"))
        self.refused("permission", status=401, body=d(status="missing_permissions"))
        self.refused("paid plan", status=402, body=d(code="paid_plan_required"))
        self.refused("busy", status=429)
        self.refused("temporary", status=503)
        self.refused("did not return audio", ctype="text/html")

    def test_connection_failure(self):
        with mock.patch.object(voice.config, "ELEVENLABS_API_KEY", "k"), \
             mock.patch.object(voice.requests, "post", side_effect=voice.requests.ConnectionError):
            with self.assertRaisesRegex(voice.VoiceError, "Could not connect"):
                voice.speak("Hi", voice_id=self.ID)


class Claude(unittest.TestCase):
    def setUp(self):
        db.init()
        db.run("DELETE FROM messages")
        self.cfg = [mock.patch.object(assistant.config, "ANTHROPIC_API_KEY", "k"),
                    mock.patch.object(assistant.config, "AI_PROVIDER", "auto")]
        for p in self.cfg:
            p.start()
            self.addCleanup(p.stop)

    @staticmethod
    def reply(status=200, **data):
        r = mock.Mock(ok=status < 400, status_code=status)
        r.json.return_value = data
        return r

    def test_plain_reply_ignores_thinking_blocks_and_sends_no_forbidden_fields(self):
        ok = self.reply(model="claude-opus-5-5", stop_reason="end_turn", content=[
            {"type": "thinking", "thinking": "", "signature": "s"}, {"type": "text", "text": "Good day, Sir."}])
        with mock.patch.object(assistant.requests, "post", return_value=ok) as post:
            out = assistant.chat("hello")
        body = post.call_args[1]["json"]
        self.assertEqual(out["reply"], "Good day, Sir.")
        self.assertEqual(out["model"], "claude-opus-5-5")
        self.assertEqual(body["model"], "claude-opus-5-5")
        for forbidden in ("temperature", "top_p", "top_k", "thinking", "tool_choice"):
            self.assertNotIn(forbidden, body)
        self.assertEqual(post.call_args[1]["headers"]["anthropic-version"], "2023-06-01")

    def test_tool_loop_returns_thinking_blocks_unmodified(self):
        asked = [{"type": "thinking", "thinking": "", "signature": "sig"},
                 {"type": "tool_use", "id": "tu_1", "name": "list_reminders", "input": {}}]
        first = self.reply(model="m", stop_reason="tool_use", content=asked)
        last = self.reply(model="m", stop_reason="end_turn", content=[{"type": "text", "text": "None pending."}])
        sent = []
        def fake(url, json=None, **kw):
            sent.append(__import__("copy").deepcopy(json["messages"]))
            return first if len(sent) == 1 else last
        with mock.patch.object(assistant.requests, "post", side_effect=fake):
            out = assistant.chat("what reminders do I have?")
        self.assertEqual(out["reply"], "None pending.")
        self.assertEqual(sent[1][-2], {"role": "assistant", "content": asked})
        result = sent[1][-1]["content"][0]
        self.assertEqual((result["type"], result["tool_use_id"]), ("tool_result", "tu_1"))

    def test_falls_back_when_model_unavailable_and_explains_errors(self):
        missing = self.reply(404, error={"type": "not_found_error", "message": "model: claude-opus-5-5"})
        good = self.reply(model="claude-sonnet-5-5", stop_reason="end_turn", content=[{"type": "text", "text": "Hi."}])
        with mock.patch.object(assistant.requests, "post", side_effect=[missing, good]) as post:
            self.assertEqual(assistant.chat("hi")["model"], "claude-sonnet-5-5")
        self.assertEqual(post.call_args_list[1][1]["json"]["model"], "claude-sonnet-5-5")
        for status, body, text in [(401, {"error": {"type": "authentication_error"}}, "rejected the API key"),
                                   (400, {"error": {"message": "Your credit balance is too low"}}, "no credit"),
                                   (429, {"error": {}}, "too many requests")]:
            with mock.patch.object(assistant.requests, "post", return_value=self.reply(status, **body)) as post:
                with self.assertRaisesRegex(assistant.AIError, text):
                    assistant.chat("hi")
            self.assertEqual(post.call_count, 1)  # a bad key or limit is not retried on another model

    def test_tool_loop_stays_on_the_fallback_model(self):
        missing = self.reply(404, error={"type": "not_found_error", "message": "model"})
        tool = self.reply(model="claude-sonnet-5-5", stop_reason="tool_use", content=[
            {"type": "tool_use", "id": "t", "name": "list_reminders", "input": {}}])
        done = self.reply(model="claude-sonnet-5-5", stop_reason="end_turn", content=[{"type": "text", "text": "Done."}])
        with mock.patch.object(assistant.requests, "post", side_effect=[missing, tool, done]) as post:
            self.assertEqual(assistant.chat("reminders?")["reply"], "Done.")
        self.assertEqual([c[1]["json"]["model"] for c in post.call_args_list],
                         ["claude-opus-5-5", "claude-sonnet-5-5", "claude-sonnet-5-5"])

    def test_provider_choice(self):
        self.assertEqual(assistant.provider(), "claude")
        with mock.patch.object(assistant.config, "ANTHROPIC_API_KEY", ""):
            self.assertIsNone(assistant.provider())
            with mock.patch.object(assistant.config, "GEMINI_API_KEY", "g"):
                self.assertEqual(assistant.provider(), "gemini")


if __name__ == "__main__":
    unittest.main()
