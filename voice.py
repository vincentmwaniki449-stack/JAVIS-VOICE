"""ElevenLabs text-to-speech. The API key is read from the server environment only."""
import logging
import re

import requests

import config

log = logging.getLogger("jarvis.voice")
MAX_CHARS = 700  # protects your monthly credits
VOICE_ID = re.compile(r"[A-Za-z0-9]{10,40}")


class VoiceError(Exception):
    pass


def clean_setting(value):
    """Remove spaces and quote marks that often come along when pasting on a phone."""
    return str(value or "").strip().strip("\"'").strip()


def shorten(text):
    if len(text) <= MAX_CHARS:
        return text
    cut = text[:MAX_CHARS]
    end = max(cut.rfind(mark) for mark in (". ", "! ", "? ", ".\n"))
    return cut[:end + 1] if end > 200 else cut.rsplit(" ", 1)[0]


def explain(status, body):
    """Turn an ElevenLabs error into an instruction the owner can act on."""
    detail = body.get("detail") if isinstance(body, dict) else None
    detail = detail if isinstance(detail, dict) else {"message": str(detail or "")}
    code = str(detail.get("code") or detail.get("status") or "")
    message = str(detail.get("message") or "")[:160]
    both = f"{code} {message}".lower()

    if "quota" in both or code == "insufficient_credits":
        return "Your ElevenLabs credits are used up. Check usage in your ElevenLabs account."
    if "permission" in both:
        return "Your ElevenLabs API key lacks Text to Speech permission. Edit the key or create a new one."
    if code in ("voice_not_found", "invalid_voice_id") or status == 404 and "voice" in both:
        return ("ElevenLabs cannot find this voice ID. Copy it again from My Voices, "
                "and make sure the voice is in the same account as the API key.")
    if (status == 402 or code in ("subscription_required", "voice_access_denied", "paid_plan_required")
            or "library voice" in both or "paid_plan" in both):
        return ("Your ElevenLabs plan cannot use this voice through the API. Voice Library voices need "
                "a paid plan. " + message)
    if status == 401 and ("unusual" in both):
        return "ElevenLabs has restricted free use for this account or server. " + message
    if status == 401:
        return "ElevenLabs rejected the API key. Check ELEVENLABS_API_KEY in Render."
    if status == 429:
        return "ElevenLabs is busy or you sent requests too quickly. Wait a moment and try again."
    if status >= 500:
        return "ElevenLabs has a temporary problem. Try again shortly."
    return f"ElevenLabs refused the request ({status} {code}). {message}".strip()


def speak(text, speed=1.0, voice_id=None):
    """Return MP3 audio in the chosen voice. Never substitutes a different voice."""
    key = clean_setting(config.ELEVENLABS_API_KEY)
    voice = clean_setting(voice_id) or clean_setting(config.ELEVENLABS_VOICE_ID)
    if not key:
        raise VoiceError("Voice not connected: add ELEVENLABS_API_KEY in Render, under Environment.")
    if not voice:
        raise VoiceError("No voice selected: add ELEVENLABS_VOICE_ID in Render, or enter a voice ID in Settings.")
    if not VOICE_ID.fullmatch(voice):
        raise VoiceError("That voice ID is not valid. It is a code of letters and numbers, not the voice's name.")
    text = shorten(str(text).replace("*", "").replace("#", "").strip())
    if not text:
        raise VoiceError("Nothing to say.")
    speed = min(1.2, max(0.7, float(speed)))
    try:
        res = requests.post(
            f"{config.ELEVENLABS_URL}/text-to-speech/{voice}",
            params={"output_format": "mp3_44100_128"},
            headers={"xi-api-key": key},
            json={"text": text, "model_id": config.ELEVENLABS_MODEL,
                  "voice_settings": {"stability": 0.5, "similarity_boost": 0.75, "speed": speed}},
            timeout=(10, 45))
    except requests.Timeout:
        raise VoiceError("ElevenLabs took too long to answer. Try again.")
    except (requests.RequestException, ValueError):  # ValueError: key has illegal characters
        raise VoiceError("Could not connect to ElevenLabs. Check the API key was pasted correctly and try again.")
    if not res.ok:
        try:
            body = res.json()
        except ValueError:
            body = {}
        reason = explain(res.status_code, body)
        log.warning("ElevenLabs %s: %s", res.status_code, reason)
        raise VoiceError(reason)
    if not res.content or not res.headers.get("content-type", "").startswith("audio"):
        raise VoiceError("ElevenLabs did not return audio. Try again.")
    return res.content
