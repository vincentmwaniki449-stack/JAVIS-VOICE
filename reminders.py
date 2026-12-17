import time
from datetime import datetime

import db


def create(text, due_iso):
    text = str(text).strip()[:200]
    due = datetime.fromisoformat(str(due_iso).replace("Z", "+00:00"))
    if not text or due.tzinfo is None:
        raise ValueError("A reminder needs text and a time with timezone.")
    if due.timestamp() < time.time() - 60:
        raise ValueError("That time is in the past.")
    rid = db.new_id()
    db.run("INSERT INTO reminders VALUES (?,?,?,0)", (rid, text, due.timestamp()))
    return {"id": rid, "text": text, "due": due.timestamp()}


def pending():
    return db.rows("SELECT * FROM reminders WHERE done=0 ORDER BY due LIMIT 100")


def done(rid):
    db.run("UPDATE reminders SET done=1 WHERE id=?", (rid,))
