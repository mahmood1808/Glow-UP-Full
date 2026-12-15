"""Bridge between the Android app (Kotlin, through Chaquopy) and GlowUp (Flask).

Kotlin calls:
    start(data_dir, token)          -> port      start the local server (127.0.0.1 only) once
    tick(data_dir, now_iso)         -> JSON      notifications to post now (background worker)
    action(data_dir, name)          -> text      a notification button (e.g. "water_add")
    steps_goal(data_dir)            -> int       today's step goal for the step-counter notification
The whole GlowUp package (../../../../../app) is bundled as Python source by the Gradle build.
"""
import json
import zlib
import os
import threading
from datetime import datetime
from pathlib import Path

_app = None
_server = None
_lock = threading.Lock()


def _env(data_dir, token):
    os.environ["GLOWUP_DATA"] = str(data_dir)
    os.environ["GLOWUP_ANDROID"] = "1"
    if token:
        os.environ["GLOWUP_APP_TOKEN"] = token
    os.environ.setdefault("GLOWUP_BACKUP_DAYS", "3")


def get_app(data_dir, token=""):
    global _app
    with _lock:
        if _app is None:
            _env(data_dir, token)
            Path(data_dir).mkdir(parents=True, exist_ok=True)
            from app import create_app
            _app = create_app()
        elif token and _app.config.get("APP_TOKEN") != token:
            _app.config["APP_TOKEN"] = token
    return _app


def start(data_dir, token, port=0):
    """Start the server in a daemon thread and return its port (an already running one is reused)."""
    global _server
    app = get_app(data_dir, token)
    with _lock:
        if _server is None:
            from werkzeug.serving import make_server
            _server = make_server("127.0.0.1", int(port), app, threaded=True)
            threading.Thread(target=_server.serve_forever, name="glowup-http", daemon=True).start()
    return _server.server_port


def _active_user(data_dir):
    f = Path(data_dir) / "active_user"
    try:
        v = f.read_text().strip()
        return int(v) if v else None
    except (OSError, ValueError):
        return None


def _refresh_facts(app, uid):
    """Steps from the phone file into Nutrition, and Nutrition's numbers into Habits, before judging the day."""
    from app.core.database import get_db
    from app.core.registry import enabled
    con = get_db()
    if enabled(uid, "nutrition"):
        row = con.execute("SELECT * FROM nf_users WHERE id=?", (uid,)).fetchone()
        if row and row["phone_steps_since"]:
            from app.modules.nutrition.engine import phone
            phone.sync(con, row, Path(app.config["STEPS_FILE"]))
    if enabled(uid, "lifestyle"):
        try:
            from app.modules.lifestyle import link
            link.pull(uid)
        except Exception:  # noqa: BLE001 - never block notifications on the link
            pass


def tick(data_dir, now_iso=""):
    app = get_app(data_dir)
    uid = _active_user(data_dir)
    if not uid:
        return "[]"
    now = datetime.fromisoformat(now_iso) if now_iso else datetime.now()
    with app.test_request_context("/"):
        from app.core import notify
        _refresh_facts(app, uid)
        out = []
        for r in notify.due(uid, now):
            out.append({"id": zlib.crc32(r["key"].encode()) % 100000 + 100, "key": r["key"], "cat": r["cat"],
                        "title": r["title"], "body": r["body"], "url": r["url"], "actions": r["actions"]})
        return json.dumps(out, ensure_ascii=False)


def preview(data_dir, now_iso=""):
    """The best notification right now, ignoring history/settings (the 'try it' button)."""
    app = get_app(data_dir)
    uid = _active_user(data_dir)
    if not uid:
        return "[]"
    now = datetime.fromisoformat(now_iso) if now_iso else datetime.now()
    with app.test_request_context("/"):
        from app.core import notify
        _refresh_facts(app, uid)
        rules = notify.preview(uid, now)[:1]
        if not rules:
            return json.dumps([{"id": 99, "key": "test", "cat": "plan", "title": "GlowUp",
                                "body": "الإشعارات شغالة. مفيش حاجة ناقصة دلوقتي.", "url": "/dashboard", "actions": []}],
                              ensure_ascii=False)
        r = rules[0]
        return json.dumps([{"id": 99, "key": r["key"], "cat": r["cat"], "title": r["title"], "body": r["body"],
                            "url": r["url"], "actions": r["actions"]}], ensure_ascii=False)


def action(data_dir, name):
    app = get_app(data_dir)
    uid = _active_user(data_dir)
    if not uid:
        return ""
    with app.test_request_context("/"):
        from app.core import notify
        return notify.act(uid, name)


def steps_goal(data_dir):
    app = get_app(data_dir)
    uid = _active_user(data_dir)
    if not uid:
        return 0
    with app.test_request_context("/"):
        from app.core.database import get_db
        row = get_db().execute("SELECT steps_target FROM nf_users WHERE id=?", (uid,)).fetchone()
        return int(row["steps_target"]) if row and row["steps_target"] else 7500
