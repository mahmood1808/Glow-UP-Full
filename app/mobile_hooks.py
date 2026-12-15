"""Phone build (Android app) helpers: the local server only answers the app, knows who is signed in for the
background notifications, and keeps the step-counter switch in one place."""
import hmac
from pathlib import Path

from flask import abort, current_app, g, request

from .core import models


def check_app_token():
    token = current_app.config.get("APP_TOKEN")
    if not token:
        return None                      # PC / tests: no token, nothing to check
    sent = request.cookies.get("gu_app") or request.headers.get("X-GlowUp-App", "")
    if not hmac.compare_digest(sent, token):
        abort(403)
    return None


def _active_file():
    return Path(current_app.config["STEPS_FILE"]).with_name("active_user")


def track_active_user():
    """Background notifications run for the account that is open on the phone."""
    if not current_app.config.get("ANDROID") or request.endpoint == "static":
        return None
    from flask import session
    if g.get("user"):
        session.permanent = True          # stay signed in after the app is closed
    value = str(g.user["id"]) if g.get("user") else ""
    f = _active_file()
    try:
        if not f.exists() or f.read_text() != value:
            if value or f.exists():
                f.write_text(value)
    except OSError:
        pass
    return None


def phone_steps_on(uid):
    """Step counting from the phone sensor: one switch, stored in the user's preferences.
    (Nutrition & Fitness keeps its own `phone_steps_since` in sync with it.)"""
    data = models.preferences(uid)["data"]
    if "phone_steps" in data:
        return bool(data["phone_steps"])
    from .core.database import get_db
    try:
        row = get_db().execute("SELECT phone_steps_since FROM nf_users WHERE id=?", (uid,)).fetchone()
    except Exception:  # noqa: BLE001 - nutrition tables may not exist in a stripped build
        row = None
    return bool(row and row["phone_steps_since"])


def set_phone_steps(uid, on):
    from datetime import date

    from .core.database import get_db
    models.set_preference(uid, phone_steps=bool(on))
    con = get_db()
    try:
        if on:
            con.execute("UPDATE nf_users SET phone_steps_since=NULL WHERE id<>?", (uid,))   # one phone = one person
            con.execute("UPDATE nf_users SET phone_steps_since=COALESCE(phone_steps_since,?) WHERE id=?",
                        (date.today().isoformat(), uid))
        else:
            con.execute("UPDATE nf_users SET phone_steps_since=NULL WHERE id=?", (uid,))
        con.commit()
    except Exception:  # noqa: BLE001
        pass
