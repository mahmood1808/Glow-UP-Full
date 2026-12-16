"""Health risk module (original project: glow-up-app الصحة) as a GlowUp blueprint.

Kept: the three saved models (diabetes / heart / hypertension), home readings, the Glow Up score,
every validation rule and message, and the whole single-page interface.
Changed: login is the platform's; the per-user state (profile, results, readings, history) that the
page used to sync by username without a session is now stored per logged-in user in hl_state.
"""
import json
import re

from flask import Blueprint, g, jsonify, render_template, request

from ...core import models as core
from ...core.database import get_db
from ...core.registry import guard
from .engine.health_models import (DISCLAIMER, assess_all, assess_diabetes, assess_heart,
                                   assess_hypertension, evaluate_home_bp, evaluate_home_glucose,
                                   glowup_summary)

RANGES = {"age": (18, 90), "height_cm": (120, 220), "weight_kg": (30, 200),
          "ap_hi": (70, 250), "ap_lo": (40, 200), "hba1c": (3.5, 12), "glucose": (50, 500)}
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")

STATE_FIELDS = ("profile", "results", "home", "history", "rem_done")
STATE_DEFAULTS = {"profile": None, "results": {}, "home": {}, "history": [], "rem_done": {}}
MAX_STATE_BYTES = 2_000_000
LEVEL_AR = {"low": "منخفض", "medium": "متوسط", "high": "مرتفع"}
NAME_AR = {"diabetes": "السكر", "heart": "القلب", "hypertension": "الضغط"}

SCHEMA = """
CREATE TABLE IF NOT EXISTS hl_state(
  user_id INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
  profile TEXT NOT NULL DEFAULT 'null', results TEXT NOT NULL DEFAULT '{}', home TEXT NOT NULL DEFAULT '{}',
  history TEXT NOT NULL DEFAULT '[]', rem_done TEXT NOT NULL DEFAULT '{}',
  updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);
"""


def init_schema(con):
    con.executescript(SCHEMA)
    # v1.1: Health became its own section. Users who had Nutrition & Fitness (where Health used to live)
    # keep access: Health is switched on for them once.
    from ...core.database import set_version
    row = con.execute("SELECT version FROM schema_info WHERE module='health'").fetchone()
    if not row or row[0] < 2:
        con.execute("INSERT OR IGNORE INTO module_settings(user_id, module, enabled) "
                    "SELECT user_id, 'health', 1 FROM module_settings WHERE module='nutrition' AND enabled=1")
        set_version(con, "health", 2)
        con.commit()


def load_state(uid):
    row = get_db().execute("SELECT * FROM hl_state WHERE user_id=?", (uid,)).fetchone()
    if not row:
        return dict(STATE_DEFAULTS)
    return {k: json.loads(row[k]) if row[k] else STATE_DEFAULTS[k] for k in STATE_FIELDS}


def shared_defaults(uid):
    """What the health wizard can prefill from the GlowUp profile (the user can still change it)."""
    p = core.profile(uid)
    out = {}
    if p.get("age") and 18 <= p["age"] <= 90:
        out["age"] = p["age"]
    if p.get("gender") in ("male", "female"):
        out["gender"] = "Male" if p["gender"] == "male" else "Female"
    if p.get("height_cm"):
        out["height_cm"] = p["height_cm"]
    if p.get("weight_kg"):
        out["weight_kg"] = p["weight_kg"]
    activity = {"low": "none", "light": "some", "moderate": "enough", "high": "enough"}.get(p.get("activity_level"))
    if activity:
        out["activity"] = activity
    return out


def _is_number(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def profile_error(data, habits):
    if not isinstance(data, dict):
        return {"error": "ابعت JSON في الـ body"}
    required = ["age", "gender", "height_cm", "weight_kg", "smoking"] + (["alcohol", "active"] if habits else [])
    missing = [k for k in required if data.get(k) is None]
    if missing:
        return {"error": "حقول ناقصة", "missing": missing}
    if data["gender"] not in ("Female", "Male"):
        return {"error": "gender لازم يكون Female أو Male"}
    if data["smoking"] not in ("Never", "Former", "Current"):
        return {"error": "smoking لازم يكون Never أو Former أو Current"}
    if habits and (data["alcohol"] not in (0, 1) or data["active"] not in (0, 1)):
        return {"error": "alcohol و active لازم يكونوا 0 أو 1"}
    for key, (lo, hi) in RANGES.items():
        value = data.get(key)
        if value is not None and not (_is_number(value) and lo <= value <= hi):
            return {"error": f"{key} لازم يكون رقم بين {lo} و{hi}"}
    for key in ("cholesterol", "gluc"):
        if data.get(key) is not None and data[key] not in (1, 2, 3):
            return {"error": f"{key} لازم يكون 1 أو 2 أو 3"}
    if (data.get("ap_hi") is None) != (data.get("ap_lo") is None):
        return {"error": "اكتب رقمي الضغط (الكبير والصغير) مع بعض"}
    if (data.get("hba1c") is None) != (data.get("glucose") is None):
        return {"error": "اكتب السكر التراكمي (HbA1c) وسكر الدم مع بعض"}
    if data.get("ap_hi") is not None and data["ap_hi"] <= data["ap_lo"]:
        return {"error": "الضغط الكبير لازم يكون أعلى من الصغير"}
    return None


def warnings_for(bmi, age, heart=False):
    return []


def _respond(error, build):
    if error:
        return jsonify(error), 400
    result = build()
    result["disclaimer"] = DISCLAIMER
    return jsonify(result)


def readings_error(data, kind):
    readings = data.get("readings") if isinstance(data, dict) else None
    if not isinstance(readings, list) or not readings:
        return {"error": "ابعت قايمة قراءات"}
    if len(readings) > 120:
        return {"error": "عدد القراءات كبير"}
    minimum = 6 if kind == "bp" else 3
    if len(readings) < minimum:
        return {"error": f"محتاج على الأقل {minimum} قراءات لنتيجة مفيدة"}
    for r in readings:
        if not isinstance(r, dict) or not DATE_RE.match(str(r.get("date", ""))):
            return {"error": "تاريخ القراءة غلط"}
        if kind == "bp":
            if r.get("slot") not in ("morning", "evening"):
                return {"error": "slot لازم يكون morning أو evening"}
            if not (_is_number(r.get("sys")) and _is_number(r.get("dia"))
                    and 70 <= r["sys"] <= 250 and 40 <= r["dia"] <= 200 and r["sys"] > r["dia"]):
                return {"error": "قراءة ضغط غير منطقية"}
        else:
            if not (_is_number(r.get("value")) and 40 <= r["value"] <= 600):
                return {"error": "قراءة سكر غير منطقية"}
    return None



def create_blueprint():
    bp = Blueprint("health", __name__)

    @bp.before_request
    def protect():
        return guard("health")

    def respond(error, build):
        if error:
            return jsonify(error), 400
        result = build()
        result["disclaimer"] = DISCLAIMER
        return jsonify(result)

    def log_level(disease, result):
        level = result.get("level") or (result.get("estimate") or {}).get("level")
        if level in LEVEL_AR:
            core.record(g.user["id"], "health", f"قيّمت خطر {NAME_AR[disease]}: {LEVEL_AR[level]}", "heart",
                        "/health/#/r/" + disease)

    @bp.get("/")
    def home():
        return render_template("modules/health/app.html", shared=shared_defaults(g.user["id"]))

    @bp.get("/api/state")
    def get_state():
        state = load_state(g.user["id"])
        return jsonify({"full_name": g.user["display_name"], **state})

    @bp.put("/api/state")
    def put_state():
        raw = request.get_data(cache=True)
        if len(raw) > MAX_STATE_BYTES:
            return jsonify({"error": "البيانات كبيرة جدًا"}), 413
        data = request.get_json(silent=True)
        if not isinstance(data, dict):
            return jsonify({"error": "ابعت JSON في الـ body"}), 400
        kinds = {"profile": (dict, type(None)), "results": dict, "home": dict, "history": list, "rem_done": dict}
        values = {}
        for key in STATE_FIELDS:
            value = data.get(key, STATE_DEFAULTS[key])
            if not isinstance(value, kinds[key]):
                return jsonify({"error": f"{key} شكله غلط"}), 400
            values[key] = json.dumps(value, ensure_ascii=False)
        con = get_db()
        con.execute("INSERT INTO hl_state(user_id," + ",".join(STATE_FIELDS) + ") VALUES(?,?,?,?,?,?) "
                    "ON CONFLICT(user_id) DO UPDATE SET " + ",".join(f"{k}=excluded.{k}" for k in STATE_FIELDS)
                    + ", updated_at=CURRENT_TIMESTAMP", (g.user["id"], *values.values()))
        con.commit()
        profile = data.get("profile") or {}
        shared = {}
        if isinstance(profile.get("weight_kg"), (int, float)) and 30 <= profile["weight_kg"] <= 300:
            shared["weight_kg"] = profile["weight_kg"]
        if isinstance(profile.get("height_cm"), (int, float)) and 120 <= profile["height_cm"] <= 230:
            shared["height_cm"] = profile["height_cm"]
        if shared:
            core.update_profile(g.user["id"], **shared)
        return jsonify({"ok": True})

    @bp.post("/api/diabetes")
    def api_diabetes():
        data = request.get_json(silent=True)

        def build():
            r = assess_diabetes(data)
            r["warnings"] = warnings_for(r["bmi"], data["age"])
            log_level("diabetes", r)
            return r
        return respond(profile_error(data, habits=False), build)

    @bp.post("/api/heart")
    def api_heart():
        data = request.get_json(silent=True)

        def build():
            r = assess_heart(data)
            r["warnings"] = warnings_for(r["bmi"], data["age"], heart=True)
            log_level("heart", r)
            return r
        return respond(profile_error(data, habits=True), build)

    @bp.post("/api/hypertension")
    def api_hypertension():
        data = request.get_json(silent=True)

        def build():
            r = assess_hypertension(data)
            r["warnings"] = warnings_for(r["bmi"], data["age"])
            log_level("hypertension", r)
            return r
        return respond(profile_error(data, habits=True), build)

    @bp.post("/api/home/bp")
    def api_home_bp():
        data = request.get_json(silent=True)
        return respond(readings_error(data, "bp"), lambda: evaluate_home_bp(data["readings"]))

    @bp.post("/api/home/glucose")
    def api_home_glucose():
        data = request.get_json(silent=True)
        return respond(readings_error(data, "glucose"), lambda: evaluate_home_glucose(data["readings"]))

    @bp.post("/api/assess")
    def assess():
        data = request.get_json(silent=True)
        error = profile_error(data, habits=True)
        if error:
            return jsonify(error), 400
        result = assess_all(data)
        result["warnings"] = warnings_for(result["bmi"], data["age"], heart=True)
        return jsonify(result)

    @bp.post("/api/glowup")
    def api_glowup():
        data = request.get_json(silent=True)
        error = profile_error(data, habits=True)
        if error:
            return jsonify(error), 400
        return jsonify(glowup_summary(data))

    return bp
