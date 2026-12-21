"""Bridge between the iPhone app (Swift + a hidden WebView running Python in WebAssembly) and GlowUp (Flask).

There is no web server on the phone: every page request is handed to this module, which runs it through the
Flask app in-process and returns the response. The data folder lives in memory and the app copies every file
that changed back to its own storage after each request (changed / removed in the result).

JavaScript calls (engine.js):
    boot(data_dir)                              start GlowUp once
    handle(method, path, headers, body, follow) one request -> dict
    set_steps(json_text)                        steps per day from the phone (CMPedometer)
    plan(now_iso, shown_json)                   notifications to schedule for the next 24 hours
    action(name, when_iso)                      a notification button pressed earlier (e.g. "water_add")
    preview(now_iso)                            the best notification right now (the "try it" button)
"""
import base64
import json
import os
from datetime import datetime
from pathlib import Path

_app = None
_client = None
_data = None
_snapshot = {}
COOKIES = "ios_cookies.json"
HOST = "localhost"


def _env(data_dir):
    os.environ["GLOWUP_DATA"] = str(data_dir)
    os.environ["GLOWUP_ANDROID"] = "1"          # "phone build": app layout, phone steps, notifications page
    os.environ["GLOWUP_PLATFORM"] = "ios"
    os.environ["GLOWUP_NO_WARM"] = "1"          # no threads in WebAssembly
    os.environ["GLOWUP_JOURNAL"] = "DELETE"     # no shared memory for WAL
    os.environ.setdefault("GLOWUP_BACKUP_DAYS", "2")


# ---------------------------------------------------------------- files the app must save
def _scan():
    out = {}
    for p in Path(_data).rglob("*"):
        if p.is_file():
            st = p.stat()
            out[str(p.relative_to(_data))] = (st.st_mtime, st.st_size)
    return out


def _changes():
    """[(path, base64)] written since the last call, and [path] deleted."""
    global _snapshot
    now = _scan()
    changed = [(k, base64.b64encode((Path(_data) / k).read_bytes()).decode()) for k, v in now.items()
               if _snapshot.get(k) != v]
    removed = [k for k in _snapshot if k not in now]
    _snapshot = now
    return changed, removed


# ---------------------------------------------------------------- cookies (the session survives app restarts)
def _cookie_items():
    jar = getattr(_client, "_cookies", {}) or {}
    return {c.key: c.value for c in jar.values()}


def _save_cookies(before):
    now = _cookie_items()
    if now != before:
        (Path(_data) / COOKIES).write_text(json.dumps(now), encoding="utf-8")


def _load_cookies():
    try:
        for k, v in json.loads((Path(_data) / COOKIES).read_text(encoding="utf-8")).items():
            _client.set_cookie(k, v, domain=HOST)
    except (OSError, ValueError):
        pass


# ---------------------------------------------------------------- start
def boot(data_dir="/data"):
    global _app, _client, _data, _snapshot
    if _app is not None:
        return "ok"
    _data = str(data_dir)
    _env(_data)
    Path(_data).mkdir(parents=True, exist_ok=True)
    from app import create_app
    _app = create_app()
    _client = _app.test_client()
    _load_cookies()
    _snapshot = _scan()
    return "ok"


def handle(method, path, headers=None, body="", follow=False):
    """One request. body: base64. Returns status, headers, body (base64), url (final path), changed, removed."""
    before = _cookie_items()
    data = base64.b64decode(body) if body else None
    headers = {k: v for k, v in (headers or {}).items() if k.lower() not in ("host", "content-length", "cookie")}
    res = _client.open(path, method=method.upper(), headers=headers, data=data,
                       follow_redirects=bool(follow and method.upper() == "GET"))
    if follow and method.upper() != "GET" and res.status_code in (301, 302, 303, 307, 308):
        # a fetch() POST expects the page the redirect leads to, like a browser
        loc = res.headers.get("Location", "/")
        res = _client.open(_local(loc), method="GET", follow_redirects=True)
    req = getattr(res, "request", None)
    url = path
    if req is not None:
        qs = req.environ.get("QUERY_STRING", "")
        url = req.path + ("?" + qs if qs else "")
    out_headers = [[k, v] for k, v in res.headers.items() if k.lower() != "set-cookie"]
    payload = base64.b64encode(res.get_data()).decode()
    res.close()
    _save_cookies(before)
    changed, removed = _changes()
    return {"status": res.status_code, "headers": out_headers, "body": payload, "url": url,
            "changed": changed, "removed": removed}


def _local(location):
    if location.startswith("http://") or location.startswith("https://"):
        location = "/" + location.split("/", 3)[3] if location.count("/") >= 3 else "/"
    return location


# ---------------------------------------------------------------- phone features
def _uid():
    f = Path(_app.config["STEPS_FILE"]).with_name("active_user")
    try:
        v = f.read_text().strip()
        return int(v) if v else None
    except (OSError, ValueError):
        return None


def _facts(uid):
    from app.core.registry import enabled
    from app.core.database import get_db
    con = get_db()
    if enabled(uid, "nutrition"):
        row = con.execute("SELECT * FROM nf_users WHERE id=?", (uid,)).fetchone()
        if row and row["phone_steps_since"]:
            from app.modules.nutrition.engine import phone
            phone.sync(con, row, Path(_app.config["STEPS_FILE"]))
    if enabled(uid, "lifestyle"):
        try:
            from app.modules.lifestyle import link
            link.pull(uid)
        except Exception:  # noqa: BLE001 - never block notifications on the link
            pass


def set_steps(json_text):
    """{"2026-12-18": 5432, ...} from the phone's motion sensor (iOS keeps the last 7 days)."""
    try:
        new = {k: int(v) for k, v in json.loads(json_text).items()}
    except (ValueError, TypeError, AttributeError):
        return {"changed": [], "removed": []}
    f = Path(_app.config["STEPS_FILE"])
    try:
        old = json.loads(f.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        old = {}
    merged = {**old, **new}
    keep = sorted(merged)[-60:]
    merged = {k: merged[k] for k in keep}
    if merged != old:
        f.write_text(json.dumps(merged), encoding="utf-8")
    changed, removed = _changes()
    return {"changed": changed, "removed": removed}


def plan(now_iso="", shown_json="[]"):
    """shown: [[day, key, iso]] notifications the phone already showed (so they are not planned again)."""
    uid = _uid()
    if not uid:
        return {"items": [], "changed": [], "removed": []}
    now = datetime.fromisoformat(now_iso) if now_iso else datetime.now()
    with _app.test_request_context("/"):
        from app.core import notify
        try:
            shown = [tuple(x) for x in json.loads(shown_json or "[]") if len(x) == 3]
        except ValueError:
            shown = []
        if shown:
            notify.record_sent(uid, shown)
        _facts(uid)
        items = [{"day": r["day"], "key": r["key"], "cat": r["cat"], "title": r["title"], "body": r["body"],
                  "url": r["url"], "at": r["at"], "actions": r["actions"]} for r in notify.plan(uid, now)]
    changed, removed = _changes()
    return {"items": items, "changed": changed, "removed": removed}


def preview(now_iso=""):
    uid = _uid()
    item = {"key": "test", "cat": "plan", "title": "GlowUp", "body": "الإشعارات شغالة. مفيش حاجة ناقصة دلوقتي.",
            "url": "/dashboard", "actions": []}
    if uid:
        now = datetime.fromisoformat(now_iso) if now_iso else datetime.now()
        with _app.test_request_context("/"):
            from app.core import notify
            _facts(uid)
            rules = notify.preview(uid, now)[:1]
            if rules:
                r = rules[0]
                item = {k: r[k] for k in ("key", "cat", "title", "body", "url", "actions")}
    return item


def action(name, when_iso=""):
    uid = _uid()
    text = ""
    if uid:
        when = datetime.fromisoformat(when_iso) if when_iso else datetime.now()
        with _app.test_request_context("/"):
            from app.core import notify
            text = notify.act(uid, name, when)
    changed, removed = _changes()
    return {"text": text, "changed": changed, "removed": removed}
