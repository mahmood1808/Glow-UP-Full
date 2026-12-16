"""Read-only services the platform uses (dashboard, API). They reuse the original v18 calculations."""
from datetime import date, timedelta

from flask import url_for

from ...core.database import get_db
from .engine import insights, stats
from .routes import current_day


def _profile(uid):
    return get_db().execute("SELECT * FROM nf_users WHERE id=?", (uid,)).fetchone()


def today_numbers(uid):
    """Shared numbers other modules may use (steps / workout minutes of a day)."""
    u = _profile(uid)
    if not u:
        return None
    d = current_day(u).isoformat()
    con = get_db()
    day = con.execute("SELECT * FROM nf_days WHERE user_id=? AND date=?", (uid, d)).fetchone()
    ex = con.execute("SELECT COALESCE(SUM(minutes),0) m, COALESCE(SUM(kcal),0) k, COUNT(*) n "
                     "FROM nf_exercise_log WHERE user_id=? AND date=?", (uid, d)).fetchone()
    return {"date": d, "steps": day["steps"] if day else None, "weight": day["weight"] if day else None,
            "workout_minutes": round(ex["m"] or 0), "workout_kcal": round(ex["k"] or 0), "exercises": ex["n"]}


def summary(uid):
    u = _profile(uid)
    if not u or not u["kcal_target"]:
        return None
    con = get_db()
    today = current_day(u)
    d = today.isoformat()
    eaten = con.execute("SELECT COALESCE(SUM(kcal),0) FROM nf_foods_log WHERE user_id=? AND date=?",
                        (uid, d)).fetchone()[0]
    protein = con.execute("SELECT COALESCE(SUM(protein),0) FROM nf_foods_log WHERE user_id=? AND date=?",
                          (uid, d)).fetchone()[0]
    water = con.execute("SELECT COALESCE(SUM(ml),0) FROM nf_water_log WHERE user_id=? AND date=?",
                        (uid, d)).fetchone()[0]
    day = con.execute("SELECT * FROM nf_days WHERE user_id=? AND date=?", (uid, d)).fetchone()
    steps = (day["steps"] if day and day["steps"] is not None else 0)
    nums = today_numbers(uid)
    week_ago = (today - timedelta(6)).isoformat()
    train_days = con.execute("SELECT COUNT(DISTINCT date) FROM nf_exercise_log WHERE user_id=? AND date BETWEEN ? AND ?",
                             (uid, week_ago, d)).fetchone()[0]
    week_kcal = con.execute("SELECT COALESCE(SUM(kcal),0) FROM nf_exercise_log WHERE user_id=? AND date BETWEEN ? AND ?",
                            (uid, week_ago, d)).fetchone()[0]
    target = u["kcal_target"]
    parts = [min(eaten / target, 1) if target else 0,
             min(water / u["water_target"], 1) if u["water_target"] else 0,
             min(steps / u["steps_target"], 1) if u["steps_target"] else 0]
    progress = round(100 * sum(parts) / len(parts))

    # charts: weight over the last 30 days, else calories over the last 7 days
    weights = con.execute("SELECT date, weight FROM nf_days WHERE user_id=? AND weight IS NOT NULL AND date>=? "
                          "ORDER BY date", (uid, (today - timedelta(29)).isoformat())).fetchall()
    nutrition_chart = None
    week = [(today - timedelta(i)).isoformat() for i in range(6, -1, -1)]
    kcal_by_day = {r["date"]: r["k"] for r in con.execute(
        "SELECT date, SUM(kcal) k FROM nf_foods_log WHERE user_id=? AND date>=? GROUP BY date", (uid, week[0]))}
    if any(kcal_by_day.values()):
        nutrition_chart = {"type": "bar", "labels": [w[5:] for w in week], "unit": "سعر",
                           "series": [{"name": "السعرات", "data": [round(kcal_by_day.get(w) or 0) for w in week]}],
                           "target": target}
    weight_chart = None
    if len(weights) >= 2:
        weight_chart = {"type": "line", "labels": [r["date"][5:] for r in weights], "unit": "كجم",
                        "series": [{"name": "الوزن", "data": [r["weight"] for r in weights]}]}

    goals = []
    try:
        h = stats.history(u)
        goal = insights.goal_progress(h, u)
        streak = stats.streak(h) if not h.empty else 0
    except Exception:          # noqa: BLE001 - the dashboard must not fail on odd data
        goal, streak = None, 0
    if goal:
        goals.append({"title": f"الوصول لوزن {goal['goal']:g} كجم", "pct": goal["percent"],
                      "detail": "وصلت لهدفك!" if goal["reached"] else f"فاضل {goal['left']:.1f} كجم",
                      "link": url_for("nutrition.statistics")})
    latest_weight = weights[-1]["weight"] if weights else u["weight"]
    nutrition_card = {
        "title": "التغذية", "icon": "bowl",
        "headline": (f"أكلت {round(eaten)} من {target} سعر النهارده" if eaten else "لسه ما سجلتش أكل النهارده"),
        "stats": [{"label": "السعرات", "value": round(eaten), "unit": f"/ {target}"},
                  {"label": "بروتين", "value": round(protein), "unit": "جم"},
                  {"label": "المية", "value": water, "unit": f"/ {u['water_target']} مل"},
                  {"label": "سلسلة التسجيل", "value": streak, "unit": "يوم"}],
        "chart": nutrition_chart,
        "empty": None if eaten or nutrition_chart else {"text": "سجل أول وجبة عشان نحسب سعراتك ونطاقك.",
                                                        "cta": "سجل أكلك", "url": url_for("nutrition.food_page")},
        "link": url_for("nutrition.today"),
    }
    fitness_card = {
        "title": "اللياقة", "icon": "dumbbell",
        "headline": (f"اتمرنت {train_days} من {u['workout_days']} أيام في آخر أسبوع" if u["workout_days"]
                     else f"اتمرنت {train_days} أيام في آخر أسبوع"),
        "stats": [{"label": "الخطوات", "value": steps, "unit": f"/ {u['steps_target']}"},
                  {"label": "تمرين النهارده", "value": nums["workout_minutes"], "unit": "دقيقة"},
                  {"label": "حرق التمارين (أسبوع)", "value": round(week_kcal), "unit": "سعر"},
                  {"label": "الوزن", "value": latest_weight, "unit": "كجم"}],
        "chart": weight_chart,
        "empty": None if weight_chart or train_days else {"text": "سجل وزنك كل يوم الصبح عشان تشوف منحنى التغيير.",
                                                          "cta": "سجل وزنك", "url": url_for("nutrition.today")},
        "link": url_for("nutrition.workout_page"),
    }
    return {
        "progress": progress, "progress_label": "أكل، مية، خطوات",
        "cards": [nutrition_card, fitness_card], "goals": goals,
        "actions": [{"label": "سجل أكل", "icon": "bowl", "url": url_for("nutrition.food_page")},
                    {"label": "سجل تمرين", "icon": "dumbbell", "url": url_for("nutrition.workout_page")},
                    {"label": "سجل وزنك", "icon": "scale", "url": url_for("nutrition.today")}],
    }


def cleanup(con, uid):
    for t in ("nf_foods_log", "nf_custom_foods", "nf_food_prefs", "nf_water_log", "nf_exercise_log",
              "nf_routines", "nf_meals", "nf_predictions", "nf_days"):
        con.execute(f"DELETE FROM {t} WHERE user_id=?", (uid,))
    con.execute("DELETE FROM nf_users WHERE id=?", (uid,))


# ---------------------------------------------------------------- dashboard v2 (widgets / plan / series)
def _today(uid):
    u = _profile(uid)
    if not u or not u["kcal_target"]:
        return None, None
    return u, current_day(u)


def widgets(uid):
    u, today = _today(uid)
    if not u:
        return []
    con, d = get_db(), today.isoformat()
    f = con.execute("SELECT COALESCE(SUM(kcal),0) k, COALESCE(SUM(protein),0) p, COALESCE(SUM(carbs),0) c, "
                    "COALESCE(SUM(fat),0) f FROM nf_foods_log WHERE user_id=? AND date=?", (uid, d)).fetchone()
    day = con.execute("SELECT * FROM nf_days WHERE user_id=? AND date=?", (uid, d)).fetchone()
    steps = (day["steps"] if day and day["steps"] is not None else 0)
    target = u["kcal_target"]
    weights = con.execute("SELECT date, weight FROM nf_days WHERE user_id=? AND weight IS NOT NULL ORDER BY date DESC LIMIT 10",
                          (uid,)).fetchall()[::-1]
    out = [{
        "kind": "ring", "key": "calories", "title": "سعرات النهارده", "art": "flame", "tint": "nutrition",
        "value": round(f["k"]), "target": target, "center": f"/ {target:,}", "caption": "سعر حراري",
        "pct": min(100, round(100 * f["k"] / target)) if target else 0,
        "parts": [{"label": "البروتين", "value": round(f["p"]), "unit": "جم", "color": "var(--water)"},
                  {"label": "الكربوهيدرات", "value": round(f["c"]), "unit": "جم", "color": "var(--glow)"},
                  {"label": "الدهون", "value": round(f["f"]), "unit": "جم", "color": "var(--ok)"}],
        "link": url_for("nutrition.food_page"),
        "empty": None if f["k"] else "سجّل أول وجبة وهنحسب الباقي",
    }]
    if weights:
        first, last = weights[0]["weight"], weights[-1]["weight"]
        out.append({
            "kind": "trend", "key": "weight", "title": "وزنك", "art": "scale", "tint": "nutrition",
            "labels": [w["date"][5:] for w in weights], "values": [w["weight"] for w in weights], "unit": "كجم",
            "current": f"{last:g} كجم", "delta": round(last - first, 1) if len(weights) > 1 else None,
            "goal": u["goal_weight"], "link": url_for("nutrition.statistics"),
        })
    else:
        out.append({"kind": "trend", "key": "weight", "title": "وزنك", "art": "scale", "tint": "nutrition", "values": [],
                    "empty": "سجّل وزنك الصبح وهيظهر منحنى التغيير هنا", "link": url_for("nutrition.today")})
    goal_steps = u["steps_target"] or 7000
    pct = round(100 * steps / goal_steps) if goal_steps else 0
    badge = ("ممتاز", "ok") if pct >= 100 else ("قربت", "near") if pct >= 60 else ("ابدأ تتحرك", "muted")
    out.append({
        "kind": "ring", "key": "steps", "title": "نشاطك النهارده", "art": "steps", "tint": "nutrition", "small": True,
        "value": steps, "target": goal_steps, "center": "خطوة", "caption": f"الهدف {goal_steps:,}",
        "pct": min(100, pct), "badge": {"text": badge[0], "tone": badge[1]}, "link": url_for("nutrition.today"),
    })
    return out


def plan(uid):
    u, today = _today(uid)
    if not u:
        return []
    con, d = get_db(), today.isoformat()
    eaten = con.execute("SELECT COUNT(*) FROM nf_foods_log WHERE user_id=? AND date=?", (uid, d)).fetchone()[0]
    water = con.execute("SELECT COALESCE(SUM(ml),0) FROM nf_water_log WHERE user_id=? AND date=?", (uid, d)).fetchone()[0]
    day = con.execute("SELECT * FROM nf_days WHERE user_id=? AND date=?", (uid, d)).fetchone()
    steps = (day["steps"] if day and day["steps"] is not None else 0)
    trained = con.execute("SELECT COUNT(*) FROM nf_exercise_log WHERE user_id=? AND date=?", (uid, d)).fetchone()[0]
    items = [
        {"text": "سجّل وجباتك", "done": bool(eaten or (day and day["food_done"])), "url": url_for("nutrition.food_page")},
        {"text": f"اشرب {u['water_target'] / 1000:g} لتر مية", "done": water >= (u["water_target"] or 2000),
         "url": url_for("nutrition.today")},
        {"text": f"امشي {u['steps_target']:,} خطوة", "done": steps >= (u["steps_target"] or 7000), "url": url_for("nutrition.today")},
    ]
    if u["workout_days"]:
        items.append({"text": "تمرين النهارده", "done": bool(trained), "url": url_for("nutrition.workout_page")})
    return items


def habit_tiles(uid):
    """Fallback daily habits when the Lifestyle section is not used: built from today's nutrition log."""
    u, today = _today(uid)
    if not u:
        return []
    con, d = get_db(), today.isoformat()
    water = con.execute("SELECT COALESCE(SUM(ml),0) FROM nf_water_log WHERE user_id=? AND date=?", (uid, d)).fetchone()[0]
    eaten = con.execute("SELECT COUNT(*) FROM nf_foods_log WHERE user_id=? AND date=?", (uid, d)).fetchone()[0]
    day = con.execute("SELECT * FROM nf_days WHERE user_id=? AND date=?", (uid, d)).fetchone()
    steps = (day["steps"] if day and day["steps"] is not None else 0)
    trained = con.execute("SELECT COUNT(*) FROM nf_exercise_log WHERE user_id=? AND date=?", (uid, d)).fetchone()[0]
    wt = u["water_target"] or 2000
    page = url_for("nutrition.today")
    tile = lambda label, art, done, sub, url=page: {"kind": "link", "label": label, "art": art, "done": done,  # noqa: E731
                                                     "state": "done" if done else "open", "sub": sub, "url": url}
    return [
        tile("المية", "drop", water >= wt, f"{water / 1000:g} من {wt / 1000:g} لتر"),
        tile("الأكل", "apple", bool(eaten), "اتسجل" if eaten else "سجّل وجباتك", url_for("nutrition.food_page")),
        tile("المشي", "steps", steps >= (u["steps_target"] or 7000), f"{steps:,} خطوة"),
        tile("التمرين", "dumbbell", bool(trained), "اتعمل" if trained else "سجّل تمرينك", url_for("nutrition.workout_page")),
    ]


METRICS = [
    {"key": "kcal", "label": "السعرات", "unit": "سعر", "kind": "bar"},
    {"key": "steps", "label": "الخطوات", "unit": "خطوة", "kind": "bar"},
    {"key": "weight", "label": "الوزن", "unit": "كجم", "kind": "line"},
]


def series(uid, key, start, end):
    con = get_db()
    if key == "kcal":
        rows = con.execute("SELECT date, SUM(kcal) v FROM nf_foods_log WHERE user_id=? AND date BETWEEN ? AND ? GROUP BY date",
                           (uid, start, end))
    elif key == "steps":
        rows = con.execute("SELECT date, steps v FROM nf_days WHERE user_id=? AND steps IS NOT NULL AND date BETWEEN ? AND ?",
                           (uid, start, end))
    elif key == "weight":
        rows = con.execute("SELECT date, weight v FROM nf_days WHERE user_id=? AND weight IS NOT NULL AND date BETWEEN ? AND ?",
                           (uid, start, end))
    else:
        return {}
    return {r["date"]: r["v"] for r in rows}


def target(uid, key):
    u = _profile(uid)
    if not u:
        return None
    return {"kcal": u["kcal_target"], "steps": u["steps_target"], "weight": u["goal_weight"]}.get(key)
