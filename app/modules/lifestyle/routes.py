"""Lifestyle & Daily Habits module (original project: Mind Garden / Lifestyle & Habits server).

Kept: the JSON API (daily check-in, 5 automatic habits + manual habits, tasks with postpone
history, goals with pace projection, productivity analytics, weekly report) and both trained models
(Model 1 Linear Regression: next-week habit adherence; Model 2 XGBoost: productivity class + what-if).
Changed: login is the platform's, tables carry the ls_ prefix, texts are Arabic, and the check-in can
prefill steps / exercise from Nutrition & Fitness when that section is used.
"""
import csv
import io
import json
import os
import re
from datetime import date, timedelta

from flask import Blueprint, Response, g, jsonify, render_template, request, url_for

from ...core import models as core
from ...core.registry import enabled, guard
from . import link
from .engine import db, logic, ml

LABELS = {"log_date": "التاريخ", "bedtime": "ميعاد النوم", "sleep_hours": "ساعات النوم", "screen_time_hours": "وقت الشاشات",
          "steps": "الخطوات", "exercise_minutes": "دقايق الرياضة", "caffeine_mg": "الكافيين", "mood_score": "المزاج",
          "productivity_rating": "الإنتاجية", "name": "الاسم", "title": "العنوان", "target_value": "القيمة المستهدفة",
          "deadline": "الميعاد النهائي", "start_date": "تاريخ البداية", "value": "القيمة", "new_due_date": "الميعاد الجديد",
          "due_date": "الميعاد", "water_cups": "أكواب المية", "age": "السن", "workout_minutes": "دقايق التمرين",
          "add_exercise_minutes": "دقايق الرياضة"}
CHRONOTYPES = {"morning": "صباحي: بنشط بدري", "neither": "في النص", "evening": "ليلي: بنشط بالليل"}
PROD_AR = {"High": "عالية", "Moderate": "متوسطة", "Low": "منخفضة"}
STARTER_HABITS = ["أقرا 20 دقيقة", "أشرب مية الصبح", "تأمل 10 دقايق", "أرتب يومي بالليل", "من غير موبايل قبل النوم"]


class ApiError(Exception):
    def __init__(self, message, status=400):
        super().__init__(message)
        self.message = message
        self.status = status




def ensure_profile(uid):
    """The lifestyle profile row (id = GlowUp user id) with the 5 automatic habits."""
    if db.q("SELECT id FROM ls_lifestyle_profiles WHERE id = ?", (uid,), one=True):
        return
    p = core.profile(uid)
    db.ex("INSERT INTO ls_lifestyle_profiles (id, name, age, gender, occupation, chronotype) VALUES (?, ?, ?, ?, NULL, NULL)",
          (uid, g.user["display_name"], p.get("age"), {"male": "Male", "female": "Female"}.get(p.get("gender"))))
    logic.create_auto_habits(uid)


def is_setup_done(uid):
    row = db.q("SELECT occupation, chronotype FROM ls_lifestyle_profiles WHERE id = ?", (uid,), one=True)
    return bool(row and row["chronotype"])


def record(text, icon):
    core.record(g.user["id"], "lifestyle", text, icon, url_for("lifestyle.home"))


def create_blueprint():
    bp = Blueprint("lifestyle", __name__)
    ml.load_models()

    @bp.before_request
    def protect():
        blocked = guard("lifestyle")
        if blocked is not None:
            return blocked
        ensure_profile(g.user["id"])
        link.pull(g.user["id"], days=2)      # steps / water / workout from Nutrition & Fitness, if both are used
        return None

    @bp.errorhandler(ApiError)
    def handle_api_error(e):
        return jsonify({"error": e.message}), e.status

    @bp.errorhandler(ml.ModelUnavailable)
    def handle_model_error(e):
        return jsonify({"error": str(e), "code": "model_unavailable"}), 503

    @bp.get("/")
    def home():
        return render_template("modules/lifestyle/app.html")

    @bp.route("/setup", methods=["GET", "POST"])
    def setup():
        uid = g.user["id"]
        prof = db.q("SELECT * FROM ls_lifestyle_profiles WHERE id = ?", (uid,), one=True)
        habits = [h["name"] for h in db.q("SELECT name FROM ls_habits WHERE user_id = ? AND kind = 'manual'", (uid,))]
        error = None
        if request.method == "POST":
            chrono = request.form.get("chronotype")
            if chrono not in CHRONOTYPES:
                error = "اختار إنت صباحي ولا ليلي"
            else:
                db.ex("UPDATE ls_lifestyle_profiles SET occupation = ?, chronotype = ? WHERE id = ?",
                      ((request.form.get("occupation") or "").strip()[:60] or None, chrono, uid))
                wanted = [h for h in request.form.getlist("habits") if h in STARTER_HABITS]
                custom = (request.form.get("custom_habit") or "").strip()[:80]
                if custom:
                    wanted.append(custom)
                for name in wanted:
                    if name not in habits:
                        db.ex("INSERT INTO ls_habits (user_id, name, kind) VALUES (?, ?, 'manual')", (uid, name))
                record("ظبطت عاداتك اليومية", "check")
                from ...core.registry import after_setup
                return after_setup("lifestyle", "lifestyle.home")
        return render_template("modules/lifestyle/setup.html", prof=prof, chronotypes=CHRONOTYPES,
                               starters=STARTER_HABITS, have=habits, error=error)

    @bp.get("/api/health")
    def health():
        return jsonify({"ok": True, "models": ml.status()})

    @bp.get("/api/prefill")
    def prefill():
        """Steps / workout minutes / water of a day from Nutrition & Fitness (only when the user has both sections)."""
        uid = g.user["id"]
        day = request.args.get("date") or date.today().isoformat()
        if not link.linked(uid):
            ps = link.phone_steps(day[:10])
            return jsonify({"linked": False, **({"phone_steps": ps} if ps is not None else {})})
        try:
            day = date.fromisoformat(day[:10]).isoformat()
        except ValueError:
            raise ApiError("التاريخ لازم يكون زي 2025-05-20.")
        n = link.nutrition_day(uid, day)
        out = {"linked": True, "date": day, "water_cups": link.cups(n["water_ml"]), "water_goal": link.water_goal_cups(uid)}
        if n["steps"] is not None:
            out["steps"] = n["steps"]
        if n["exercise_minutes"] is not None:
            out["exercise_minutes"] = n["exercise_minutes"]
        return jsonify(out)

    # ------------------------------------------------------------------ helpers
    def body():
        data = request.get_json(silent=True)
        if not isinstance(data, dict):
            raise ApiError("ابعت البيانات بصيغة JSON.")
        return data


    def current_uid():
        """Id of the logged-in GlowUp user (the guard already returned 401 if nobody is logged in)."""
        if not g.get("user"):
            raise ApiError("سجل دخولك الأول", 401)
        return g.user["id"]


    def user_id_arg(data=None):
        """The user's id always comes from the login. A user_id sent by the page must match it."""
        uid = current_uid()
        raw = (data or {}).get("user_id") if data is not None else request.args.get("user_id")
        if raw not in (None, ""):
            try:
                given = int(raw)
            except (TypeError, ValueError):
                raise ApiError("user_id لازم يكون رقم.")
            if given != uid:
                raise ApiError("مسموح تفتح بياناتك بس.", 403)
        return uid


    def public_profile(row):
        return {k: v for k, v in row.items() if k != "password_hash"}


    def need_fields(data, fields):
        missing = [f for f in fields if data.get(f) in (None, "")]
        if missing:
            raise ApiError("كمّل الخانات: " + "، ".join(LABELS.get(m, m) for m in missing))


    def num(data, field, lo=None, hi=None, integer=False):
        try:
            v = float(data[field])
        except (TypeError, ValueError, KeyError):
            raise ApiError("%s لازم يكون رقم." % LABELS.get(field, field))
        if (lo is not None and v < lo) or (hi is not None and v > hi):
            raise ApiError("%s لازم يكون بين %s و%s." % (LABELS.get(field, field), lo, hi))
        return int(round(v)) if integer else v


    def iso_date(value, field="date"):
        try:
            return date.fromisoformat(str(value)[:10]).isoformat()
        except ValueError:
            raise ApiError("%s لازم يكون تاريخ زي 2025-05-20." % LABELS.get(field, field))


    # ------------------------------------------------------------------ daily check-in (Sleep Tracker)
    @bp.route("/api/daily-log", methods=["POST"])
    def add_daily_log():
        d = body()
        uid = user_id_arg(d)
        need_fields(d, ["log_date", "bedtime", "sleep_hours", "screen_time_hours", "steps",
                        "exercise_minutes", "caffeine_mg", "mood_score", "productivity_rating"])
        log_date = iso_date(d["log_date"], "log_date")
        if not re.fullmatch(r"([01]?\d|2[0-3]):[0-5]\d", str(d["bedtime"])):
            raise ApiError("ميعاد النوم لازم يكون زي 23:30.")
        row = {
            "log_date": log_date,
            "bedtime": str(d["bedtime"]),
            "sleep_hours": num(d, "sleep_hours", 0, 24),
            "screen_time_hours": num(d, "screen_time_hours", 0, 24),
            "steps": num(d, "steps", 0, 100000, integer=True),
            "exercise_minutes": num(d, "exercise_minutes", 0, 600, integer=True),
            "caffeine_mg": num(d, "caffeine_mg", 0, 2000, integer=True),
            "mood_score": num(d, "mood_score", 1, 10),
            "productivity_rating": num(d, "productivity_rating", 1, 10, integer=True),
            "water_cups": num(d, "water_cups", 0, 30, integer=True) if d.get("water_cups") not in (None, "") else 0,
            "note": str(d.get("note") or "").strip()[:1000] or None,
        }
        if link.linked(uid):                 # entered once, in Nutrition & Fitness
            n = link.nutrition_day(uid, log_date)
            if n["steps"] is not None:
                row["steps"] = n["steps"]
            if n["exercise_minutes"] is not None:
                row["exercise_minutes"] = max(n["exercise_minutes"], row["exercise_minutes"])
            row["water_cups"] = link.cups(n["water_ml"])
        db.ex(
            """INSERT INTO ls_sleep_logs (user_id, log_date, bedtime, sleep_hours) VALUES (?, ?, ?, ?)
               ON CONFLICT(user_id, log_date) DO UPDATE SET bedtime = excluded.bedtime,
               sleep_hours = excluded.sleep_hours""",
            (uid, log_date, row["bedtime"], row["sleep_hours"]),
        )
        db.ex(
            """INSERT INTO ls_daily_metrics (user_id, log_date, screen_time_hours, steps, exercise_minutes,
                   caffeine_mg, mood_score, productivity_rating, water_cups, note)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
               ON CONFLICT(user_id, log_date) DO UPDATE SET screen_time_hours = excluded.screen_time_hours,
               steps = excluded.steps, exercise_minutes = excluded.exercise_minutes,
               caffeine_mg = excluded.caffeine_mg, mood_score = excluded.mood_score,
               productivity_rating = excluded.productivity_rating,
               water_cups = excluded.water_cups, note = excluded.note""",
            (uid, log_date, row["screen_time_hours"], row["steps"], row["exercise_minutes"],
             row["caffeine_mg"], row["mood_score"], row["productivity_rating"], row["water_cups"], row["note"]),
        )
        if log_date == date.today().isoformat():
            logic.sync_today_trackers(uid, water_cups=row["water_cups"], note=row["note"] or "",
                                      workout_minutes=row["exercise_minutes"])
        logic.sync_auto_habit_logs(uid, row)
        saved = logic.enrich(row)
        record(f"سجلت يومك: نوم {row['sleep_hours']:g} ساعة، {saved['habits_done']} من 5 عادات", "bed")
        return jsonify({"saved": True, "habits_done": saved["habits_done"],
                        "habit_flags": saved["flags"],
                        "productivity_class": saved["productivity_class"]}), 201


    @bp.route("/api/daily-log", methods=["GET"])
    def list_daily_logs():
        uid = user_id_arg()
        limit = min(int(request.args.get("limit", 30)), 365)
        rows = logic.daily_rows(uid)[-limit:]
        for r in rows:
            r.pop("flags", None)
        return jsonify({"user_id": uid, "logs": rows})


    @bp.route("/api/daily-log/<log_date>", methods=["DELETE"])
    def delete_daily_log(log_date):
        uid = user_id_arg()
        iso = iso_date(log_date, "log_date")
        db.ex("DELETE FROM ls_sleep_logs WHERE user_id = ? AND log_date = ?", (uid, iso))
        db.ex("DELETE FROM ls_daily_metrics WHERE user_id = ? AND log_date = ?", (uid, iso))
        return jsonify({"deleted": iso})


    # ------------------------------------------------------------------ profile (Mind Garden profile card)
    @bp.route("/api/profile", methods=["POST"])
    def update_profile():
        d = body()
        uid = user_id_arg(d)
        name = str(d.get("name") or "").strip()[:60]
        if not name:
            raise ApiError("اكتب اسمك.")
        raw_age = str(d.get("age") or "").strip()
        age = None
        if raw_age:
            try:
                age = int(raw_age)
            except ValueError:
                raise ApiError("السن لازم يكون رقم.")
            if age < 5 or age > 120:
                raise ApiError("السن لازم يكون بين 5 و120.")

        def opt(val):
            v = str(val or "").strip()
            return v or None

        current = db.q("SELECT chronotype FROM ls_lifestyle_profiles WHERE id = ?", (uid,), one=True) or {}
        chrono = d.get("chronotype") if d.get("chronotype") in CHRONOTYPES else current.get("chronotype")
        gender = d.get("gender") if d.get("gender") in ("Male", "Female") else None
        db.ex("""UPDATE ls_lifestyle_profiles SET name = ?, age = ?, gender = ?, occupation = ?, chronotype = ?
                 WHERE id = ?""",
              (name, age, gender, opt(d.get("occupation")), chrono, uid))
        return jsonify({"user": db.q("SELECT * FROM ls_lifestyle_profiles WHERE id = ?", (uid,), one=True)})


    @bp.route("/api/profile", methods=["GET"])
    def get_profile():
        return jsonify({"user": db.q("SELECT * FROM ls_lifestyle_profiles WHERE id = ?", (user_id_arg(),), one=True),
                        "chronotypes": CHRONOTYPES})


    # ------------------------------------------------------------------ habits
    @bp.route("/api/habits", methods=["GET"])
    def get_habits():
        raw = request.args.get("date")
        return jsonify(logic.habit_overview(user_id_arg(), date_str=iso_date(raw, "date") if raw else None))


    @bp.route("/api/habits", methods=["POST"])
    def add_habit():
        d = body()
        uid = user_id_arg(d)
        need_fields(d, ["name"])
        name = str(d["name"]).strip()[:80]
        if not name:
            raise ApiError("اكتب اسم العادة.")
        hid = db.ex("INSERT INTO ls_habits (user_id, name, kind) VALUES (?, ?, 'manual')", (uid, name))
        record(f"بدأت عادة جديدة: {name}", "check")
        return jsonify({"id": hid, "name": name, "kind": "manual"}), 201


    def own_habit(hid):
        h = db.q("SELECT * FROM ls_habits WHERE id = ?", (hid,), one=True)
        if not h or h["user_id"] != current_uid():
            raise ApiError("العادة دي مش موجودة.", 404)
        return h


    @bp.route("/api/habits/<int:hid>", methods=["POST", "PUT"])
    def update_habit(hid):
        d = body()
        h = own_habit(hid)
        if h["kind"] == "auto":
            raise ApiError("العادات التلقائية مينفعش تتغير أساميها.")
        need_fields(d, ["name"])
        name = str(d["name"]).strip()[:80]
        if not name:
            raise ApiError("اكتب اسم العادة.")
        db.ex("UPDATE ls_habits SET name = ? WHERE id = ?", (name, hid))
        return jsonify({"id": hid, "name": name})


    @bp.route("/api/habits/<int:hid>", methods=["DELETE"])
    def delete_habit(hid):
        h = own_habit(hid)
        if h["kind"] == "auto":
            raise ApiError("العادات التلقائية مينفعش تتمسح.")
        db.ex("DELETE FROM ls_habits WHERE id = ?", (hid,))
        return jsonify({"deleted": hid})


    @bp.route("/api/habits/<int:hid>/log", methods=["POST"])
    def log_habit(hid):
        d = body()
        h = db.q("SELECT * FROM ls_habits WHERE id = ?", (hid,), one=True)
        if not h or h["user_id"] != current_uid():
            raise ApiError("العادة دي مش موجودة.", 404)
        if h["kind"] == "auto":
            raise ApiError("العادة دي بتتحسب لوحدها من تسجيلك اليومي.")
        log_date = iso_date(d.get("log_date") or logic.ref_date_for(h["user_id"]).isoformat(), "log_date")
        done = 1 if d.get("completed", True) else 0
        db.ex(
            """INSERT INTO ls_habit_logs (habit_id, user_id, log_date, completed) VALUES (?, ?, ?, ?)
               ON CONFLICT(habit_id, log_date) DO UPDATE SET completed = excluded.completed""",
            (hid, h["user_id"], log_date, done),
        )
        return jsonify({"saved": True, "log_date": log_date, "completed": done}), 201


    # ------------------------------------------------------------------ tasks
    @bp.route("/api/tasks", methods=["GET"])
    def get_tasks():
        return jsonify(logic.tasks_overview(user_id_arg(), request.args.get("status")))


    @bp.route("/api/tasks", methods=["POST"])
    def add_task():
        d = body()
        uid = user_id_arg(d)
        need_fields(d, ["title"])
        due = iso_date(d["due_date"], "due_date") if d.get("due_date") else None
        priority = d.get("priority", "medium")
        if priority not in ("low", "medium", "high"):
            raise ApiError("الأولوية لازم تكون منخفضة أو متوسطة أو عالية.")
        tid = db.ex("INSERT INTO ls_tasks (user_id, title, due_date, priority) VALUES (?, ?, ?, ?)",
                    (uid, str(d["title"]).strip()[:120], due, priority))
        db.ex("INSERT INTO ls_task_logs (task_id, user_id, action) VALUES (?, ?, 'created')", (tid, uid))
        return jsonify({"id": tid}), 201


    def get_task(tid):
        t = db.q("SELECT * FROM ls_tasks WHERE id = ?", (tid,), one=True)
        if not t or t["user_id"] != current_uid():
            raise ApiError("المهمة دي مش موجودة.", 404)
        return t


    @bp.route("/api/tasks/<int:tid>/complete", methods=["POST"])
    def complete_task(tid):
        t = get_task(tid)
        when = logic.ref_date_for(t["user_id"]).isoformat()
        db.ex("UPDATE ls_tasks SET status = 'done', completed_at = ? WHERE id = ?", (when, tid))
        db.ex("INSERT INTO ls_task_logs (task_id, user_id, action, created_at) VALUES (?, ?, 'completed', ?)",
              (tid, t["user_id"], when))
        record(f"خلصت مهمة: {t['title']}", "task")
        return jsonify({"id": tid, "status": "done"})


    @bp.route("/api/tasks/<int:tid>/postpone", methods=["POST"])
    def postpone_task(tid):
        d = body()
        t = get_task(tid)
        need_fields(d, ["new_due_date"])
        new_due = iso_date(d["new_due_date"], "new_due_date")
        when = logic.ref_date_for(t["user_id"]).isoformat()
        db.ex("UPDATE ls_tasks SET due_date = ? WHERE id = ?", (new_due, tid))
        db.ex("INSERT INTO ls_task_logs (task_id, user_id, action, note, created_at) VALUES (?, ?, 'postponed', ?, ?)",
              (tid, t["user_id"], "%s -> %s" % (t["due_date"], new_due), when))
        return jsonify({"id": tid, "due_date": new_due})


    @bp.route("/api/tasks/<int:tid>", methods=["DELETE"])
    def delete_task(tid):
        get_task(tid)
        db.ex("DELETE FROM ls_tasks WHERE id = ?", (tid,))
        return jsonify({"deleted": tid})


    # ------------------------------------------------------------------ goals
    @bp.route("/api/goals", methods=["GET"])
    def get_goals():
        return jsonify({"goals": logic.goals_overview(user_id_arg())})


    @bp.route("/api/goals", methods=["POST"])
    def add_goal():
        d = body()
        uid = user_id_arg(d)
        need_fields(d, ["title", "target_value", "deadline"])
        start_date = iso_date(d.get("start_date") or logic.ref_date_for(uid).isoformat(), "start_date")
        deadline = iso_date(d["deadline"], "deadline")
        if deadline <= start_date:
            raise ApiError("الميعاد النهائي لازم يكون بعد تاريخ البداية.")
        gid = db.ex(
            """INSERT INTO ls_personal_goals (user_id, title, target_value, unit, start_value, start_date, deadline)
               VALUES (?, ?, ?, ?, ?, ?, ?)""",
            (uid, str(d["title"]).strip()[:100], num(d, "target_value"), d.get("unit"),
             float(d.get("start_value", 0)), start_date, deadline),
        )
        return jsonify({"id": gid}), 201


    @bp.route("/api/goals/<int:gid>/progress", methods=["POST"])
    def add_goal_progress(gid):
        d = body()
        g = db.q("SELECT * FROM ls_personal_goals WHERE id = ?", (gid,), one=True)
        if not g or g["user_id"] != current_uid():
            raise ApiError("الهدف ده مش موجود.", 404)
        need_fields(d, ["value"])
        log_date = iso_date(d.get("log_date") or logic.ref_date_for(g["user_id"]).isoformat(), "log_date")
        db.ex(
            """INSERT INTO ls_goal_progress (goal_id, log_date, value) VALUES (?, ?, ?)
               ON CONFLICT(goal_id, log_date) DO UPDATE SET value = excluded.value""",
            (gid, log_date, num(d, "value")),
        )
        return jsonify(logic.goal_projection(db.q("SELECT * FROM ls_personal_goals WHERE id = ?", (gid,), one=True))), 201


    def own_goal(gid):
        g_ = db.q("SELECT * FROM ls_personal_goals WHERE id = ?", (gid,), one=True)
        if not g_ or g_["user_id"] != current_uid():
            raise ApiError("الهدف ده مش موجود.", 404)
        return g_


    @bp.route("/api/goals/<int:gid>", methods=["POST", "PUT"])
    def update_goal(gid):
        d = body()
        g_ = own_goal(gid)
        need_fields(d, ["title", "target_value", "deadline"])
        deadline = iso_date(d["deadline"], "deadline")
        if deadline <= g_["start_date"]:
            raise ApiError("الميعاد النهائي لازم يكون بعد تاريخ البداية.")
        db.ex("""UPDATE ls_personal_goals SET title = ?, target_value = ?, start_value = ?, unit = ?, deadline = ?
                 WHERE id = ?""",
              (str(d["title"]).strip()[:100], num(d, "target_value"),
               float(d.get("start_value", g_["start_value"])), d.get("unit"), deadline, gid))
        return jsonify(logic.goal_projection(db.q("SELECT * FROM ls_personal_goals WHERE id = ?", (gid,), one=True)))


    @bp.route("/api/goals/<int:gid>", methods=["DELETE"])
    def delete_goal(gid):
        own_goal(gid)
        db.ex("DELETE FROM ls_personal_goals WHERE id = ?", (gid,))
        return jsonify({"deleted": gid})


    # ------------------------------------------------------------------ analytics / predictions / reports
    @bp.route("/api/analytics/productivity")
    def get_analytics():
        return jsonify(logic.analytics(user_id_arg()))


    @bp.route("/api/predict/habit-adherence")
    def predict_habit():
        return jsonify(logic.predict_next_week(user_id_arg()))


    @bp.route("/api/predict/productivity", methods=["POST"])
    def predict_prod():
        d = body()
        uid = user_id_arg(d)
        feats = d.get("features")
        if feats is not None:
            need_fields(feats, ["sleep_hours", "screen_time_hours", "steps", "exercise_minutes", "caffeine_mg"])
            if feats.get("bedtime_num") in (None, "") and not feats.get("bedtime"):
                raise ApiError("اكتب ميعاد النوم (زي 23:30).")
            for k in ("sleep_hours", "screen_time_hours", "steps", "exercise_minutes", "caffeine_mg"):
                feats[k] = num(feats, k, 0)
            if feats.get("bedtime_num") not in (None, ""):
                feats["bedtime_num"] = num(feats, "bedtime_num", 0, 24)
            else:
                feats["bedtime_num"] = None
        return jsonify(logic.predict_productivity_for(uid, feats, save=d.get("save", True) is not False))


    @bp.route("/api/reports/weekly", methods=["GET", "POST"])
    def weekly_report():
        uid = user_id_arg(body() if request.method == "POST" else None)
        ws = request.args.get("week_start")
        return jsonify(logic.build_weekly_report(uid, ws))


    @bp.route("/api/reports/weekly/csv")
    def weekly_report_csv():
        uid = user_id_arg()
        r = logic.build_weekly_report(uid, request.args.get("week_start"), save=False)
        if not r.get("available"):
            raise ApiError(r.get("reason") or "مفيش تقرير متاح.", 404)
        buf = io.StringIO()
        w = csv.writer(buf)
        w.writerow(["المؤشر", "القيمة"])
        for label, value in (("بداية الأسبوع", r["week_start"]), ("نهاية الأسبوع", r["week_end"]),
                             ("أيام التسجيل", r["days_logged"]),
                             ("نسبة إنجاز العادات", f"{round(r['habit_completion_rate'] * 100)}%"),
                             ("متوسط النوم (ساعة)", r["avg_sleep_hours"]), ("متوسط الخطوات", r["avg_steps"]),
                             ("متوسط الرياضة (دقيقة)", r["avg_exercise_minutes"]),
                             ("متوسط الكافيين (ملجم)", r["avg_caffeine_mg"]), ("متوسط المزاج", r["avg_mood"]),
                             ("متوسط الإنتاجية", r["avg_productivity"]),
                             ("مستوى الإنتاجية", PROD_AR.get(r["productivity_class"], r["productivity_class"]))):
            w.writerow([label, value])
        for h in r.get("per_habit", []):
            w.writerow([h["habit"], f"{round(h['rate'] * 100)}%"])
        return Response("\ufeff" + buf.getvalue(), mimetype="text/csv; charset=utf-8",
                        headers={"Content-Disposition": f'attachment; filename="glowup_habits_week_{r["week_start"]}.csv"'})


    @bp.route("/api/reports")
    def list_reports():
        uid = user_id_arg()
        rows = db.q("SELECT week_start, created_at FROM ls_productivity_reports WHERE user_id = ? ORDER BY week_start DESC", (uid,))
        return jsonify({"reports": rows})


    @bp.route("/api/dashboard")
    def get_dashboard():
        uid = user_id_arg()
        d = logic.dashboard(uid)
        d["trackers"] = trackers_for(uid)
        return jsonify(d)


    # ------------------------------------------------------------------ quick trackers / achievements / backup
    @bp.route("/api/trackers/today", methods=["GET"])
    def get_today_trackers():
        uid = user_id_arg()
        return jsonify(trackers_for(uid))

    def trackers_for(uid):
        t = logic.today_trackers(uid)
        t["linked"] = link.linked(uid)
        t["water_goal"] = 8
        if t["linked"]:
            n = link.today_from_nutrition(uid)
            t["water_cups"], t["water_goal"] = n["water_cups"], n["water_goal"]
        return t


    @bp.route("/api/trackers/sync", methods=["POST"])
    def sync_trackers():
        d = body()
        uid = user_id_arg(d)
        opt_int = lambda k, hi: num(d, k, 0, hi, integer=True) if d.get(k) is not None else None  # noqa: E731
        if opt_int("water_cups", 30) is not None and link.linked(uid):
            link.set_water_cups(uid, opt_int("water_cups", 30))       # one water number: the Nutrition log
        res = logic.sync_today_trackers(
            uid, water_cups=opt_int("water_cups", 30),
            note=str(d["note"])[:1000] if d.get("note") is not None else None,
            add_exercise_minutes=opt_int("add_exercise_minutes", 600),
            workout_minutes=opt_int("workout_minutes", 600))
        res.update({k: v for k, v in trackers_for(uid).items() if k in ("linked", "water_cups", "water_goal")})
        return jsonify(res)


    @bp.route("/api/achievements")
    def get_achievements():
        return jsonify(logic.achievements(user_id_arg()))


    @bp.route("/api/backup/export")
    def export_backup():
        payload = logic.export_backup(user_id_arg())
        return Response(json.dumps(payload, indent=2, ensure_ascii=False), mimetype="application/json; charset=utf-8",
                        headers={"Content-Disposition": f'attachment; filename="glowup_habits_backup_{date.today()}.json"'})


    @bp.route("/api/backup/restore", methods=["POST"])
    def restore_backup():
        d = body()
        if d.get("app") != "mind_garden":
            raise ApiError("الملف ده مش نسخة احتياطية من قسم العادات.")
        restored = logic.restore_backup(current_uid(), d)
        record(f"رجّعت نسخة احتياطية للعادات ({restored} يوم)", "check")
        return jsonify({"ok": True, "restored_logs": restored})



    return bp
