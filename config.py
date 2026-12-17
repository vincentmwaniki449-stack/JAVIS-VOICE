"""All settings come from environment variables. No secrets live in the code."""
import os


def env(name, default=""):
    # Also strips quote marks, which often come along when pasting on a phone.
    return os.environ.get(name, default).strip().strip("\"'").strip()


APP_PASSWORD = env("APP_PASSWORD")
SECRET_KEY = env("SECRET_KEY")
OWNER_TITLE = env("OWNER_TITLE", "Sir")

# AI brain: Claude is used when ANTHROPIC_API_KEY is set; Gemini is the older alternative.
ANTHROPIC_API_KEY = env("ANTHROPIC_API_KEY")
ANTHROPIC_MODEL = env("ANTHROPIC_MODEL", "claude-opus-5-5")
ANTHROPIC_FALLBACK_MODEL = env("ANTHROPIC_FALLBACK_MODEL", "claude-sonnet-5-5")
ANTHROPIC_URL = env("ANTHROPIC_URL", "https://api.anthropic.com/v1")
AI_PROVIDER = env("AI_PROVIDER", "auto").lower()  # auto, claude or gemini

GEMINI_API_KEY = env("GEMINI_API_KEY")
GEMINI_MODEL = env("GEMINI_MODEL", "gemini-3.8-flash")
GEMINI_FALLBACK_MODEL = env("GEMINI_FALLBACK_MODEL", "gemini-3.5-flash-lite")
GEMINI_URL = env("GEMINI_URL", "https://generativelanguage.googleapis.com/v1beta")

ELEVENLABS_API_KEY = env("ELEVENLABS_API_KEY")
ELEVENLABS_VOICE_ID = env("ELEVENLABS_VOICE_ID")
ELEVENLABS_MODEL = env("ELEVENLABS_MODEL", "eleven_flash_v2_5")
ELEVENLABS_URL = env("ELEVENLABS_URL", "https://api.elevenlabs.io/v1")

TWELVEDATA_API_KEY = env("TWELVEDATA_API_KEY")
TWELVEDATA_URL = env("TWELVEDATA_URL", "https://api.twelvedata.com")

DATABASE_URL = env("DATABASE_URL")          # Postgres (recommended in the cloud)
SQLITE_PATH = env("SQLITE_PATH", "jarvis.db")  # used when DATABASE_URL is empty
