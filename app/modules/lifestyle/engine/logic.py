"""Business logic: habits, weekly stats, analytics, goals, reports, dashboard.
(GlowUp: unchanged rules; user-facing text translated to Arabic, tables prefixed ls_.)"""
import json
from datetime import date, timedelta

from . import db, ml

DAYS = ["الاثنين", "الثلاثاء", "الأربعاء", "الخميس", "الجمعة", "السبت", "الأحد"]

# The 5 habits defined in the notebook (section 4). key, name, metric, operator, threshold
AUTO_HABITS = [
    ("sleep", "نوم صحي (7 ساعات أو أكتر)", "sleep_hours", ">=", 7),
    ("early", "نوم بدري (قبل 12 بالليل)", "bedtime_num", "<=", 6),
    ("exercise", "رياضة (30 دقيقة أو أكتر)", "exercise_minutes", ">=", 30),
    ("steps", "مشي (7,500 خطوة أو أكتر)", "steps", ">=", 7500),
    ("caffeine", "كافيين معتدل (200 ملجم أو أقل)", "caffeine_mg", "<=", 200),
]

# Findings from the whole Kaggle dataset (used until a user has >= 14 logged days).
GLOBAL_BY_DAY = [
    {"day": "الاثنين", "avg_productivity": 5.69, "high_share": 0.295, "avg_sleep": 7.16},
    {"day": "الثلاثاء", "avg_productivity": 5.98, "high_share": 0.392, "avg_sleep": 6.87},
    {"day": "الأربعاء", "avg_productivity": 5.96, "high_share": 0.396, "avg_sleep": 6.77},
    {"day": "الخميس", "avg_productivity": 5.84, "high_share": 0.372, "avg_sleep": 6.74},
    {"day": "الجمعة", "avg_productivity": 5.70, "high_share": 0.332, "avg_sleep": 6.71},
    {"day": "السبت", "avg_productivity": 5.72, "high_share": 0.299, "avg_sleep": 7.28},
    {"day": "الأحد", "avg_productivity": 5.81, "high_share": 0.308, "avg_sleep": 7.62},
]
GLOBAL_BY_HABITS = [
    {"habits_done": 0, "avg_productivity": 4.25, "days": 4656},
    {"habits_done": 1, "avg_productivity": 5.27, "days": 5449},
    {"habits_done": 2, "avg_productivity": 5.86, "days": 5957},
    {"habits_done": 3, "avg_productivity": 6.10, "days": 7539},
    {"habits_done": 4, "avg_productivity": 6.83, "days": 4183},
    {"habits_done": 5, "avg_productivity": 7.24, "days": 2428},
]


# ------------------------------------------------------------------ helpers
def parse_date(s):
    return date.fromisoformat(str(s)[:10])


def week_start(d):
    return d - timedelta(days=d.weekday())


def classify(rating):
    r = float(rating)
    return "Low" if r <= 4 else ("Moderate" if r <= 6 else "High")


def enrich(row):
    r = dict(row)
    r["bedtime_num"] = ml.bedtime_to_num(r.get("bedtime"))
    flags = {}
    for key, _name, metric, op, thr in AUTO_HABITS:
        v = r.get(metric)
        if v is None:
            flags[key] = 0
        else:
            flags[key] = int(v >= thr) if op == ">=" else int(v <= thr)
    r["flags"] = flags
    r["habits_done"] = sum(flags.values())
    r["habit_rate"] = r["habits_done"] / float(len(AUTO_HABITS))
    r["productivity_class"] = classify(r["productivity_rating"])
    return r


def daily_rows(user_id):
    rows = db.q(
        """SELECT s.log_date, s.bedtime, s.sleep_hours, m.screen_time_hours, m.steps,
                  m.exercise_minutes, m.caffeine_mg, m.mood_score, m.productivity_rating,
                  COALESCE(m.water_cups, 0) AS water_cups, m.note
           FROM ls_sleep_logs s
           JOIN ls_daily_metrics m ON m.user_id = s.user_id AND m.log_date = s.log_date
           WHERE s.user_id = ? ORDER BY s.log_date""",
        (user_id,),
    )
    return [enrich(r) for r in rows]


def ref_date_for(user_id):
    row = db.q("SELECT MAX(log_date) AS d FROM ls_sleep_logs WHERE user_id = ?", (user_id,), one=True)
    if row and row["d"]:
        return parse_date(row["d"])
    return date.today()


def create_auto_habits(user_id):
    for key, name, _m, _o, _t in AUTO_HABITS:
        db.ex(
            "INSERT INTO ls_habits (user_id, name, kind, auto_key) VALUES (?, ?, 'auto', ?)",
            (user_id, name, key),
        )


def sync_auto_habit_logs(user_id, row):
    """After a daily log is saved, write today's completion for each auto habit."""
    r = enrich(row)
    habits = db.q("SELECT id, auto_key FROM ls_habits WHERE user_id = ? AND kind = 'auto'", (user_id,))
    for h in habits:
        done = r["flags"].get(h["auto_key"], 0)
        db.ex(
            """INSERT INTO ls_habit_logs (habit_id, user_id, log_date, completed)
               VALUES (?, ?, ?, ?)
               ON CONFLICT(habit_id, log_date) DO UPDATE SET completed = excluded.completed""",
            (h["id"], user_id, r["log_date"], done),
        )


def streaks(completed_dates, ref):
    days = sorted(set(parse_date(d) for d in completed_dates))
    best = run = 0
    prev = None
    for d in days:
        run = run + 1 if prev and (d - prev).days == 1 else 1
        best = max(best, run)
        prev = d
    current = 0
    s = set(days)
    d = ref
    while d in s:
        current += 1
        d -= timedelta(days=1)
    return current, best


def habit_overview(user_id, date_str=None):
    ref = parse_date(date_str) if date_str else ref_date_for(user_id)
    habits = db.q("SELECT * FROM ls_habits WHERE user_id = ? AND active = 1 ORDER BY id", (user_id,))
    out = []
    for h in habits:
        logs = db.q(
            "SELECT log_date, completed FROM ls_habit_logs WHERE habit_id = ? ORDER BY log_date",
            (h["id"],),
        )
        done_dates = [l["log_date"] for l in logs if l["completed"]]
        cur, best = streaks(done_dates, ref)
        by_date = {l["log_date"]: l["completed"] for l in logs}
        window = [(ref - timedelta(days=i)).isoformat() for i in range(29, -1, -1)]
        logged = [d for d in window if d in by_date]
        rate = (sum(by_date[d] for d in logged) / len(logged)) if logged else None
        last7 = [by_date.get((ref - timedelta(days=i)).isoformat()) for i in range(6, -1, -1)]
        out.append({
            "id": h["id"], "name": h["name"], "kind": h["kind"], "auto_key": h["auto_key"],
            "current_streak": cur, "best_streak": best,
            "adherence_30d": None if rate is None else round(rate, 3),
            "total_completions": len(done_dates),
            "last7": last7,
            "done_on_date": by_date.get(ref.isoformat()) == 1,
        })
    return {"ref_date": ref.isoformat(), "habits": out}


# ------------------------------------------------------------------ weekly
def weekly_stats(rows):
    weeks = {}
    for r in rows:
        weeks.setdefault(week_start(parse_date(r["log_date"])), []).append(r)
    out = []
    for ws in sorted(weeks):
        rs = weeks[ws]
        n = len(rs)

        def avg(k):
            return sum(x[k] for x in rs) / n

        out.append({
            "week_start": ws.isoformat(), "days": n, "complete": n == 7,
            "habit_rate": avg("habit_rate"), "avg_sleep": avg("sleep_hours"),
            "avg_steps": avg("steps"), "avg_exercise": avg("exercise_minutes"),
            "avg_caffeine": avg("caffeine_mg"), "avg_mood": avg("mood_score"),
            "avg_productivity": avg("productivity_rating"),
        })
    return out


def predict_next_week(user_id, save=True):
    """Model 1: expected habit completion rate for the week after the last complete week."""
    ml._need("habit_adherence")
    weeks = [w for w in weekly_stats(daily_rows(user_id)) if w["complete"]]
    if not weeks:
        return {"available": False,
                "reason": "سجّل أسبوع كامل على الأقل الأول (7 أيام من الاثنين للأحد)."}
    last = weeks[-1]
    rates = [w["habit_rate"] for w in weeks]
    feat = {
        "prev_week_rate": last["habit_rate"],
        "prev_avg_sleep": last["avg_sleep"],
        "prev_avg_steps": last["avg_steps"],
        "prev_avg_exercise": last["avg_exercise"],
        "prev_avg_caffeine": last["avg_caffeine"],
        "prev_avg_mood": last["avg_mood"],
        "prev_avg_productivity": last["avg_productivity"],
        "prev_rate_mean3": sum(rates[-3:]) / len(rates[-3:]),
        "prev_rate_mean_all": sum(rates) / len(rates),
    }
    pred = ml.predict_habit_adherence(feat)
    diff = pred - last["habit_rate"]
    result = {
        "available": True,
        "target_week_start": (parse_date(last["week_start"]) + timedelta(days=7)).isoformat(),
        "predicted_habit_rate": round(pred, 3),
        "last_week_rate": round(last["habit_rate"], 3),
        "trend": "up" if diff > 0.02 else ("down" if diff < -0.02 else "stable"),
        "weeks_used": len(weeks),
        "features": {k: round(v, 3) for k, v in feat.items()},
    }
    if save:
        db.ex(
            "INSERT INTO ls_lifestyle_predictions (user_id, kind, input_json, output_json) VALUES (?, ?, ?, ?)",
            (user_id, "habit_adherence", json.dumps(result["features"]),
             json.dumps({k: v for k, v in result.items() if k != "features"})),
        )
    return result


def latest_features(user_id):
    rows = daily_rows(user_id)
    if not rows:
        return None
    r = rows[-1]
    return {
        "sleep_hours": r["sleep_hours"], "screen_time_hours": r["screen_time_hours"],
        "steps": r["steps"], "exercise_minutes": r["exercise_minutes"],
        "caffeine_mg": r["caffeine_mg"],
        "bedtime_num": r["bedtime_num"] if r["bedtime_num"] is not None else 6.0,
    }


def predict_productivity_for(user_id, features=None, save=True):
    source = "manual"
    if features is None:
        features = latest_features(user_id)
        source = "latest_log"
        if features is None:
            return {"available": False, "reason": "لسه مفيش تسجيل يومي. سجّل يومك الأول."}
    features = dict(features)
    if features.get("bedtime_num") is None and features.get("bedtime"):
        features["bedtime_num"] = ml.bedtime_to_num(features["bedtime"])
    pred = ml.predict_productivity(features)
    tips = [t for t in ml.what_if(features) if t["delta"] > 0.005][:3]
    result = {"available": True, "source": source, "label": pred["label"],
              "probabilities": {k: round(v, 3) for k, v in pred["probabilities"].items()},
              "features_used": {k: round(v, 2) for k, v in pred["features_used"].items()},
              "suggestions": tips}
    if save:
        db.ex(
            "INSERT INTO ls_lifestyle_predictions (user_id, kind, input_json, output_json) VALUES (?, ?, ?, ?)",
            (user_id, "productivity", json.dumps(result["features_used"]),
             json.dumps({"label": result["label"], "probabilities": result["probabilities"]})),
        )
    return result


# ------------------------------------------------------------------ analytics
def _discover_patterns(rows):
    if len(rows) < 6:
        return []
    out = []

    def check(key, outcome, outcome_key, min_diff, good_cond):
        good_group = [r for r in rows if good_cond(r)]
        other_group = [r for r in rows if not good_cond(r)]
        if len(good_group) < 2 or len(other_group) < 2:
            return
        good_avg = sum(float(r[outcome_key]) for r in good_group) / len(good_group)
        other_avg = sum(float(r[outcome_key]) for r in other_group) / len(other_group)
        diff = good_avg - other_avg
        if diff >= min_diff:
            pct_diff = round((diff / other_avg) * 100) if other_avg > 0.01 else 0
            out.append({
                "key": key,
                "outcome": outcome,
                "good_avg": round(good_avg, 2),
                "other_avg": round(other_avg, 2),
                "diff": round(diff, 2),
                "pct_diff": pct_diff,
                "good_days": len(good_group),
                "other_days": len(other_group),
            })

    check("sleep_prod", "productivity", "productivity_rating", 0.3, lambda r: float(r["sleep_hours"]) >= 7.5)
    check("steps_prod", "productivity", "productivity_rating", 0.3, lambda r: float(r["steps"]) >= 7500)
    check("exercise_prod", "productivity", "productivity_rating", 0.3, lambda r: float(r["exercise_minutes"]) >= 30)
    check("screen_mood", "mood", "mood_score", 0.3, lambda r: float(r["screen_time_hours"]) <= 4.0)
    check("screen_sleep", "sleep", "sleep_hours", 0.25, lambda r: float(r["screen_time_hours"]) <= 4.0)
    check("caffeine_sleep", "sleep", "sleep_hours", 0.25, lambda r: float(r["caffeine_mg"]) <= 200)
    check("caffeine_mood", "mood", "mood_score", 0.3, lambda r: float(r["caffeine_mg"]) <= 200)

    out.sort(key=lambda p: p["pct_diff"], reverse=True)
    return out[:5]


def analytics(user_id):
    rows = daily_rows(user_id)
    out = {"days_logged": len(rows)}
    if len(rows) < 14:
        out["source"] = "dataset"
        out["note"] = ("سجلت أقل من 14 يوم، فدي نتايج الداتا الكاملة "
                       "(30,212 يوم من 500 شخص) لحد ما بياناتك تكفي.")
        out["by_day"] = GLOBAL_BY_DAY
        out["by_habits_done"] = GLOBAL_BY_HABITS
    else:
        out["source"] = "user"
        out["note"] = "محسوبة من الأيام اللي سجلتها أنت."
        by_day = []
        for i, name in enumerate(DAYS):
            rs = [r for r in rows if parse_date(r["log_date"]).weekday() == i]
            if rs:
                by_day.append({
                    "day": name,
                    "avg_productivity": round(sum(r["productivity_rating"] for r in rs) / len(rs), 2),
                    "high_share": round(sum(1 for r in rs if r["productivity_class"] == "High") / len(rs), 3),
                    "avg_sleep": round(sum(r["sleep_hours"] for r in rs) / len(rs), 2),
                })
        out["by_day"] = by_day
        by_h = []
        for k in range(6):
            rs = [r for r in rows if r["habits_done"] == k]
            if rs:
                by_h.append({"habits_done": k,
                             "avg_productivity": round(sum(r["productivity_rating"] for r in rs) / len(rs), 2),
                             "days": len(rs)})
        out["by_habits_done"] = by_h
    if out["by_day"]:
        best = max(out["by_day"], key=lambda d: d["avg_productivity"])
        worst = min(out["by_day"], key=lambda d: d["avg_productivity"])
        out["best_day"] = best["day"]
        out["weakest_day"] = worst["day"]
    out["class_counts"] = {c: sum(1 for r in rows if r["productivity_class"] == c)
                           for c in ("Low", "Moderate", "High")}
    out["sleep_mood_series"] = [
        {"date": r["log_date"], "sleep_hours": r["sleep_hours"],
         "mood_score": r["mood_score"], "productivity_rating": r["productivity_rating"]}
        for r in rows[-14:]
    ]
    out["personal_patterns"] = _discover_patterns(rows)
    return out


# ------------------------------------------------------------------ goals
def goal_projection(goal):
    prog = db.q("SELECT log_date, value FROM ls_goal_progress WHERE goal_id = ? ORDER BY log_date", (goal["id"],))
    start_v, target = float(goal["start_value"]), float(goal["target_value"])
    start_d, deadline = parse_date(goal["start_date"]), parse_date(goal["deadline"])
    direction = 1 if target >= start_v else -1
    current = float(prog[-1]["value"]) if prog else start_v
    last_d = parse_date(prog[-1]["log_date"]) if prog else start_d
    span = target - start_v
    pct = 0.0 if span == 0 else max(0.0, min(1.0, (current - start_v) / span))
    elapsed = max(1, (last_d - start_d).days)
    rate = (current - start_v) / elapsed if prog else 0.0
    days_left = (deadline - last_d).days
    projected = current + rate * max(0, days_left)
    achieved = (current - target) * direction >= 0
    if achieved:
        status = "achieved"
    elif days_left < 0:
        status = "missed"
    elif (projected - target) * direction >= 0:
        status = "on_track"
    else:
        status = "at_risk"
    need = None
    if not achieved and days_left > 0:
        need = (target - current) / days_left
    msg = {
        "achieved": "وصلت لهدفك. برافو!",
        "missed": "الميعاد عدّى قبل ما توصل للهدف.",
        "on_track": "بمعدلك الحالي هتوصل للهدف قبل الميعاد.",
        "at_risk": "بمعدلك الحالي مش هتلحق. زوّد مجهودك اليومي أو مدّ الميعاد.",
    }[status]
    return {
        "id": goal["id"], "title": goal["title"], "unit": goal["unit"],
        "start_value": start_v, "target_value": target, "current_value": current,
        "progress_pct": round(pct, 3), "start_date": goal["start_date"], "deadline": goal["deadline"],
        "days_left": days_left, "pace_per_day": round(rate, 3),
        "projected_at_deadline": round(projected, 2),
        "needed_per_day": None if need is None else round(need, 3),
        "status": status, "message": msg,
        "history": [{"date": p["log_date"], "value": p["value"]} for p in prog],
    }


def goals_overview(user_id):
    goals = db.q("SELECT * FROM ls_personal_goals WHERE user_id = ? ORDER BY id", (user_id,))
    return [goal_projection(g) for g in goals]


# ------------------------------------------------------------------ tasks
def tasks_overview(user_id, status=None):
    ref = ref_date_for(user_id)
    sql = "SELECT * FROM ls_tasks WHERE user_id = ?"
    args = [user_id]
    if status:
        sql += " AND status = ?"
        args.append(status)
    sql += " ORDER BY status DESC, due_date IS NULL, due_date, id"
    tasks = db.q(sql, tuple(args))
    for t in tasks:
        t["overdue"] = bool(t["status"] == "pending" and t["due_date"] and parse_date(t["due_date"]) < ref)
        t["postponed_times"] = db.q(
            "SELECT COUNT(*) AS n FROM ls_task_logs WHERE task_id = ? AND action = 'postponed'",
            (t["id"],), one=True)["n"]
    return {"ref_date": ref.isoformat(), "tasks": tasks}


# ------------------------------------------------------------------ report
def build_weekly_report(user_id, week_start_str=None, save=True):
    rows = daily_rows(user_id)
    if not rows:
        return {"available": False, "reason": "لسه مفيش تسجيلات يومية."}
    weeks = weekly_stats(rows)
    if week_start_str:
        ws = week_start(parse_date(week_start_str))
    else:
        complete = [w for w in weeks if w["complete"]]
        ws = parse_date((complete or weeks)[-1]["week_start"])
    wk = next((w for w in weeks if w["week_start"] == ws.isoformat()), None)
    if wk is None:
        return {"available": False, "reason": "مفيش تسجيلات في الأسبوع ده."}
    rs = [r for r in rows if week_start(parse_date(r["log_date"])) == ws]
    prev = next((w for w in weeks if w["week_start"] == (ws - timedelta(days=7)).isoformat()), None)

    per_habit = []
    for key, name, *_ in AUTO_HABITS:
        per_habit.append({"habit": name, "rate": round(sum(r["flags"][key] for r in rs) / len(rs), 3)})
    best_day = max(rs, key=lambda r: r["productivity_rating"])
    worst_day = min(rs, key=lambda r: r["productivity_rating"])

    we = ws + timedelta(days=6)
    done_n = db.q(
        "SELECT COUNT(*) AS n FROM ls_tasks WHERE user_id = ? AND status = 'done' AND substr(completed_at,1,10) BETWEEN ? AND ?",
        (user_id, ws.isoformat(), we.isoformat()), one=True)["n"]
    late_n = db.q(
        "SELECT COUNT(*) AS n FROM ls_tasks WHERE user_id = ? AND status = 'pending' AND due_date BETWEEN ? AND ?",
        (user_id, ws.isoformat(), we.isoformat()), one=True)["n"]
    post_n = db.q(
        """SELECT COUNT(*) AS n FROM ls_task_logs WHERE user_id = ? AND action = 'postponed'
           AND substr(created_at,1,10) BETWEEN ? AND ?""",
        (user_id, ws.isoformat(), we.isoformat()), one=True)["n"]

    report = {
        "available": True,
        "week_start": ws.isoformat(), "week_end": we.isoformat(),
        "days_logged": wk["days"], "complete_week": wk["complete"],
        "avg_sleep_hours": round(wk["avg_sleep"], 2),
        "avg_steps": round(wk["avg_steps"]),
        "avg_exercise_minutes": round(wk["avg_exercise"], 1),
        "avg_caffeine_mg": round(wk["avg_caffeine"]),
        "avg_mood": round(wk["avg_mood"], 2),
        "avg_productivity": round(wk["avg_productivity"], 2),
        "productivity_class": classify(wk["avg_productivity"]),
        "habit_completion_rate": round(wk["habit_rate"], 3),
        "habit_completion_prev_week": None if prev is None else round(prev["habit_rate"], 3),
        "per_habit": per_habit,
        "best_day": {"date": best_day["log_date"], "rating": best_day["productivity_rating"]},
        "weakest_day": {"date": worst_day["log_date"], "rating": worst_day["productivity_rating"]},
        "tasks": {"completed": done_n, "still_pending_due_this_week": late_n, "postponed": post_n},
        "goals": [{"title": g["title"], "progress_pct": g["progress_pct"], "status": g["status"]}
                  for g in goals_overview(user_id)],
        "next_week_prediction": None,
        "suggestions": [],
        "available_weeks": [
            {"week_start": w["week_start"], "days": w["days"], "complete": w["complete"]}
            for w in reversed(weeks)
        ],
    }

    weakest = min(per_habit, key=lambda h: h["rate"])
    report["suggestions"].append(
        "أضعف عادة عندك الأسبوع ده كانت «%s» (%d%% من الأيام). ابدأ بيها."
        % (weakest["habit"], round(weakest["rate"] * 100)))
    if prev is not None:
        d = wk["habit_rate"] - prev["habit_rate"]
        if d < -0.05:
            report["suggestions"].append("التزامك بالعادات قل عن الأسبوع اللي فات. اختار عادة واحدة وحافظ عليها.")
        elif d > 0.05:
            report["suggestions"].append("التزامك بالعادات أحسن من الأسبوع اللي فات. كمّل كده.")

    try:
        nxt = predict_next_week(user_id, save=False)
        if nxt.get("available") and parse_date(nxt["target_week_start"]) == ws + timedelta(days=7):
            report["next_week_prediction"] = {k: nxt[k] for k in
                                              ("target_week_start", "predicted_habit_rate", "trend")}
    except ml.ModelUnavailable:
        pass
    try:
        feats = latest_features(user_id)
        tips = [t for t in ml.what_if(feats) if t["delta"] > 0.005][:2]
        for t in tips:
            report["suggestions"].append(
                "من الموديل: «%s» بيزوّد فرصة يوم إنتاجيته عالية حوالي %d نقطة."
                % (t["change"], round(t["delta"] * 100)))
    except ml.ModelUnavailable:
        pass

    if save:
        db.ex(
            """INSERT INTO ls_productivity_reports (user_id, week_start, report_json) VALUES (?, ?, ?)
               ON CONFLICT(user_id, week_start) DO UPDATE SET report_json = excluded.report_json,
               created_at = CURRENT_TIMESTAMP""",
            (user_id, ws.isoformat(), json.dumps(report)),
        )
    return report


# ------------------------------------------------------------------ trackers / achievements / backup
def today_trackers(user_id):
    today = date.today().isoformat()
    tr_row = db.q(
        "SELECT water_cups, note, workout_minutes FROM ls_daily_trackers WHERE user_id = ? AND log_date = ?",
        (user_id, today), one=True,
    )
    dm_row = db.q(
        "SELECT exercise_minutes, COALESCE(water_cups, 0) AS water_cups, note FROM ls_daily_metrics WHERE user_id = ? AND log_date = ?",
        (user_id, today), one=True,
    )
    water = dm_row["water_cups"] if dm_row and dm_row["water_cups"] else (tr_row["water_cups"] if tr_row else 0)
    note = (dm_row["note"] if dm_row and dm_row["note"] else (tr_row["note"] if tr_row else "")) or ""
    workout = dm_row["exercise_minutes"] if dm_row else (tr_row["workout_minutes"] if tr_row else 0)
    return {"date": today, "water_cups": int(water or 0), "note": note, "workout_minutes": int(workout or 0)}


def sync_today_trackers(user_id, water_cups=None, note=None, add_exercise_minutes=None, workout_minutes=None):
    today = date.today().isoformat()
    cur = today_trackers(user_id)
    next_water = max(0, min(30, int(water_cups))) if water_cups is not None else cur["water_cups"]
    if note is not None:
        clean_note = str(note).strip()
        next_note = clean_note if clean_note else None
    else:
        next_note = cur["note"] if cur["note"] else None

    if add_exercise_minutes is not None:
        next_work = max(0, min(600, cur["workout_minutes"] + int(add_exercise_minutes)))
    elif workout_minutes is not None:
        next_work = max(0, min(600, int(workout_minutes)))
    else:
        next_work = cur["workout_minutes"]

    db.ex(
        """INSERT INTO ls_daily_trackers (user_id, log_date, water_cups, note, workout_minutes)
           VALUES (?, ?, ?, ?, ?)
           ON CONFLICT(user_id, log_date) DO UPDATE SET
             water_cups = excluded.water_cups,
             note = excluded.note,
             workout_minutes = excluded.workout_minutes""",
        (user_id, today, next_water, next_note, next_work),
    )

    existing = db.q(
        """SELECT s.log_date, s.bedtime, s.sleep_hours, m.screen_time_hours, m.steps,
                  m.exercise_minutes, m.caffeine_mg, m.mood_score, m.productivity_rating,
                  COALESCE(m.water_cups, 0) AS water_cups, m.note
           FROM ls_sleep_logs s
           JOIN ls_daily_metrics m ON m.user_id = s.user_id AND m.log_date = s.log_date
           WHERE s.user_id = ? AND s.log_date = ?""",
        (user_id, today), one=True,
    )
    if existing:
        ex_min = existing["exercise_minutes"]
        if add_exercise_minutes is not None:
            ex_min = max(0, min(600, int(existing["exercise_minutes"]) + int(add_exercise_minutes)))
        elif workout_minutes is not None:
            ex_min = max(0, min(600, int(workout_minutes)))
        db.ex(
            """UPDATE ls_daily_metrics SET water_cups = ?, note = ?, exercise_minutes = ?
               WHERE user_id = ? AND log_date = ?""",
            (next_water, next_note, ex_min, user_id, today),
        )
        if add_exercise_minutes is not None and int(add_exercise_minutes) > 0:
            updated = dict(existing)
            updated["exercise_minutes"] = ex_min
            sync_auto_habit_logs(user_id, updated)

    return {"date": today, "water_cups": next_water, "note": next_note or "", "workout_minutes": next_work}


def achievements(user_id):
    rows = daily_rows(user_id)
    habits = habit_overview(user_id)["habits"]
    goals = goals_overview(user_id)
    weeks = weekly_stats(rows)
    done_tasks = db.q(
        "SELECT COUNT(*) AS n FROM ls_tasks WHERE user_id = ? AND status = 'done'",
        (user_id,), one=True,
    )["n"]

    best_streak = max((h["best_streak"] for h in habits), default=0)
    max_steps = max((int(r["steps"]) for r in rows), default=0)
    good_sleep_days = sum(1 for r in rows if float(r["sleep_hours"]) >= 7.0)
    tr_today = today_trackers(user_id)
    max_water = max([int(r.get("water_cups") or 0) for r in rows] + [tr_today["water_cups"]], default=0)
    high_weeks = sum(1 for w in weeks if w["complete"] and w["habit_rate"] >= 0.8)
    achieved_goals = sum(1 for g in goals if g["status"] == "achieved")

    badges = [
        {"id": "first_seed", "unlocked": len(rows) > 0, "progress": 1 if rows else 0, "target": 1},
        {"id": "week_streak", "unlocked": best_streak >= 7, "progress": min(best_streak, 7), "target": 7},
        {"id": "steps_10k", "unlocked": max_steps >= 10000, "progress": min(max_steps, 10000), "target": 10000},
        {"id": "sleep_master", "unlocked": good_sleep_days >= 7, "progress": min(good_sleep_days, 7), "target": 7},
        {"id": "garden_bloom", "unlocked": high_weeks >= 1, "progress": min(high_weeks, 1), "target": 1},
        {"id": "goal_crusher", "unlocked": achieved_goals >= 1, "progress": min(achieved_goals, 1), "target": 1},
        {"id": "task_hero", "unlocked": done_tasks >= 5, "progress": min(done_tasks, 5), "target": 5},
        {"id": "hydration_hero", "unlocked": max_water >= 8, "progress": min(max_water, 8), "target": 8},
        {"id": "consistent_30", "unlocked": len(rows) >= 30, "progress": min(len(rows), 30), "target": 30},
    ]
    return {
        "unlocked": sum(1 for b in badges if b["unlocked"]),
        "total": len(badges),
        "badges": badges,
    }


def export_backup(user_id):
    profile = db.q(
        "SELECT name, age, gender, occupation, chronotype FROM ls_lifestyle_profiles WHERE id = ?",  # GlowUp: login lives in users
        (user_id,), one=True,
    )
    sleep_logs = db.q(
        "SELECT log_date, bedtime, sleep_hours FROM ls_sleep_logs WHERE user_id = ? ORDER BY log_date",
        (user_id,),
    )
    daily_metrics = db.q(
        """SELECT log_date, screen_time_hours, steps, exercise_minutes, caffeine_mg,
                  mood_score, productivity_rating, COALESCE(water_cups, 0) AS water_cups, note
           FROM ls_daily_metrics WHERE user_id = ? ORDER BY log_date""",
        (user_id,),
    )
    habits = db.q(
        "SELECT id, name, kind, auto_key, active FROM ls_habits WHERE user_id = ? ORDER BY id",
        (user_id,),
    )
    habit_logs = db.q(
        "SELECT habit_id, log_date, completed FROM ls_habit_logs WHERE user_id = ? ORDER BY log_date",
        (user_id,),
    )
    tasks = db.q(
        "SELECT title, due_date, priority, status, created_at, completed_at FROM ls_tasks WHERE user_id = ? ORDER BY id",
        (user_id,),
    )
    goals = db.q(
        "SELECT id, title, target_value, unit, start_value, start_date, deadline FROM ls_personal_goals WHERE user_id = ? ORDER BY id",
        (user_id,),
    )
    goal_ids = [g["id"] for g in goals]
    if goal_ids:
        placeholders = ",".join("?" for _ in goal_ids)
        goal_progress = db.q(
            f"SELECT goal_id, log_date, value FROM ls_goal_progress WHERE goal_id IN ({placeholders}) ORDER BY log_date",
            tuple(goal_ids),
        )
    else:
        goal_progress = []

    return {
        "app": "mind_garden",
        "version": 1,
        "exported_at": date.today().isoformat(),
        "profile": profile,
        "sleep_logs": sleep_logs,
        "daily_metrics": daily_metrics,
        "habits": habits,
        "habit_logs": habit_logs,
        "tasks": tasks,
        "goals": goals,
        "goal_progress": goal_progress,
    }


def restore_backup(user_id, data):
    restored_logs = 0
    conn = db.get_conn()
    try:
        for s in data.get("sleep_logs") or []:
            if not isinstance(s, dict) or not s.get("log_date"):
                continue
            conn.execute(
                """INSERT INTO ls_sleep_logs (user_id, log_date, bedtime, sleep_hours)
                   VALUES (?, ?, ?, ?)
                   ON CONFLICT(user_id, log_date) DO UPDATE SET
                     bedtime = excluded.bedtime, sleep_hours = excluded.sleep_hours""",
                (user_id, str(s["log_date"])[:10], s.get("bedtime"), float(s.get("sleep_hours", 7))),
            )
            restored_logs += 1

        for m in data.get("daily_metrics") or []:
            if not isinstance(m, dict) or not m.get("log_date"):
                continue
            conn.execute(
                """INSERT INTO ls_daily_metrics (user_id, log_date, screen_time_hours, steps,
                     exercise_minutes, caffeine_mg, mood_score, productivity_rating, water_cups, note)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                   ON CONFLICT(user_id, log_date) DO UPDATE SET
                     screen_time_hours = excluded.screen_time_hours,
                     steps = excluded.steps,
                     exercise_minutes = excluded.exercise_minutes,
                     caffeine_mg = excluded.caffeine_mg,
                     mood_score = excluded.mood_score,
                     productivity_rating = excluded.productivity_rating,
                     water_cups = excluded.water_cups,
                     note = excluded.note""",
                (
                    user_id,
                    str(m["log_date"])[:10],
                    float(m.get("screen_time_hours", 0)),
                    int(m.get("steps", 0)),
                    int(m.get("exercise_minutes", 0)),
                    int(m.get("caffeine_mg", 0)),
                    float(m.get("mood_score", 5)),
                    int(m.get("productivity_rating", 5)),
                    int(m.get("water_cups") or 0),
                    m.get("note"),
                ),
            )

        existing_habits = [dict(r) for r in conn.execute(
            "SELECT id, name, kind, auto_key FROM ls_habits WHERE user_id = ?", (user_id,)
        ).fetchall()]
        habit_id_map = {}
        for h in data.get("habits") or []:
            if not isinstance(h, dict) or h.get("id") is None:
                continue
            old_id = int(h["id"])
            target_id = None
            if h.get("kind") == "auto" and h.get("auto_key"):
                for ex_h in existing_habits:
                    if ex_h["auto_key"] == h["auto_key"]:
                        target_id = ex_h["id"]
                        break
            else:
                for ex_h in existing_habits:
                    if ex_h["name"] == h.get("name") and ex_h["kind"] == "manual":
                        target_id = ex_h["id"]
                        break
                if target_id is None and h.get("name"):
                    cur = conn.execute(
                        "INSERT INTO ls_habits (user_id, name, kind, active) VALUES (?, ?, 'manual', ?)",
                        (user_id, str(h["name"])[:80], int(h.get("active", 1))),
                    )
                    target_id = cur.lastrowid
                    existing_habits.append({"id": target_id, "name": h["name"], "kind": "manual", "auto_key": None})
            if target_id is not None:
                habit_id_map[old_id] = target_id

        for l in data.get("habit_logs") or []:
            if not isinstance(l, dict) or l.get("habit_id") is None:
                continue
            new_hid = habit_id_map.get(int(l["habit_id"]))
            if new_hid is None or not l.get("log_date"):
                continue
            conn.execute(
                """INSERT INTO ls_habit_logs (habit_id, user_id, log_date, completed)
                   VALUES (?, ?, ?, ?)
                   ON CONFLICT(habit_id, log_date) DO UPDATE SET completed = excluded.completed""",
                (new_hid, user_id, str(l["log_date"])[:10], int(bool(l.get("completed")))),
            )

        existing_tasks = {
            f"{r['title']}|{r['status']}"
            for r in conn.execute("SELECT title, status FROM ls_tasks WHERE user_id = ?", (user_id,)).fetchall()
        }
        for t in data.get("tasks") or []:
            if not isinstance(t, dict) or not t.get("title"):
                continue
            status = t.get("status", "pending")
            key = f"{t['title']}|{status}"
            if key in existing_tasks:
                continue
            existing_tasks.add(key)
            conn.execute(
                """INSERT INTO ls_tasks (user_id, title, due_date, priority, status, created_at, completed_at)
                   VALUES (?, ?, ?, ?, ?, COALESCE(?, CURRENT_TIMESTAMP), ?)""",
                (
                    user_id,
                    str(t["title"])[:120],
                    t.get("due_date"),
                    t.get("priority", "medium"),
                    status,
                    t.get("created_at"),
                    t.get("completed_at"),
                ),
            )

        existing_goals = [dict(r) for r in conn.execute(
            "SELECT id, title, deadline FROM ls_personal_goals WHERE user_id = ?", (user_id,)
        ).fetchall()]
        goal_id_map = {}
        for g in data.get("goals") or []:
            if not isinstance(g, dict) or g.get("id") is None or not g.get("title"):
                continue
            old_gid = int(g["id"])
            new_gid = None
            for ex_g in existing_goals:
                if ex_g["title"] == g["title"] and ex_g["deadline"] == g.get("deadline"):
                    new_gid = ex_g["id"]
                    break
            if new_gid is None:
                cur = conn.execute(
                    """INSERT INTO ls_personal_goals (user_id, title, target_value, unit, start_value, start_date, deadline)
                       VALUES (?, ?, ?, ?, ?, ?, ?)""",
                    (
                        user_id,
                        str(g["title"])[:100],
                        float(g.get("target_value", 0)),
                        g.get("unit"),
                        float(g.get("start_value", 0)),
                        str(g.get("start_date") or date.today().isoformat())[:10],
                        str(g.get("deadline") or date.today().isoformat())[:10],
                    ),
                )
                new_gid = cur.lastrowid
                existing_goals.append({"id": new_gid, "title": g["title"], "deadline": g.get("deadline")})
            goal_id_map[old_gid] = new_gid

        for gp in data.get("goal_progress") or []:
            if not isinstance(gp, dict) or gp.get("goal_id") is None or not gp.get("log_date"):
                continue
            new_gid = goal_id_map.get(int(gp["goal_id"]))
            if new_gid is None:
                continue
            conn.execute(
                """INSERT INTO ls_goal_progress (goal_id, log_date, value)
                   VALUES (?, ?, ?)
                   ON CONFLICT(goal_id, log_date) DO UPDATE SET value = excluded.value""",
                (new_gid, str(gp["log_date"])[:10], float(gp.get("value", 0))),
            )

        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()
    return restored_logs


# ------------------------------------------------------------------ dashboard
def dashboard(user_id):
    rows = daily_rows(user_id)
    ref = ref_date_for(user_id)
    habits = habit_overview(user_id)["habits"]
    tasks = tasks_overview(user_id)["tasks"]
    pending = [t for t in tasks if t["status"] == "pending"]
    last = rows[-1] if rows else None
    last14 = rows[-14:]
    weeks = weekly_stats(rows)
    latest_pred = db.q(
        "SELECT kind, output_json, created_at FROM ls_lifestyle_predictions WHERE user_id = ? ORDER BY id DESC LIMIT 6",
        (user_id,))
    preds = {}
    for p in latest_pred:
        if p["kind"] not in preds:
            preds[p["kind"]] = {"output": json.loads(p["output_json"]), "created_at": p["created_at"]}
    return {
        "ref_date": ref.isoformat(),
        "days_logged": len(rows),
        "trackers": today_trackers(user_id),
        "today": None if last is None else {
            "date": last["log_date"], "sleep_hours": last["sleep_hours"], "steps": last["steps"],
            "exercise_minutes": last["exercise_minutes"], "mood_score": last["mood_score"],
            "productivity_rating": last["productivity_rating"],
            "productivity_class": last["productivity_class"],
            "habits_done": last["habits_done"], "habits_total": len(AUTO_HABITS),
            "water_cups": last.get("water_cups", 0),
            "note": last.get("note"),
        },
        "series": [{"date": r["log_date"], "sleep_hours": r["sleep_hours"], "mood_score": r["mood_score"],
                    "productivity_rating": r["productivity_rating"], "habit_rate": r["habit_rate"]}
                   for r in last14],
        "habits": habits,
        "tasks": {"pending": len(pending), "overdue": sum(1 for t in pending if t["overdue"]),
                  "next": pending[:4]},
        "goals": goals_overview(user_id)[:4],
        "weekly": weeks[-6:],
        "latest_predictions": preds,
    }
