"""Dashboard summary for Lifestyle & Habits (built on the original logic.dashboard())."""
from datetime import date, timedelta

from flask import url_for

from .engine import logic


def summary(uid):
    d = logic.dashboard(uid)
    today = date.today().isoformat()
    t = d["today"]
    habits = d["habits"]
    manual_today = 0
    if habits:
        from .engine import db
        manual_today = db.q("SELECT COUNT(*) AS n FROM ls_habit_logs l JOIN ls_habits h ON h.id = l.habit_id "
                            "WHERE l.user_id = ? AND l.log_date = ? AND l.completed = 1 AND h.kind = 'manual'",
                            (uid, today), one=True)["n"]
    manual_total = sum(1 for h in habits if h["kind"] == "manual")
    auto_done = t["habits_done"] if t and t["date"] == today else 0
    total = len(logic.AUTO_HABITS) + manual_total
    progress = round(100 * (auto_done + manual_today) / total) if total else None
    chart = None
    if len(d["series"]) >= 2:
        chart = {"type": "line", "labels": [s["date"][5:] for s in d["series"]], "unit": "ساعة",
                 "series": [{"name": "ساعات النوم", "data": [s["sleep_hours"] for s in d["series"]]}]}
    class_ar = {"High": "عالية", "Moderate": "متوسطة", "Low": "منخفضة"}
    card = {
        "title": "العادات واليوم", "icon": "leaf",
        "headline": (f"آخر تسجيل {t['date'][5:]}: {t['habits_done']} من {t['habits_total']} عادات، إنتاجية {class_ar.get(t['productivity_class'], '')}"
                     if t else "سجّل يومك الأول عشان نحسب عاداتك وإنتاجيتك"),
        "stats": [{"label": "النوم", "value": t["sleep_hours"] if t else None, "unit": "ساعة", "digits": 1},
                  {"label": "المزاج", "value": t["mood_score"] if t else None, "unit": "/ 10", "digits": 1},
                  {"label": "مهام فاضلة", "value": d["tasks"]["pending"], "unit": ""},
                  {"label": "متأخرة", "value": d["tasks"]["overdue"], "unit": ""}],
        "chart": chart,
        "empty": None if chart else {"text": "التسجيل اليومي بياخد دقيقة: نومك وخطواتك ومزاجك.", "cta": "سجّل يومك",
                                     "url": url_for("lifestyle.home") + "#sleep"},
        "link": url_for("lifestyle.home"),
    }
    goals = [{"title": g["title"], "pct": round(100 * g["progress_pct"]),
              "detail": g["message"], "link": url_for("lifestyle.home") + "#goals"} for g in d["goals"][:3]]
    return {"progress": progress, "progress_label": "عادات النهارده", "cards": [card], "goals": goals,
            "actions": [{"label": "سجّل يومك", "icon": "bed", "url": url_for("lifestyle.home") + "#sleep"},
                        {"label": "مهمة جديدة", "icon": "task", "url": url_for("lifestyle.home") + "#tasks"}]}


def cleanup(con, uid):
    for t in ("ls_habit_logs", "ls_task_logs", "ls_sleep_logs", "ls_daily_metrics", "ls_lifestyle_predictions",
              "ls_productivity_reports"):
        con.execute(f"DELETE FROM {t} WHERE user_id=?", (uid,))
    con.execute("DELETE FROM ls_goal_progress WHERE goal_id IN (SELECT id FROM ls_personal_goals WHERE user_id=?)", (uid,))
    for t in ("ls_personal_goals", "ls_tasks", "ls_habits"):
        con.execute(f"DELETE FROM {t} WHERE user_id=?", (uid,))
    con.execute("DELETE FROM ls_lifestyle_profiles WHERE id=?", (uid,))


# ---------------------------------------------------------------- dashboard v2
ART = {"sleep": "bed", "early": "moon", "exercise": "dumbbell", "steps": "steps", "caffeine": "cup"}
SHORT = {"sleep": "نوم كفاية", "early": "نوم بدري", "exercise": "رياضة", "steps": "مشي", "caffeine": "كافيين معتدل"}


def habit_tiles(uid):
    """Today's habits for the main dashboard. Every tile does something:
    water = counter (+1 cup per tap, saved to today's trackers), manual habit = done / not done toggle,
    automatic habit = computed from today's check-in, so it opens the check-in."""
    from . import link
    from .engine import db, logic
    today = date.today().isoformat()
    if link.pull(uid):                       # both sections: water / steps / workout come from Nutrition & Fitness
        n = link.today_from_nutrition(uid)
        water, goal = n["water_cups"], n["water_goal"]
    else:
        water, goal = logic.today_trackers(uid)["water_cups"], 8
    tiles = [{"kind": "counter", "label": "المية", "art": "drop", "done": water >= goal, "state": "done" if water >= goal else "open",
              "value": water, "goal": goal, "sub": f"{water} من {goal} كوبايات", "hint": "دوس عشان تزوّد كوباية"}]
    habits = db.q("SELECT h.id, h.name, h.kind, h.auto_key, l.completed FROM ls_habits h LEFT JOIN ls_habit_logs l "
                  "ON l.habit_id = h.id AND l.log_date = ? WHERE h.user_id = ? AND h.active = 1 ORDER BY h.kind = 'auto', h.id",
                  (today, uid))
    for h in habits:
        state = "open" if h["completed"] is None else ("done" if h["completed"] else "missed")
        if h["kind"] == "manual":
            tiles.append({"kind": "toggle", "id": h["id"], "label": h["name"], "art": "check", "done": state == "done",
                          "state": state, "sub": "اتعملت" if state == "done" else "دوس لو عملتها", "date": today})
        else:
            tiles.append({"kind": "link", "label": SHORT.get(h["auto_key"], h["name"]), "art": ART.get(h["auto_key"], "check"),
                          "done": state == "done", "state": state,
                          "sub": {"done": "اتعملت", "missed": "فاتت النهارده", "open": "من تسجيل يومك"}[state],
                          "url": url_for("lifestyle.home") + "#sleep", "hint": h["name"]})
    return tiles


def plan(uid):
    from .engine import db
    today = date.today().isoformat()
    items = []
    if not db.q("SELECT 1 AS x FROM ls_daily_metrics WHERE user_id = ? AND log_date = ?", (uid, today), one=True):
        items.append({"text": "سجّل نومك ويومك", "done": False, "url": url_for("lifestyle.home") + "#sleep"})
    for t in db.q("SELECT id, title, due_date, status FROM ls_tasks WHERE user_id = ? AND (status = 'pending' AND "
                  "(due_date IS NULL OR due_date <= ?) OR (status = 'done' AND substr(completed_at,1,10) = ?)) "
                  "ORDER BY status = 'done', due_date IS NULL, due_date LIMIT 5", (uid, today, today)):
        late = t["status"] == "pending" and t["due_date"] and t["due_date"] < today
        items.append({"text": t["title"] + (" (متأخرة)" if late else ""), "done": t["status"] == "done",
                      "task": t["id"], "url": url_for("lifestyle.home") + "#tasks"})
    return items


METRICS = [{"key": "sleep", "label": "النوم", "unit": "ساعة", "kind": "bar"},
           {"key": "habits", "label": "العادات", "unit": "عادة", "kind": "bar"}]


def series(uid, key, start, end):
    from .engine import db
    if key == "sleep":
        rows = db.q("SELECT log_date d, sleep_hours v FROM ls_sleep_logs WHERE user_id = ? AND log_date BETWEEN ? AND ?",
                    (uid, start, end))
    elif key == "habits":
        rows = db.q("SELECT log_date d, SUM(completed) v FROM ls_habit_logs WHERE user_id = ? AND log_date BETWEEN ? AND ? "
                    "GROUP BY log_date", (uid, start, end))
    else:
        return {}
    return {r["d"]: r["v"] for r in rows}


def target(uid, key):
    return {"sleep": 7}.get(key)
