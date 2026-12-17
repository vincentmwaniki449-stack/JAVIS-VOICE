"""Single-owner login: password -> signed, expiring token."""
import hashlib
import hmac
import secrets
import time

import config

_fallback = secrets.token_hex(32)
_fails = {}
TOKEN_DAYS = 14


def _key():
    # Changing APP_PASSWORD also signs everyone out.
    return ((config.SECRET_KEY or _fallback) + config.APP_PASSWORD).encode()


def _sign(text):
    return hmac.new(_key(), text.encode(), hashlib.sha256).hexdigest()


def login(password, ip):
    if len(config.APP_PASSWORD) < 8:
        raise ValueError("Set APP_PASSWORD (at least 8 characters) on the server first.")
    recent = [t for t in _fails.get(ip, []) if time.time() - t < 300]
    if len(recent) >= 5:
        raise ValueError("Too many attempts. Wait 5 minutes.")
    if not hmac.compare_digest(str(password).encode(), config.APP_PASSWORD.encode()):
        _fails[ip] = recent + [time.time()]
        raise ValueError("Wrong password.")
    expires = str(int(time.time()) + TOKEN_DAYS * 86400)
    return f"{expires}.{_sign(expires)}"


def valid(token):
    try:
        expires, sig = token.split(".", 1)
        return (len(config.APP_PASSWORD) >= 8
                and hmac.compare_digest(sig.encode(), _sign(expires).encode())
                and int(expires) > time.time())
    except ValueError:
        return False
