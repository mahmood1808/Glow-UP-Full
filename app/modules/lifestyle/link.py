"""Link between Lifestyle & Habits and Nutrition & Fitness.

When the user has BOTH sections, steps, water and workout minutes are entered once, in Nutrition & Fitness:
* Lifestyle reads them from there: the check-in form shows them filled (steps / water read-only),
  the "walking" and "exercise" automatic habits tick themselves as soon as Nutrition reaches the target,
  and water cups are the Nutrition water log (1 cup = 250 ml).
* Adding a cup from Lifestyle (or the dashboard) writes it to the Nutrition water log, so there is one number.
When the user has Lifestyle alone, nothing changes: everything is entered in Lifestyle as before.
"""
from datetime import date, timedelta

from ...core.database import get_db
from ...core.registry import enabled, registry
from .engine import db, logic

CUP_ML = 250


def linked(uid):
    if not enabled(uid, "nutrition"):
        return False
    m = registry.get("nutrition")
    try:
        return bool(m.is_setup_done(uid))
    except Exception:  # noqa: BLE001 - a broken nutrition profile simply means "not linked"
        return False


def nutrition_day(uid, day):
    """Steps / workout minutes / water ml logged in Nutrition & Fitness on a calendar day (None = nothing logged)."""
    con = get_db()
    row = con.execute("SELECT steps FROM nf_days WHERE user_id=? AND date=?", (uid, day)).fetchone()
    ex = con.execute("SELECT COUNT(*) n, COALESCE(SUM(minutes),0) m FROM nf_exercise_log WHERE user_id=? AND date=?",
                     (uid, day)).fetchone()
    water = con.execute("SELECT COUNT(*) n, COALESCE(SUM(ml),0) ml FROM nf_water_log WHERE user_id=? AND date=?",
                        (uid, day)).fetchone()
    return {"steps": row["steps"] if row and row["steps"] is not None else None,
            "exercise_minutes": round(ex["m"]) if ex["n"] else None,
            "water_ml": round(water["ml"]) if water["n"] else 0}


def water_goal_cups(uid):
    row = get_db().execute("SELECT water_target FROM nf_users WHERE id=?", (uid,)).fetchone() if _has_nf_users() else None
    ml = (row["water_target"] if row and row["water_target"] else 2000)
    return max(1, round(ml / CUP_ML))


def _has_nf_users():
    return bool(get_db().execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='nf_users'").fetchone())


def cups(ml):
    return int(round((ml or 0) / CUP_ML))


def set_water_cups(uid, n, day=None):
    """Make the Nutrition water log of `day` equal n cups (adds the difference, or removes the latest entries)."""
    day = day or date.today().isoformat()
    con = get_db()
    target = max(0, int(n)) * CUP_ML
    current = con.execute("SELECT COALESCE(SUM(ml),0) FROM nf_water_log WHERE user_id=? AND date=?", (uid, day)).fetchone()[0]
    if target < current:
        for r in con.execute("SELECT id, ml FROM nf_water_log WHERE user_id=? AND date=? ORDER BY id DESC", (uid, day)).fetchall():
            if current <= target:
                break
            con.execute("DELETE FROM nf_water_log WHERE id=?", (r["id"],))
            current -= r["ml"]
    if target > current:
        con.execute("INSERT INTO nf_water_log(user_id, date, ml) VALUES(?,?,?)", (uid, day, target - current))
    con.commit()
    return cups(target)


def _rule(key):
    return next((r for r in logic.AUTO_HABITS if r[0] == key), None)


def phone_steps(day):
    """Steps the Android app's sensor service wrote for a day (phone build only), else None."""
    from flask import current_app
    import json
    from pathlib import Path
    if not current_app.config.get("ANDROID"):
        return None
    try:
        v = json.loads(Path(current_app.config["STEPS_FILE"]).read_text(encoding="utf-8")).get(day)
        return int(v) if isinstance(v, int) and v >= 0 else None
    except (OSError, ValueError, AttributeError):
        return None


def pull_phone(uid):
    """Habits alone on the phone: the sensor's steps tick "walking" and fill today's check-in."""
    from ...mobile_hooks import phone_steps_on
    day = date.today().isoformat()
    steps = phone_steps(day)
    if steps is None or not phone_steps_on(uid):
        return
    row = db.q("SELECT steps FROM ls_daily_metrics WHERE user_id = ? AND log_date = ?", (uid, day), one=True)
    if row is not None:
        if row["steps"] != steps:
            db.ex("UPDATE ls_daily_metrics SET steps = ? WHERE user_id = ? AND log_date = ?", (max(steps, row["steps"] or 0), uid, day))
        return
    rule = _rule("steps")
    hid = db.q("SELECT id FROM ls_habits WHERE user_id = ? AND kind = 'auto' AND auto_key = 'steps'", (uid,), one=True)
    if rule and hid and steps >= rule[4]:
        db.ex("""INSERT INTO ls_habit_logs (habit_id, user_id, log_date, completed) VALUES (?, ?, ?, 1)
                 ON CONFLICT(habit_id, log_date) DO UPDATE SET completed = 1""", (hid["id"], uid, day))


def pull(uid, days=1):
    """Bring today's (and the last `days`-1 days') Nutrition numbers into Lifestyle. Cheap; safe to call often."""
    if not linked(uid):
        try:
            pull_phone(uid)
        except Exception:  # noqa: BLE001 - the phone file is optional
            pass
        return False
    habits = {h["auto_key"]: h["id"] for h in db.q("SELECT id, auto_key FROM ls_habits WHERE user_id = ? AND kind = 'auto'", (uid,))}
    today = date.today()
    for back in range(days):
        day = (today - timedelta(days=back)).isoformat()
        n = nutrition_day(uid, day)
        if n["steps"] is None and n["exercise_minutes"] is None and not n["water_ml"]:
            continue
        logged = db.q("""SELECT s.log_date, s.bedtime, s.sleep_hours, m.screen_time_hours, m.steps, m.exercise_minutes,
                                m.caffeine_mg, m.mood_score, m.productivity_rating, m.water_cups
                         FROM ls_sleep_logs s JOIN ls_daily_metrics m ON m.user_id = s.user_id AND m.log_date = s.log_date
                         WHERE s.user_id = ? AND s.log_date = ?""", (uid, day), one=True)
        if logged:
            # a check-in exists for that day: Nutrition's numbers are the source of truth for steps / water / workout
            changed = dict(logged)
            if n["steps"] is not None:
                changed["steps"] = n["steps"]
            if n["exercise_minutes"] is not None:
                changed["exercise_minutes"] = max(n["exercise_minutes"], logged["exercise_minutes"] or 0)
            changed["water_cups"] = cups(n["water_ml"])
            if (changed["steps"], changed["exercise_minutes"], changed["water_cups"]) != \
                    (logged["steps"], logged["exercise_minutes"], logged["water_cups"]):
                db.ex("UPDATE ls_daily_metrics SET steps = ?, exercise_minutes = ?, water_cups = ? WHERE user_id = ? AND log_date = ?",
                      (changed["steps"], changed["exercise_minutes"], changed["water_cups"], uid, day))
                logic.sync_auto_habit_logs(uid, changed)
            continue
        # no check-in yet: tick "walking" / "exercise" as soon as Nutrition reaches the target
        for key, value in (("steps", n["steps"]), ("exercise", n["exercise_minutes"])):
            rule, hid = _rule(key), habits.get(key)
            if value is None or not rule or not hid:
                continue
            _k, _name, _metric, op, thr = rule
            done = int(value >= thr) if op == ">=" else int(value <= thr)
            if not done and back == 0:
                continue                      # the day is not over yet: leave it open instead of "missed"
            db.ex("""INSERT INTO ls_habit_logs (habit_id, user_id, log_date, completed) VALUES (?, ?, ?, ?)
                     ON CONFLICT(habit_id, log_date) DO UPDATE SET completed = MAX(completed, excluded.completed)""",
                  (hid, uid, day, done))
    return True


def today_from_nutrition(uid):
    """What the check-in form / trackers should show today when linked."""
    n = nutrition_day(uid, date.today().isoformat())
    return {"linked": True, "steps": n["steps"], "exercise_minutes": n["exercise_minutes"],
            "water_cups": cups(n["water_ml"]), "water_goal": water_goal_cups(uid)}
