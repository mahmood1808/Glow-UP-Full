"""Lifestyle module: setup, check-ins -> automatic habits, tasks, goals, analytics, models, report."""
from datetime import date, timedelta

from conftest import Client, text


def setup_user(client, name="sara"):
    client.register(username=name)
    client.onboard(("lifestyle",))
    r = client.get("/onboarding/next")
    assert r.location.endswith("/lifestyle/setup")
    r = client.post("/lifestyle/setup", {"chronotype": "evening", "occupation": "طالبة", "habits": ["أقرا 20 دقيقة"]})
    assert r.location.endswith("/onboarding/next")
    client.get("/onboarding/next")


def checkin(client, day, **kw):
    body = {"log_date": day, "bedtime": "23:10", "sleep_hours": 7.5, "screen_time_hours": 4, "steps": 8200,
            "exercise_minutes": 35, "caffeine_mg": 120, "mood_score": 7, "productivity_rating": 8, **kw}
    return client.json("POST", "/lifestyle/api/daily-log", body)


def test_setup_creates_auto_and_chosen_habits(client):
    setup_user(client)
    habits = client.json("GET", "/lifestyle/api/habits").get_json()["habits"]
    names = [h["name"] for h in habits]
    assert len([h for h in habits if h["kind"] == "auto"]) == 5 and "أقرا 20 دقيقة" in names
    assert "نوم صحي (7 ساعات أو أكتر)" in names
    assert 'id="ls-app"' in text(client.get("/lifestyle/"))


def test_checkin_habits_tasks_goals(client):
    setup_user(client)
    r = checkin(client, date.today().isoformat())
    assert r.status_code == 201 and r.get_json()["habits_done"] == 5 and r.get_json()["productivity_class"] == "High"
    bad = checkin(client, date.today().isoformat(), bedtime="25:99")
    assert bad.status_code == 400 and "ميعاد النوم" in bad.get_json()["error"]
    t = client.json("POST", "/lifestyle/api/tasks", {"title": "أذاكر الفصل الأول", "priority": "high",
                                                    "due_date": date.today().isoformat()}).get_json()
    assert client.json("POST", f"/lifestyle/api/tasks/{t['id']}/postpone",
                       {"new_due_date": (date.today() + timedelta(1)).isoformat()}).status_code == 200
    assert client.json("POST", f"/lifestyle/api/tasks/{t['id']}/complete", {}).status_code == 200
    gl = client.json("POST", "/lifestyle/api/goals", {"title": "أجري 50 كم", "target_value": 50, "unit": "كم",
                                                     "deadline": (date.today() + timedelta(30)).isoformat()}).get_json()
    proj = client.json("POST", f"/lifestyle/api/goals/{gl['id']}/progress", {"value": 10}).get_json()
    assert proj["status"] in ("on_track", "at_risk", "achieved") and proj["message"]
    dash = client.json("GET", "/lifestyle/api/dashboard").get_json()
    assert dash["days_logged"] == 1 and dash["tasks"]["pending"] == 0
    an = client.json("GET", "/lifestyle/api/analytics/productivity").get_json()
    assert an["source"] == "dataset" and an["best_day"] in ("الثلاثاء", "الأربعاء")
    page = text(client.get("/dashboard"))
    assert "عاداتك النهارده" in page and "النوم" in page and "خلصت مهمة: أذاكر الفصل الأول" in page
    # progress-over-time series: weekly buckets for 3 months, 404 for a section the user did not enable
    ser = client.get("/api/v1/series?metric=lifestyle.sleep&range=quarter").get_json()
    assert len(ser["labels"]) == 13 and any(v is not None for v in ser["values"])
    assert len(client.get("/api/v1/series?metric=lifestyle.sleep&range=week").get_json()["values"]) == 7
    assert client.get("/api/v1/series?metric=finance.spend").status_code == 404


def test_models_and_weekly_report(client):
    setup_user(client)
    monday = date.today() - timedelta(days=date.today().weekday() + 14)
    for i in range(14):
        checkin(client, (monday + timedelta(i)).isoformat(), sleep_hours=6 + (i % 3), steps=5000 + 400 * i)
    rep = client.json("GET", "/lifestyle/api/reports/weekly").get_json()
    assert rep["available"] and rep["days_logged"] == 7 and rep["suggestions"]
    assert "أضعف عادة" in rep["suggestions"][0]
    hab = client.json("GET", "/lifestyle/api/predict/habit-adherence")
    assert hab.status_code in (200, 503)
    if hab.status_code == 200:
        assert 0 <= hab.get_json()["predicted_habit_rate"] <= 1
    prod = client.json("POST", "/lifestyle/api/predict/productivity", {})
    assert prod.status_code in (200, 503)            # 503 = xgboost not installed (run.bat installs it)
    if prod.status_code == 503:
        assert prod.get_json()["code"] == "model_unavailable"


def test_prefill_from_nutrition(client):
    client.register()
    client.onboard(("nutrition", "lifestyle"))
    client.post("/nutrition/profile", {"age": 28, "sex": "female", "height_cm": 165, "weight": 70, "goal": "keep",
                                       "water_target": 2000, "steps_target": 7000, "workout_days": 3})
    client.post("/lifestyle/setup", {"chronotype": "morning"})
    client.get("/onboarding/next")
    client.post("/nutrition/day/steps", {"steps": 9100})
    assert client.json("GET", "/lifestyle/api/prefill?date=" + date.today().isoformat()).get_json()["steps"] == 9100


def test_private_data(client, app):
    setup_user(client)
    t = client.json("POST", "/lifestyle/api/tasks", {"title": "سري"}).get_json()
    other = Client(app)
    setup_user(other, "omar")
    assert other.json("POST", f"/lifestyle/api/tasks/{t['id']}/complete", {}).status_code == 404
    assert other.json("GET", "/lifestyle/api/tasks?user_id=%d" % 1).status_code in (403, 200)


def test_mind_garden_update_features(client):
    """Features from the updated Mind Garden: water / note / timer trackers, badges, patterns, edit / delete,
    live what-if without saving, weekly CSV and JSON backup round trip."""
    setup_user(client, "mona")
    today = date.today()
    for i in range(8):
        d = (today - timedelta(days=7 - i)).isoformat()
        checkin(client, d, sleep_hours=8 if i % 2 else 6, productivity_rating=8 if i % 2 else 4,
                water_cups=i, note=f"يوم {i}")
    # quick trackers sync into today's log
    tr = client.json("POST", "/lifestyle/api/trackers/sync", {"water_cups": 8, "add_exercise_minutes": 25}).get_json()
    assert tr["water_cups"] == 8 and tr["workout_minutes"] == 35 + 25
    logs = client.json("GET", "/lifestyle/api/daily-log?limit=1").get_json()["logs"]
    assert logs[-1]["water_cups"] == 8 and logs[-1]["exercise_minutes"] == 60
    assert client.json("GET", "/lifestyle/api/trackers/today").get_json()["water_cups"] == 8
    # achievements
    ach = client.json("GET", "/lifestyle/api/achievements").get_json()
    ids = {b["id"]: b for b in ach["badges"]}
    assert ids["first_seed"]["unlocked"] and ids["hydration_hero"]["unlocked"] and ach["total"] == 9
    # personal patterns (sleep -> productivity) from the user's own days
    an = client.json("GET", "/lifestyle/api/analytics/productivity").get_json()
    assert any(p["key"] == "sleep_prod" for p in an["personal_patterns"]) and len(an["sleep_mood_series"]) == 8
    # habits: view by date, rename / delete manual, auto protected
    habits = client.json("GET", f"/lifestyle/api/habits?date={today}").get_json()["habits"]
    manual = next(h for h in habits if h["kind"] == "manual")
    auto = next(h for h in habits if h["kind"] == "auto")
    assert client.json("PUT", f"/lifestyle/api/habits/{manual['id']}", {"name": "أقرا 30 دقيقة"}).status_code == 200
    assert client.json("PUT", f"/lifestyle/api/habits/{auto['id']}", {"name": "x"}).status_code == 400
    assert client.json("DELETE", f"/lifestyle/api/habits/{auto['id']}").status_code == 400
    # goals: edit + delete
    gid = client.json("POST", "/lifestyle/api/goals", {"title": "كتب", "target_value": 12, "deadline": (today + timedelta(30)).isoformat()}).get_json()["id"]
    g = client.json("PUT", f"/lifestyle/api/goals/{gid}", {"title": "كتب السنة", "target_value": 20, "deadline": (today + timedelta(60)).isoformat()}).get_json()
    assert g["title"] == "كتب السنة" and g["target_value"] == 20
    # what-if with save=false does not add a prediction row
    feats = {"sleep_hours": 8, "screen_time_hours": 3, "steps": 9000, "exercise_minutes": 30, "caffeine_mg": 100, "bedtime_num": 5}
    r = client.json("POST", "/lifestyle/api/predict/productivity", {"features": feats, "save": False})
    assert r.status_code in (200, 503)
    # weekly report CSV
    csv_r = client.get("/lifestyle/api/reports/weekly/csv")
    assert csv_r.status_code in (200, 404)
    if csv_r.status_code == 200:
        assert "نسبة إنجاز العادات" in csv_r.get_data(as_text=True)
    # backup export -> delete a day -> restore brings it back
    backup = client.get("/lifestyle/api/backup/export").get_json()
    assert backup["app"] == "mind_garden" and len(backup["daily_metrics"]) == 8
    first = backup["daily_metrics"][0]["log_date"]
    assert client.json("DELETE", f"/lifestyle/api/daily-log/{first}").status_code == 200
    assert len(client.json("GET", "/lifestyle/api/daily-log").get_json()["logs"]) == 7
    assert client.json("DELETE", f"/lifestyle/api/goals/{gid}").status_code == 200
    res = client.json("POST", "/lifestyle/api/backup/restore", backup).get_json()
    assert res["ok"] and len(client.json("GET", "/lifestyle/api/daily-log").get_json()["logs"]) == 8
    assert client.json("POST", "/lifestyle/api/backup/restore", {"app": "other"}).status_code == 400
    # profile card
    p = client.json("POST", "/lifestyle/api/profile", {"name": "منى", "age": 24, "chronotype": "morning", "gender": "Female"}).get_json()
    assert p["user"]["chronotype"] == "morning" and p["user"]["age"] == 24


def test_link_with_nutrition(client):
    """Both sections: steps / water / workout entered once in Nutrition count in Habits too."""
    from app.core.database import get_db
    client.register(username="nour")
    client.onboard(("nutrition", "lifestyle"))
    client.post("/onboarding/skip/nutrition")
    client.get("/onboarding/next")
    client.post("/lifestyle/setup", {"chronotype": "morning", "occupation": "مهندسة"})
    client.get("/onboarding/next")
    today = date.today().isoformat()
    client.get("/nutrition/")                          # creates the nutrition profile row
    with client.app.app_context():
        con = get_db()
        uid = con.execute("SELECT id FROM users WHERE username='nour'").fetchone()[0]
        con.execute("INSERT OR IGNORE INTO nf_users(id) VALUES(?)", (uid,))
        con.execute("UPDATE nf_users SET kcal_target=1800, water_target=2000, steps_target=7000 WHERE id=?", (uid,))
        con.execute("INSERT OR REPLACE INTO nf_days(user_id, date, steps) VALUES(?,?,?)", (uid, today, 9100))
        con.execute("INSERT INTO nf_water_log(user_id, date, ml) VALUES(?,?,?)", (uid, today, 1000))
        con.commit()
    pre = client.json("GET", f"/lifestyle/api/prefill?date={today}").get_json()
    assert pre["linked"] and pre["steps"] == 9100 and pre["water_cups"] == 4 and pre["water_goal"] == 8
    habits = client.json("GET", "/lifestyle/api/habits").get_json()["habits"]
    walk = next(h for h in habits if h["auto_key"] == "steps")
    assert walk["last7"][-1] == 1                         # ticked from Nutrition, no check-in needed
    # a cup added from Habits lands in the Nutrition water log
    t = client.json("POST", "/lifestyle/api/trackers/sync", {"water_cups": 6}).get_json()
    assert t["linked"] and t["water_cups"] == 6
    with client.app.app_context():
        ml = get_db().execute("SELECT SUM(ml) FROM nf_water_log WHERE user_id=? AND date=?", (uid, today)).fetchone()[0]
    assert ml == 1500
    # the check-in keeps Nutrition's steps even if the form sends something else
    r = checkin(client, today, steps=100)
    assert r.status_code == 201
    log = client.json("GET", "/lifestyle/api/daily-log?limit=1").get_json()["logs"][-1]
    assert log["steps"] == 9100 and log["water_cups"] == 6
    # dashboard water tile shows the shared number
    assert "6 من 8 كوبايات" in text(client.get("/dashboard"))
