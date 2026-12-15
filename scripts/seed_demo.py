"""Create (or re-create) a DEMO account so you can explore every section with data.

    login: demo   password: demo12345

The data is the original projects' own demo material, never mixed with real accounts:
  * Nutrition & Fitness: the glowup_v18 demo (63 synthetic days, weight trend, workouts) + its saved forecasts.
  * Lifestyle: the 88 real check-ins of Mind Garden's demo user (Kaggle "everyday life" dataset), moved so the
    last one is yesterday.
  * Finance: 3 months of transactions of one "EntryLevel" user from the finance project's Egyptian dataset.
  * Skin Care: a profile + the routine the recommender builds for it, with 3 weeks of check-ins.
Run it with the GlowUp Python (run.bat --demo does this for you).
"""
import csv
import os
import random
import sys
from datetime import date, datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ.setdefault("GLOWUP_NO_WARM", "1")

from app import create_app  # noqa: E402
from app.core import models  # noqa: E402
from app.core.database import get_db  # noqa: E402
from app.core.registry import registry  # noqa: E402

USERNAME, PASSWORD = "demo", "demo12345"


def seed_nutrition(con, uid):
    from app.modules.nutrition.engine import ml, stats
    con.execute("INSERT INTO nf_users(id,age,sex,height_cm,weight,goal,kcal_target,water_target,steps_target,"
                "workout_days,reminder,goal_weight,goal_start) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (uid, 25, "male", 175, 82, "lose", 1900, 2000, 7000, 3, "21:00", 76, 82))
    random.seed(1)
    weight = 82.0
    for i in range(63, 0, -1):
        d = (date.today() - timedelta(i)).isoformat()
        kcal = random.gauss(1950, 200)
        con.execute("INSERT INTO nf_days(user_id,date,weight,steps,food_done) VALUES(?,?,?,?,1)",
                    (uid, d, round(weight + random.gauss(0, .25), 1), int(random.gauss(7500, 1500))))
        con.execute("INSERT INTO nf_foods_log(user_id,date,name,amount,unit,kcal) VALUES(?,?,?,?,?,?)",
                    (uid, d, "إجمالي تجريبي", 100, "g", kcal))
        con.execute("INSERT INTO nf_water_log(user_id,date,ml) VALUES(?,?,?)",
                    (uid, d, random.choice([1500, 2000, 2250, 2500])))
        if i % 7 in (1, 3, 5):
            con.execute("INSERT INTO nf_exercise_log(user_id,date,name,amount,unit) VALUES(?,?,?,?,?)",
                        (uid, d, "حديد عادي", 45, "min"))
        weight -= (2400 - kcal) / 7700
    meal = con.execute("INSERT INTO nf_meals(user_id,name) VALUES(?,?)", (uid, "فطاري")).lastrowid
    for item in (("بيضة مسلوقة (حوالي 50 جم)", 2, "piece", 142), ("عيش بلدي (رغيف)", 1, "piece", 140)):
        con.execute("INSERT INTO nf_meal_items(meal_id,name,amount,unit,kcal) VALUES(?,?,?,?,?)", (meal, *item))
    con.commit()
    user = con.execute("SELECT * FROM nf_users WHERE id=?", (uid,)).fetchone()
    h, model = stats.history(user, date.today() - timedelta(1)), ml.load()
    for t in range(27, len(h) - 1, 7):
        past = h.iloc[:t + 1]
        p = ml.predict(model, past, user["age"], user["height_cm"], 1)
        con.execute("INSERT INTO nf_predictions VALUES(?,?,?,?,?)",
                    (uid, past.date.iloc[-1], p["now"], p["week"], p["method"]))
    models.update_profile(uid, weight_kg=round(weight, 1))
    con.commit()


def seed_lifestyle(con, uid):
    from app.modules.lifestyle.engine import logic
    con.execute("INSERT INTO ls_lifestyle_profiles(id,name,age,gender,occupation,chronotype) VALUES(?,?,?,?,?,?)",
                (uid, "ضيف تجريبي", 29, "Female", "شغل من البيت", "neither"))
    con.commit()
    logic.create_auto_habits(uid)
    rows = list(csv.DictReader(open(ROOT / "app/modules/lifestyle/data/demo_days.csv", encoding="utf-8")))
    last = date.fromisoformat(rows[-1]["log_date"])
    shift = (date.today() - timedelta(1)) - last
    for r in rows:
        day = (date.fromisoformat(r["log_date"]) + shift).isoformat()
        con.execute("INSERT INTO ls_sleep_logs(user_id,log_date,bedtime,sleep_hours) VALUES(?,?,?,?)",
                    (uid, day, r["bedtime"], float(r["sleep_hours"])))
        con.execute("INSERT INTO ls_daily_metrics(user_id,log_date,screen_time_hours,steps,exercise_minutes,caffeine_mg,"
                    "mood_score,productivity_rating) VALUES(?,?,?,?,?,?,?,?)",
                    (uid, day, float(r["screen_time_hours"]), int(r["steps"]), int(r["exercise_minutes"]),
                     int(r["caffeine_mg"]), float(r["mood_score"]), int(r["productivity_rating"])))
        con.commit()
        logic.sync_auto_habit_logs(uid, {**r, "log_date": day, "sleep_hours": float(r["sleep_hours"]),
                                         "steps": int(r["steps"]), "exercise_minutes": int(r["exercise_minutes"]),
                                         "caffeine_mg": int(r["caffeine_mg"]), "mood_score": float(r["mood_score"]),
                                         "productivity_rating": int(r["productivity_rating"]),
                                         "screen_time_hours": float(r["screen_time_hours"])})
    today = date.today()
    for title, due, prio in (("أخلص تقرير المشروع", today + timedelta(2), "high"), ("أحجز ميعاد دكتور الأسنان", today + timedelta(5), "medium")):
        tid = con.execute("INSERT INTO ls_tasks(user_id,title,due_date,priority) VALUES(?,?,?,?)",
                          (uid, title, due.isoformat(), prio)).lastrowid
        con.execute("INSERT INTO ls_task_logs(task_id,user_id,action) VALUES(?,?,'created')", (tid, uid))
    gid = con.execute("INSERT INTO ls_personal_goals(user_id,title,target_value,unit,start_value,start_date,deadline)"
                      " VALUES(?,?,?,?,?,?,?)", (uid, "أقرا 12 كتاب", 12, "كتاب", 0, (today - timedelta(40)).isoformat(),
                                                (today + timedelta(50)).isoformat())).lastrowid
    for back, value in ((30, 1), (15, 3), (2, 5)):
        con.execute("INSERT INTO ls_goal_progress(goal_id,log_date,value) VALUES(?,?,?)",
                    (gid, (today - timedelta(back)).isoformat(), value))
    con.commit()


def seed_finance(con, uid):
    con.execute("INSERT INTO fn_settings(user_id,user_type,monthly_income,monthly_budget,saving_goal) VALUES(?,?,?,?,?)",
                (uid, "EntryLevel", 9464.55, 7098.41, 946.45))
    rows = [r for r in csv.DictReader(open(ROOT / "app/modules/finance/data/egyptian_finance_data.csv", encoding="utf-8-sig"))
            if r["user_id"] == "2"]
    months = sorted({r["date"][:7] for r in rows})[-3:]
    now = date.today()
    target = [((now.year * 12 + now.month - 1 - k) // 12, (now.year * 12 + now.month - 1 - k) % 12 + 1) for k in (2, 1, 0)]
    for (y, m), src in zip(target, months):
        for r in (x for x in rows if x["date"].startswith(src)):
            day = min(int(r["date"][8:10]), 28)
            d = date(y, m, day)
            if d > now:
                continue
            con.execute("INSERT INTO fn_transactions(user_id,txn_type,category,amount,description,txn_date) VALUES(?,?,?,?,?,?)",
                        (uid, r["transaction_type"], r["category"], float(r["amount"]), r["description"], d.isoformat()))
    con.execute("INSERT INTO fn_obligations(user_id,category,amount,description,due_date,paid) VALUES(?,?,?,?,?,?)",
                (uid, "rent", 2500, "إيجار الشقة", date(now.year, now.month, min(28, now.day)).isoformat(), 1))
    con.execute("INSERT INTO fn_savings_goals(user_id,name,target_amount,current_amount,deadline) VALUES(?,?,?,?,?)",
                (uid, "لابتوب جديد", 25000, 9000, (now + timedelta(150)).isoformat()))
    con.commit()


def seed_skincare(con, uid):
    from app.modules.skincare.engine import tracking
    from app.modules.skincare.engine.routine import build_routine
    from app.modules.skincare.routes import _Data, to_profile
    profile = dict(skin_type="Combination", sensitive=False, concerns=["Acne"], markets=[], fragrance_free=False,
                   budgets=[], wears_makeup=False, gender="m")
    tracking.save_profile(con, uid, profile)
    rec, catalog = _Data.get()
    routine = build_routine(rec, to_profile(profile), {}, False, catalog)
    for items in routine.values():
        for it in items:
            if it.get("product"):
                it["have"] = True
    start = date.today() - timedelta(21)
    tracking.save_routine(con, uid, routine, start)
    random.seed(3)
    for i in range(21, 0, -1):
        d = date.today() - timedelta(i)
        for per in ("AM", "PM"):
            for it in routine[per]:
                if it.get("product") and random.random() < 0.8:
                    tracking.toggle_step(con, uid, d, per.lower(), it["step_key"])
        if i % 3 == 0:
            tracking.set_rating(con, uid, d, random.choice([3, 3, 4, 4, 5]))


def main():
    app = create_app()
    with app.app_context():
        old = models.user_by_username(USERNAME)
        if old:
            models.delete_user(old["id"], [m.cleanup for m in registry.modules if m.cleanup])
        uid = models.create_user(USERNAME, PASSWORD, "ضيف تجريبي")
        models.update_user(uid, onboarded=1)
        models.update_profile(uid, age=25, gender="male", height_cm=175, weight_kg=82, activity_level="light")
        models.set_goals(uid, ["weight", "money", "habits", "skin"])
        for m in registry.sections:
            models.set_module(uid, m.key, enabled=True, setup_done=True)
        con = get_db()
        seed_nutrition(con, uid)
        seed_lifestyle(con, uid)
        seed_finance(con, uid)
        seed_skincare(con, uid)
        models.record(uid, "core", "اتعمل الحساب التجريبي ببيانات المشاريع الأصلية", "sparkle")
    print(f"Demo account ready: {USERNAME} / {PASSWORD}")


if __name__ == "__main__":
    main()
