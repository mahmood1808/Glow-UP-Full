"""The original glowup_v18 test-suite, run against the integrated Nutrition & Fitness module.

Only the plumbing changed: an adapter registers users through GlowUp (one platform account, nutrition
section enabled) and routes the original URLs to /nutrition/...; the assertions are the original ones.
"""
import os
import re
import sys
import tempfile

import pytest
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from app.modules.nutrition.engine import db, nutrition  # noqa: E402

KEEP = ("/login", "/register", "/logout", "/static", "/onboarding", "/account", "/dashboard", "/api/v1")


def _url(url):
    return url if url.startswith(KEEP) else "/nutrition" + (url if url != "/" else "/")


class PrefixClient:
    def __init__(self, inner):
        self.inner = inner

    def get(self, url, *a, **kw):
        return self.inner.get(_url(url), *a, **kw)

    def post(self, url, *a, **kw):
        return self.inner.post(_url(url), *a, **kw)

    def session_transaction(self):
        return self.inner.session_transaction()

    def __getattr__(self, name):
        return getattr(self.inner, name)


class AppAdapter:
    def __init__(self, app):
        self.app = app

    def test_client(self):
        return PrefixClient(self.app.test_client())

    def app_context(self):
        return self.app.app_context()

    def __getattr__(self, name):
        return getattr(self.app, name)


def create_app(cfg):
    os.environ["GLOWUP_DATA"] = tempfile.mkdtemp(prefix="nf-")
    from app import create_app as make
    from app.core import auth
    auth.FAILED.clear()
    return AppAdapter(make(cfg))


def token(c):
    c.get("/login")
    with c.session_transaction() as s:
        return s["csrf"]


def post(c, url, **data):
    with c.session_transaction() as s:
        data["csrf"] = s["csrf"]
    return c.post(url, data=data, follow_redirects=True)


def signup(app, name):
    c = app.test_client()
    token(c)
    post(c, "/register", display_name=name, username=name, password="password123", confirm="password123")
    post(c, "/onboarding/", display_name=name, age=25, gender="male")
    post(c, "/onboarding/goals", sections="nutrition")
    post(c, "/onboarding/skip/nutrition")
    return c


PLAN = dict(age=25, sex="male", height_cm=175, weight=80, goal="lose", kcal_target="",
            water_target=2000, steps_target=7000, workout_days=3, reminder="21:00")


def test_full_flow(tmp_path):
    app = create_app({"TESTING": True, "DATABASE": str(tmp_path / "t.db")})
    c = signup(app, "first")
    assert "خطتي" in c.get("/profile").text
    assert "18" in post(c, "/profile", **{**PLAN, "age": 15}).text
    assert post(c, "/profile", **PLAN).status_code == 200
    assert "سجل كام يوم" in c.get("/stats").text
    food = c.get("/api/foods?q=بيبسى عادي").json[0]
    assert "139" in post(c, "/food", food_id=food["id"], amount=330).text
    post(c, "/water", ml=500)
    post(c, "/exercise", name="ضغط", amount=50)
    assert "حرق حوالي" in c.get("/workout").text and "سعر حرقتها" in c.get("/").text
    for bad in ("nan", "-5", "abc"):
        assert post(c, "/water", ml=bad).status_code == 200
    for i in range(35):
        d = (date.today() - timedelta(i)).isoformat()
        post(c, "/food", date=d, food_id=food["id"], amount=3000)
        post(c, "/day", date=d, weight=80 - (35 - i) * 0.02, steps=8000, food_done="on")
    page = c.get("/stats").text
    assert "Ridge" in page and "التزام" in page
    # الحماية: من غير CSRF، ومحاولة حذف بيانات مستخدم تاني
    assert c.post("/water", data={"ml": 100}).status_code == 400
    other = signup(app, "second")
    post(other, "/profile", **PLAN)
    assert post(other, "/delete/water/1").status_code == 404
    assert app.test_client().get("/").status_code == 302


def test_sparse_data_uses_equation(tmp_path):
    app = create_app({"TESTING": True, "DATABASE": str(tmp_path / "t.db")})
    c = signup(app, "sparse")
    post(c, "/profile", **PLAN)
    food = c.get("/api/foods?q=شيبسي").json[0]
    for i in range(1, 5):
        d = (date.today() - timedelta(i)).isoformat()
        post(c, "/food", date=d, food_id=food["id"], amount=300)
        post(c, "/day", date=d, weight=80, food_done="on")
    page = c.get("/stats").text
    assert "الطريقة: المعادلة" in page


def test_custom_food_is_private_and_categories(tmp_path):
    app = create_app({"TESTING": True, "DATABASE": str(tmp_path / "t.db")})
    a, b = signup(app, "owner"), signup(app, "other")
    for c in (a, b):
        post(c, "/profile", **PLAN)
    post(a, "/food/custom", name="فتة ماما", kcal=450, grams=300)
    post(a, "/food/custom", name="ساندوتش البيت", kcal=250, grams="")
    mine = a.get("/api/foods?cat=أكلاتي").json
    assert {f["name"]: round(f["kcal"]) for f in mine} == {"فتة ماما": 150, "ساندوتش البيت": 250}
    serving = next(f for f in mine if f["unit"] == "serving")
    assert "500 سعر" in post(a, "/food", food_id=serving["id"], amount=2).text
    assert not [f for f in b.get("/api/foods?q=فتة ماما").json if f["mine"]]
    assert "اختار الأكلة" in post(b, "/food", food_id=serving["id"], amount=1).text
    assert post(b, f"/delete/custom/{serving['id'][1:]}").status_code == 404
    assert post(b, "/food/again/1").status_code == 404
    assert "اتضاف" in post(a, "/food/again/1").text
    fish = a.get("/api/foods?cat=أسماك ومأكولات بحرية&q=بلطي").json
    assert fish and all("بلطي" in f["name"] for f in fish)
    assert post(a, f"/delete/custom/{serving['id'][1:]}").status_code == 200


def test_new_groups_and_eggs_by_piece(tmp_path):
    app = create_app({"TESTING": True, "DATABASE": str(tmp_path / "t.db")})
    c = signup(app, "eggs")
    post(c, "/profile", **PLAN)
    eggs = [e for e in c.get("/api/foods?cat=بيض").json if e["unit"] == "piece"]
    assert [(e["unit"], e["kcal"]) for e in eggs] == [("piece", 70), ("piece", 90)]
    assert "140 سعر" in post(c, "/food", food_id=eggs[0]["id"], amount=2).text
    page = post(c, "/food", food_id=eggs[1]["id"], amount=1).text
    assert "90 سعر" in page and "واحدة" in page
    for cat in ("خضروات", "فواكه", "جبن وألبان وزبادي"):
        assert c.get(f"/api/foods?cat={cat}").json
    banana = c.get("/api/foods?q=موز&cat=فواكه").json[0]
    assert "147 سعر" in post(c, "/food", food_id=banana["id"], amount=150).text


def test_bread_by_loaf(tmp_path):
    app = create_app({"TESTING": True, "DATABASE": str(tmp_path / "t.db")})
    c = signup(app, "bread")
    post(c, "/profile", **PLAN)
    bread = c.get("/api/foods?cat=عيش ومخبوزات").json
    bread = [b for b in bread if b["unit"] == "piece"]
    assert len(bread) == 5
    found = c.get("/api/foods?q=عيش بلدي").json
    baladi = next(b for b in found if b["unit"] == "piece")
    assert "278 سعر" in post(c, "/food", food_id=baladi["id"], amount=2).text


def test_calorie_range():
    from app.modules.nutrition.engine import stats
    assert stats.kcal_range(2000) == (1800, 2200)
    for eaten, status in ((1800, "ok"), (2000, "ok"), (2200, "ok"), (1750, "near"),
                          (2400, "near"), (1599, "far"), (2401, "far")):
        assert stats.kcal_status(eaten, 2000) == status, eaten


def test_no_emoji_in_interface():
    import re
    root = Path(__file__).parent.parent / "app"
    emoji = re.compile("[\U0001F000-\U0001FAFF\u2600-\u27BF\u2B50]")
    for f in [*root.glob("templates/**/*.html"), *root.glob("static/css/**/*.css"), *root.glob("static/js/*.js"),
              *root.glob("static/js/modules/*.js"), root / "modules/nutrition/routes.py",
              root / "modules/nutrition/engine/stats.py"]:
        assert not emoji.search(f.read_text(encoding="utf-8")), f.name


def make_history(days=35, food=2000.0, start=80.0, per_day=-1.5 / 27):
    import pandas as pd
    first = date.today() - timedelta(days)
    return pd.DataFrame([dict(
        day=i, date=(first + timedelta(i)).isoformat(), weight=start + per_day * i, food=food,
        eaten=food, burn=2600.0, steps=8000.0, minutes=0.0, water=2000, trained=i % 3 == 0,
        exercises=int(i % 3 == 0), logged=True) for i in range(days)])


USER = dict(age=25, sex="male", height_cm=175, weight=80, goal="lose", kcal_target=2000,
            water_target=2000, steps_target=7000, workout_days=3, goal_weight=74, goal_start=82)


def test_actual_burn_and_goal():
    from app.modules.nutrition.engine import insights
    h = make_history()
    info = insights.actual_burn(h, USER, 1500)
    expected = 2000 + 1.5 / 27 * 7700
    assert info["ready"] and info["reliable"] and abs(info["burn"] - expected) <= 1
    assert abs(info["target"] - (expected - 550)) <= 5
    assert not insights.actual_burn(h.iloc[:20], USER, 1500)["ready"]
    low = insights.actual_burn(make_history(food=1000, per_day=0), USER, 1500)
    assert low["ready"] and not low["reliable"] and low["target"] >= 1500
    goal = insights.goal_progress(h, USER)
    assert 0 < goal["percent"] < 100 and goal["eta"] > date.today()
    away = insights.goal_progress(make_history(per_day=0.05), USER)
    assert away["eta"] is None
    assert insights.goal_progress(h, {**USER, "goal_weight": None}) is None


def test_weekly_report():
    from app.modules.nutrition.engine import insights
    assert insights.weekly_report(make_history(5), USER) is None
    report = insights.weekly_report(make_history(food=1200), USER)
    assert any("أقل من النطاق" in line for line in report["lines"])


def test_meals_plan_and_accuracy(tmp_path):
    from app.modules.nutrition.engine import db
    app = create_app({"TESTING": True, "DATABASE": str(tmp_path / "t.db")})
    c, other = signup(app, "meals"), signup(app, "intruder")
    assert "أقل من الطبيعي" in post(c, "/profile", **PLAN, goal_weight=45).text
    assert "لازم يكون أقل" in post(c, "/profile", **PLAN, goal_weight=90).text
    post(c, "/profile", **PLAN, goal_weight=74)
    post(other, "/profile", **PLAN)
    egg = next(e for e in c.get("/api/foods?cat=بيض").json if e["unit"] == "piece")
    post(c, "/food", food_id=egg["id"], amount=2)
    assert "اتحفظت وجبة" in post(c, "/meal/save", name="فطاري", item=1).text
    assert "اكتب اسم الوجبة" in post(other, "/meal/save", name="سرقة", item=1).text
    assert post(other, "/meal/add/1").status_code == 404
    assert post(other, "/delete/meal/1").status_code == 404
    assert "اتضافت وجبة" in post(c, "/meal/add/1").text
    assert "280" in c.get("/").text
    assert post(c, "/delete/meal/1").status_code == 200
    with app.app_context():
        assert db.get().execute("SELECT COUNT(*) FROM nf_meal_items").fetchone()[0] == 0
    assert "ما تكفيش" in post(c, "/plan/apply").text
    for i in range(35, 0, -1):
        d = (date.today() - timedelta(i)).isoformat()
        post(c, "/food", date=d, food_id=egg["id"], amount=28)
        post(c, "/day", date=d, weight=round(80 - (35 - i) * 0.05, 2), steps=8000, food_done="on")
    page = c.get("/stats").text
    assert "حرقك الفعلي" in page and "حدّث خطتي" in page and "من الطريق" in page
    assert "اتحدثت خطتك" in post(c, "/plan/apply").text
    # التوقع اتحفظ مرة واحدة وما بيتغيرش
    c.get("/stats")
    with app.app_context():
        rows = db.get().execute("SELECT * FROM nf_predictions").fetchall()
        assert len(rows) == 1
        from app.modules.nutrition.engine import insights
        later = date.today() + timedelta(10)
        for k in range(0, 8):
            day = date.fromisoformat(rows[0]["made_on"]) + timedelta(k + 1)
            db.get().execute("INSERT OR REPLACE INTO nf_days(user_id,date,weight,steps,food_done) VALUES(1,?,?,NULL,0)", (day.isoformat(), 78.0))
        result = insights.accuracy({"id": 1}, later)
        assert result["count"] == 1
        assert abs(result["mae"] - abs(rows[0]["predicted"] - 78)) < 1e-9


@pytest.mark.skip(reason='legacy standalone app.db upgrade; GlowUp imports old data through the JSON backup page')
def test_old_database_is_upgraded(tmp_path):
    import sqlite3
    path = tmp_path / "old.db"
    con = sqlite3.connect(path)
    con.execute("CREATE TABLE nf_users(id INTEGER PRIMARY KEY, username TEXT UNIQUE NOT NULL,"
                " password TEXT NOT NULL, age INTEGER, sex TEXT, height_cm REAL, weight REAL,"
                " goal TEXT, kcal_target INTEGER, water_target INTEGER, steps_target INTEGER,"
                " workout_days INTEGER, reminder TEXT)")
    con.commit()
    con.close()
    app = create_app({"TESTING": True, "DATABASE": str(path)})
    c = signup(app, "upgraded")
    assert post(c, "/profile", **PLAN, goal_weight=74).status_code == 200
    assert c.get("/stats").status_code == 200


def test_phone_steps(tmp_path):
    import json
    from app.modules.nutrition.engine import db
    from app.modules.nutrition.engine import stats
    f = tmp_path / "steps.json"
    app = create_app({"TESTING": True, "DATABASE": str(tmp_path / "t.db"),
                      "ANDROID": True, "STEPS_FILE": str(f)})
    c = signup(app, "walker")
    post(c, "/profile", **PLAN)
    today, old = date.today().isoformat(), (date.today() - timedelta(3)).isoformat()
    row = lambda: _day(app, today)

    f.write_text(json.dumps({today: 4000, old: 999}))
    c.get("/")
    assert row() is None                       # مش متفعل
    assert 'data-steps="off"' in c.get("/").text
    post(c, "/steps/auto", on="1")
    page = c.get("/").text
    assert row()["steps"] == 4000 and "من الموبايل: 4000" in page and 'data-steps="on"' in page
    assert _day(app, old) is None              # قبل التفعيل
    f.write_text(json.dumps({today: 6500}))
    c.get("/")
    assert row()["steps"] == 6500
    post(c, "/day", steps="3000", weight="80")  # بإيده: ما يتغيرش
    c.get("/")
    assert row()["steps"] == 3000 and row()["steps_auto"] == 0
    post(c, "/day", steps="", weight="80")      # فاضية: يرجع للموبايل
    c.get("/")
    assert row()["steps"] == 6500 and row()["weight"] == 80

    # المشي المسجل كتمرين ما يتحسبش مرتين في الحرق
    with app.app_context():
        user = db.get().execute("SELECT * FROM nf_users").fetchone()
        before = stats.history(user).iloc[-1]
    post(c, "/exercise", name="مشي متوسط", amount=30)
    with app.app_context():
        after = stats.history(user).iloc[-1]
    assert after.steps == 6500 and after.net_steps == 3500

    # حساب تاني يفعل: العد يتنقل له
    other = signup(app, "second")
    post(other, "/profile", **PLAN)
    post(other, "/steps/auto", on="1")
    with app.app_context():
        assert [r[0] for r in db.get().execute(
            "SELECT u.username FROM nf_users n JOIN users u ON u.id=n.id WHERE n.phone_steps_since IS NOT NULL")] == ["second"]
    f.write_text("{broken")
    assert other.get("/").status_code == 200


def _day(app, d):
    from app.modules.nutrition.engine import db
    with app.app_context():
        return db.get().execute("SELECT * FROM nf_days WHERE user_id=1 AND date=?", (d,)).fetchone()


def test_backup_restore_and_research(tmp_path):
    import io
    import json
    app = create_app({"TESTING": True, "DATABASE": str(tmp_path / "t.db")})
    c = signup(app, "secretname")
    post(c, "/profile", **PLAN)
    post(c, "/food/custom", name="اكلة سرية", kcal=300)
    post(c, "/water", ml=500)
    post(c, "/exercise", name="ضغط", amount=20)
    post(c, "/day", weight=79.5, steps=5000, food_done="on")
    with c.session_transaction() as s:
        uid = s["uid"]
    from app.modules.nutrition.engine import db
    with app.app_context():
        item = db.get().execute("SELECT id FROM nf_foods_log WHERE user_id=?", (uid,)).fetchone()[0]
    post(c, "/meal/save", name="وجبتي", item=item)
    saved = c.get("/backup")
    assert "attachment" in saved.headers["Content-Disposition"]
    data = saved.get_json()
    assert data["meals"][0]["items"] and "password" not in saved.text and "secretname" not in saved.text

    def upload(client, content):
        with client.session_transaction() as s:
            csrf = s["csrf"]
        return client.post("/restore", follow_redirects=True, content_type="multipart/form-data",
                           data={"csrf": csrf, "confirm": "on",
                                 "file": (io.BytesIO(content.encode()), "b.json")})

    fresh = signup(app, "newphone")             # حساب جديد من غير خطة
    assert "رجعت بياناتك" in upload(fresh, saved.text).text
    again = fresh.get("/backup").get_json()
    for key in data:
        assert again[key] == data[key], key

    # ملف بايظ أو متلاعب فيه: ولا حاجة تتغير
    young = json.loads(saved.text)
    young["profile"]["age"] = 12
    half = json.loads(saved.text)
    half["exercise_log"][0]["name"] = "حاجة غلط"
    inject = json.loads(saved.text)
    inject["days"][0]["weight"] = "<script>"
    twice = json.loads(saved.text)
    twice["days"] *= 2
    for bad in ["x", "[]", "{}", "[" * 100000, *map(json.dumps, (young, half, inject, twice))]:
        assert "ما اتغيرش" in upload(fresh, bad).text, bad[:40]
        assert fresh.get("/backup").get_json()["water_log"] == data["water_log"]
    # حساب المصدر ما اتأثرش
    assert c.get("/backup").get_json()["days"] == data["days"]

    assert "توافق" in post(c, "/research").text
    r = post(c, "/research", consent="on")
    shared = r.get_json()
    assert shared["days"][-1]["weight"] == 79.5 and shared["days"][-1]["steps_source"] == "manual"
    for private in ("secretname", "اكلة سرية", "وجبتي", date.today().isoformat()):
        assert private not in r.text
    assert post(c, "/research", consent="on").get_json()["participant"] == shared["participant"]


@pytest.mark.skip(reason='legacy standalone app.db upgrade; GlowUp imports old data through the JSON backup page')
def test_old_database_is_upgraded(tmp_path):
    import sqlite3
    path = tmp_path / "old.db"
    con = sqlite3.connect(path)
    con.executescript("""CREATE TABLE nf_users(id INTEGER PRIMARY KEY, username TEXT, password TEXT,
      age INTEGER, sex TEXT, height_cm REAL, weight REAL, goal TEXT, kcal_target INTEGER,
      water_target INTEGER, steps_target INTEGER, workout_days INTEGER, reminder TEXT);
      CREATE TABLE nf_days(user_id INTEGER, date TEXT, weight REAL, steps INTEGER,
      food_done INTEGER NOT NULL DEFAULT 0, PRIMARY KEY(user_id,date));""")
    con.close()
    app = create_app({"TESTING": True, "DATABASE": str(path)})
    c = signup(app, "upgraded")
    post(c, "/profile", **PLAN)
    post(c, "/day", steps=100)
    assert c.get("/").status_code == 200 and c.get("/backup").status_code == 200


def test_smart_reminder(tmp_path):
    import json
    from app.modules.nutrition.engine import reminders
    f = tmp_path / "phone_steps.json"
    app = create_app({"TESTING": True, "DATABASE": str(tmp_path / "app.db"),
                      "ANDROID": True, "STEPS_FILE": str(f)})
    assert reminders.message(tmp_path) == ""                  # مفيش مستخدمين
    c = signup(app, "reminded")
    assert reminders.message(tmp_path) == ""                  # لسه من غير خطة
    post(c, "/profile", **PLAN)
    c.get("/")
    today = date.today()
    msg = lambda day=today: json.loads(reminders.message(tmp_path, day) or '{"lines": []}')["lines"]
    text = " | ".join(msg())
    for part in ("لسه ما سجلتش أكلك", "2000 مل", "سجل وزنك", "خطواتك", "0 من 3"):
        assert part in text, part

    post(c, "/food/custom", name="فطار", kcal=500)
    post(c, "/water", ml=1500)
    assert "500 سعر" in msg()[0] and "500 مل" in msg()[1]
    post(c, "/water", ml=500)
    post(c, "/day", weight=80, food_done="on")
    post(c, "/exercise", name="ضغط", amount=20)
    post(c, "/steps/auto", on="1")
    f.write_text(json.dumps({today.isoformat(): 1000}))
    assert msg() == []                                        # بعيد عن الهدف: من غير ضغط
    f.write_text(json.dumps({today.isoformat(): 6000}))
    assert msg() == ["فاضلك 1000 خطوة على هدفك"]
    assert "واحدة" in reminders.message(tmp_path)
    f.write_text(json.dumps({today.isoformat(): 7500}))
    assert reminders.message(tmp_path) == ""                  # كله متسجل

    later = " | ".join(msg(today + timedelta(4)))
    assert "4 أيام" in later and "1 من 3" in later
    assert reminders.days_word(12) == "12 يوم"
    post(c, "/logout")
    assert reminders.message(tmp_path, today + timedelta(4)) == ""


def test_drinks_and_sugar(tmp_path):
    app = create_app({"TESTING": True, "DATABASE": str(tmp_path / "t.db")})
    c = signup(app, "drinker")
    post(c, "/profile", **PLAN)
    find = lambda q: c.get("/api/foods", query_string={"q": q}).get_json()
    groups = c.get("/food").text
    for g in ("مشروبات ساخنة وشعبية (سادة)", "عصائر طبيعية (بدون سكر)", "إضافات سكر"):
        assert g in groups
    tea = find("شاي بلبن بقري")[0]
    assert tea["unit"] == "ml" and tea["sweet"] and tea["kcal"] == 25
    juice = find("عصير فراولة باللبن")[0]
    assert juice["unit"] == "ml" and juice["sweet"]
    assert not find("بيبسي عادي")[0]["sweet"]
    spoon = find("سكر أبيض (معلقة")[0]
    assert spoon["unit"] == "spoon" and spoon["kcal"] == 20

    from app.modules.nutrition.engine import db
    def logged():
        with app.app_context():
            return [dict(r) for r in db.get().execute("SELECT * FROM nf_foods_log ORDER BY id")]
    post(c, "/food", food_id=tea["id"], amount=200, sweet="sugar", spoons=2)
    rows = logged()
    assert [(r["kcal"], r["unit"], r["amount"]) for r in rows] == [(50, "ml", 200), (40, "spoon", 2)]
    assert rows[1]["carbs"] == 10
    post(c, "/food", food_id=juice["id"], amount=250, sweet="honey", spoons=1)
    assert logged()[-1]["kcal"] == 23 and "عسل" in logged()[-1]["name"]
    post(c, "/food", food_id=tea["id"], amount=200, sweet="sugar", spoons=0)
    assert len(logged()) == 5
    # قيم غلط: ولا المشروب ولا السكر يتسجلوا
    for bad in (dict(spoons=-1, sweet="sugar"), dict(spoons=99, sweet="sugar"),
                dict(spoons=1, sweet="salt"), dict(spoons="x", sweet="sugar")):
        post(c, "/food", food_id=tea["id"], amount=200, **bad)
    assert len(logged()) == 5
    pepsi = find("بيبسي عادي")[0]
    post(c, "/food", food_id=pepsi["id"], amount=330, sweet="sugar", spoons=3)
    assert len(logged()) == 6
    post(c, "/food", food_id=spoon["id"], amount=1.5)
    assert logged()[-1]["kcal"] == 30 and "معلقة صغيرة" in c.get("/food").text
    assert c.get("/backup").status_code == 200


def test_web_smart_reminder(tmp_path):
    app = create_app({"TESTING": True, "DATABASE": str(tmp_path / "t.db")})
    c = signup(app, "webuser")
    post(c, "/profile", **PLAN)
    first = c.get("/api/reminder").get_json()
    assert any("أكلك" in line for line in first["lines"])
    post(c, "/water", ml=2000)
    assert not any("المية" in line for line in c.get("/api/reminder").get_json()["lines"])
    assert "test-reminder" in c.get("/profile").text


def test_demo_seed(tmp_path):
    import subprocess
    import sys
    from pathlib import Path
    root = Path(__file__).resolve().parent.parent
    env = {**os.environ, "GLOWUP_DATA": str(tmp_path), "PYTHONDONTWRITEBYTECODE": "1"}
    for _ in range(2):                       # أول مرة وإعادة التشغيل
        subprocess.run([sys.executable, str(root / "scripts" / "seed_demo.py")], cwd=root, env=env, check=True)
    app = create_app({"TESTING": True, "DATABASE": str(tmp_path / "glowup.db")})
    assert app.test_client().get("/login").status_code == 200


def test_breads(tmp_path):
    app = create_app({"TESTING": True, "DATABASE": str(tmp_path / "t.db")})
    c = signup(app, "baker")
    post(c, "/profile", **PLAN)
    group = c.get("/api/foods", query_string={"cat": "عيش ومخبوزات"}).get_json()
    import pandas as pd
    in_table = (pd.read_csv(Path(__file__).parent.parent / "app/modules/nutrition/data/foods.csv")["الفئة"] == "عيش ومخبوزات").sum()
    assert len(group) == in_table
    assert sorted({f["unit"] for f in group}) == ["g", "piece"]
    find = lambda q: [f["name"] for f in c.get("/api/foods", query_string={"q": q}).get_json()]
    assert "خبز تورتيلا أبيض (مكسيكي)" in find("عيش تورتيلا")
    assert "عيش سن طري" in find("خبز سن")
    toast = next(f for f in group if f["name"] == "توست أبيض")
    r = post(c, "/food", food_id=toast["id"], amount=50)
    import pandas as pd
    kcal = pd.read_csv(Path(__file__).parent.parent / "app/modules/nutrition/data/foods.csv").set_index("اسم_الطعام").loc[
        "توست أبيض", "السعرات_الحرارية_لكل_100جرام"] / 2
    assert f"{kcal:.0f} سعر" in r.text


def find(c, q):
    return c.get("/api/foods?q=" + q).json[0]


def test_healthy_eating(tmp_path):
    from app.modules.nutrition.engine import nutrition
    from app.modules.nutrition.engine.fitness_calc import load_foods
    app = create_app({"TESTING": True, "DATABASE": str(tmp_path / "n.db")})
    c = signup(app, "nutri")
    post(c, "/profile", **PLAN)
    page = c.get("/food").text
    assert "أكلك الصحي النهارده" in page and "ناقصك النهارده" in page and "112" in page
    # يوم بسكويت وبيبسي: السعرات تعدي الحد الأدنى بس مش متوازن
    for q, grams in (("بيبسي عادي", 1500), ("بسكويت ماري", 600), ("شوكولاتة", 300)):
        post(c, "/food", food_id=find(c, q)["id"], amount=grams)
    post(c, "/day", weight=80, steps=5000, food_done="on")
    page = c.get("/food").text
    assert "ناقص حاجة مهمة" in page
    # يوم قليل: من غير تقييم
    post(c, "/delete/food/1")
    c2 = signup(app, "few")
    post(c2, "/profile", **PLAN)
    post(c2, "/food", food_id=find(c2, "فول مدمس")["id"], amount=100)
    post(c2, "/day", weight=80, food_done="on")
    assert "من غير تقييم" in c2.get("/food").text or "مش هقيّم" in c2.get("/food").text
    # أكلة مضافة من غير ماكروز: التقييم مش دقيق، وبالماكروز بتتحسب
    post(c2, "/food/custom", name="كشري بيتي", kcal=2000, grams=800)
    assert "مش هيبقى دقيق" in c2.get("/food").text
    c3 = signup(app, "macros")
    post(c3, "/profile", **PLAN)
    post(c3, "/food/custom", name="كشري بيتي", kcal=2000, grams=800, protein=60, carbs=300, fat=50)
    post(c3, "/day", weight=80, food_done="on")
    page = c3.get("/food").text
    assert "مش هيبقى دقيق" not in page and "البروتين 60 من 112" in page
    # ماكروز مش منطقية
    assert "راجع الأرقام" in post(c2, "/food/custom", name="غلط", kcal=100, protein=100, carbs=100, fat=100).text
    assert "اكتب البروتين" in post(c2, "/food/custom", name="ناقص", kcal=100, protein=5).text


def test_nutrition_numbers_and_suggestions():
    from app.modules.nutrition.engine import nutrition
    from app.modules.nutrition.engine.fitness_calc import load_foods
    foods = load_foods(Path(__file__).parent.parent / "app/modules/nutrition/data/foods.csv")
    assert {"sugar_g", "fiber_g"} <= set(foods.columns)
    assert foods[["sugar_g", "fiber_g", "protein_g", "carbohydrate_g", "fat_g"]].notna().all().all()
    # العسل سكر حر، واللوبيا الخضراء ألياف أقل من الكارب
    honey = foods[foods.name.str.startswith("عسل نحل")]
    assert (honey.sugar_g > 0).all()
    assert (foods.fiber_g <= foods.carbohydrate_g + 0.2).all()
    user = dict(kcal_target=1900, weight=85, goal="lose")
    t = nutrition.targets(user)
    assert t["protein_min"] == 119 and t["fiber_min"] == 27 and t["sugar_max"] == 48
    assert nutrition.targets(dict(user, goal="keep"))["protein_min"] == 85
    # البحث بالأرقام: الأقرب أول، والنتايج قريبة من السعرات، من غير حلويات
    found = nutrition.find_meals(foods, dict(kcal=500, protein=30))
    assert found["singles"] and found["combos"]
    for group in found.values():
        assert [e["score"] for e in group] == sorted(e["score"] for e in group)
        assert all(400 <= e["total"]["kcal"] <= 625 for e in group)
    assert all(e["total"]["protein"] >= 20 for e in found["combos"])
    assert len(found["combos"][0]["items"]) >= 2
    sweets = {"شوكولاتات", "حلويات", "مشروبات", "بسكويت"}
    assert not any(i["id"] and foods.loc[int(i["id"][1:]), "category"].startswith(tuple(sweets))
                   for e in found["combos"] + found["singles"] for i in e["items"])
    only = nutrition.find_meals(foods, dict(kcal=500), mode="single")
    assert only["singles"] and not only["combos"]
    # صنف مش بحبه بيختفي من كل حاجة، والمحبوب بيتقدم
    first = found["combos"][0]["items"][0]["name"]
    again = nutrition.find_meals(foods, dict(kcal=500, protein=30), disliked={first})
    assert not any(i["name"] == first for e in again["combos"] + again["singles"] for i in e["items"])
    third = found["combos"][4]["items"][0]["name"]
    boosted = nutrition.find_meals(foods, dict(kcal=500, protein=30), liked={third})
    rank = lambda res: next(n for n, e in enumerate(res["combos"]) if any(i["name"] == third for i in e["items"]))
    assert rank(boosted) < 4
    # الخطة بتقرب من السعرات وبتعدي حد البروتين الأدنى وما بتعديش الأقصى
    for goal, weight, kcal in (("lose", 85, 1900), ("keep", 70, 2300), ("lose", 55, 1200)):
        u = dict(kcal_target=kcal, weight=weight, goal=goal)
        total = nutrition.plan_totals(nutrition.plan(u, foods))
        goals = nutrition.targets(u)
        assert abs(total["kcal"] - kcal) <= 0.06 * kcal
        assert goals["protein_min"] <= total["protein"] <= goals["protein_max"]
    first, second = nutrition.plan(user, foods, variant=0), nutrition.plan(user, foods, variant=1)
    assert first != second


def test_diet_plan_unlocks_after_a_week(tmp_path):
    app = create_app({"TESTING": True, "DATABASE": str(tmp_path / "p.db")})
    c = signup(app, "planner")
    post(c, "/profile", **PLAN)
    assert "من 7" in c.get("/plan").text
    food = find(c, "فول مدمس")
    for i in range(7):
        d = (date.today() - timedelta(i)).isoformat()
        post(c, "/food", date=d, food_id=food["id"], amount=300)
        post(c, "/day", date=d, weight=80 - i * 0.1, food_done="on")
    page = c.get("/plan").text
    assert "الفطار" in page and "اقتراح تاني" in page
    assert "أكلك الصحي في آخر أيام" in c.get("/stats").text or "سجل كام يوم" in c.get("/stats").text


def test_backup_keeps_macros(tmp_path):
    import json
    app = create_app({"TESTING": True, "DATABASE": str(tmp_path / "b.db")})
    c = signup(app, "bkp")
    post(c, "/profile", **PLAN)
    post(c, "/food", food_id=find(c, "عسل نحل")["id"], amount=2)
    data = c.get("/backup").data
    assert b"sugar" in data and b"fiber" in data
    old = json.loads(data)
    for row in old["foods_log"]:
        row.pop("sugar"); row.pop("fiber")      # نسخة قديمة من غير الأعمدة دي
    old["custom_foods"] = [{k: v for k, v in r.items() if k in ("name", "kcal", "unit")}
                           for r in old["custom_foods"]]
    import io
    res = c.post("/restore", data={"csrf": token(c), "file": (io.BytesIO(json.dumps(old).encode()), "b.json"),
                                   }, content_type="multipart/form-data", follow_redirects=True)
    assert res.status_code == 200


def test_edit_saved_food_and_pick_from_group(tmp_path):
    app = create_app({"TESTING": True, "DATABASE": str(tmp_path / "e.db")})
    c = signup(app, "editor")
    post(c, "/profile", **PLAN)
    post(c, "/food/custom", name="طبقي", kcal=400)
    # القايمة بتظهر من مجموعة أكلاتي من غير بحث
    mine = c.get("/api/foods", query_string={"cat": "أكلاتي"}).json
    assert [f["name"] for f in mine] == ["طبقي"]
    fid = mine[0]["id"][1:]
    assert "اتعدلت" in post(c, f"/food/custom/{fid}/edit", kcal=450, protein=30, carbs=40, fat=15).text
    assert "اكتب البروتين" in post(c, f"/food/custom/{fid}/edit", kcal=450, protein=30).text
    assert "راجع الأرقام" in post(c, f"/food/custom/{fid}/edit", kcal=10, protein=50, carbs=50, fat=50).text
    # التسجيل بيستخدم القيم الجديدة
    post(c, "/food", food_id="c" + fid, amount=2)
    row = __import__("sqlite3").connect(str(tmp_path / "e.db")).execute(
        "SELECT kcal, protein FROM nf_foods_log ORDER BY id DESC").fetchone()
    assert row == (900, 60)
    other = signup(app, "intruder")
    post(other, "/profile", **PLAN)
    assert post(other, f"/food/custom/{fid}/edit", kcal=1).status_code == 404


def test_meal_slots_and_split_cards(tmp_path):
    app = create_app({"TESTING": True, "DATABASE": str(tmp_path / "m.db")})
    c = signup(app, "slots")
    post(c, "/profile", **PLAN)
    egg, rice = find(c, "بيض"), find(c, "أرز")
    post(c, "/food", food_id=egg["id"], amount=1, meal="breakfast")
    post(c, "/food", food_id=rice["id"], amount=150, meal="lunch")
    page = c.get("/food").text
    for name in ("الفطار", "الغدا", "العشا", "سناك"):
        assert name in page
    import re
    slot = lambda key: re.search(rf'id="slot-{key}".*?</section>', page, re.S).group(0)
    assert egg["name"] in slot("breakfast") and egg["name"] not in slot("lunch")
    assert rice["name"] in slot("lunch")
    # وجبة غلط بتتخمن من الساعة بدل ما تضيع
    post(c, "/food", food_id=egg["id"], amount=1, meal="bogus")
    assert egg["name"] in c.get("/food").text
    # المحفوظات مقفولة من الأول
    assert '<details class="panel saved" id="saved">' in page and 'id="saved" open' not in page
    # الوزن والخطوات كل واحد لوحده من غير ما يمسح التاني
    post(c, "/day/weight", weight=81.5)
    post(c, "/day/steps", steps=4321)
    post(c, "/day/weight", weight=80.5)
    today = c.get("/").text
    assert "80.5" in today and "4321" in today
    post(c, "/day/done", done=1)
    assert post(c, "/day/weight", weight=900).status_code == 200
    assert "80.5" in c.get("/").text
    # الوجبة المحفوظة بتتسجل في الوجبة المطلوبة
    ids = [m.group(1) for m in re.finditer(r'name="item" value="(\d+)"', c.get("/food").text)]
    post(c, "/meal/save", name="فطاري", item=ids)
    meal_id = re.search(r"/meal/add/(\d+)", c.get("/food").text).group(1)
    post(c, f"/meal/add/{meal_id}", meal="dinner")
    page = c.get("/food").text
    assert egg["name"] in re.search(r'id="slot-dinner".*?</section>', page, re.S).group(0)
    # نسخة احتياطية بتحافظ على الوجبة
    import json
    data = json.loads(c.get("/backup").data)
    assert {r["meal"] for r in data["foods_log"]} >= {"breakfast", "lunch", "dinner"}


def test_nav_and_settings(tmp_path):
    app = create_app({"TESTING": True, "DATABASE": str(tmp_path / "n2.db")})
    c = signup(app, "navuser")
    post(c, "/profile", **PLAN)
    page = c.get("/settings").text
    for link in ("/profile", "/data", "/plan", "/logout"):
        assert link in page
    nav = c.get("/").text.split('<nav class="subnav"')[1].split("</nav>")[0]
    assert all(t in nav for t in ("يومي", "الأكل", "الإحصائيات", "الإعدادات"))
    assert "/logout" not in nav and "خطتي" not in nav
    assert 'aria-current="page"' in c.get("/profile").text.split('<nav class="subnav"')[1].split("</nav>")[0]


def test_find_route_logging_and_dislike(tmp_path):
    import re
    app = create_app({"TESTING": True, "DATABASE": str(tmp_path / "f.db")})
    c = signup(app, "finder")
    post(c, "/profile", **PLAN)
    page = c.get("/find?kcal=500&protein=30&meal=lunch").text
    assert "وجبات مركبة" in page and "أصناف مفردة" in page and 'value="lunch" selected' in page
    assert "بين 50 و2500" in c.get("/find?kcal=5").text and "لازم يكون رقم" in c.get("/find?kcal=nan").text
    assert 'class="res-title">وجبات مركبة' not in c.get("/find?kcal=500&mode=single").text
    # التسجيل في الوجبة المطلوبة
    block = re.search(r'<article.*?</article>', page, re.S).group(0)
    items = re.findall(r'name="item" value="([^"]+)"', block)
    assert items
    res = post(c, "/find/log", item=items, meal="dinner")
    food = c.get("/food").text
    assert "اتضاف" in res.text and re.search(r'id="slot-dinner".*?</section>', food, re.S).group(0).count('<li class="logged">') == len(items)
    assert "اختار وجبة" in post(c, "/find/log", item=["f99999:100"]).text
    assert "اختار وجبة" in post(c, "/find/log", item=["f1:-5"]).text
    # مش بحبه: بيختفي من النتايج
    name = re.search(r'name="name" value="([^"]+)"', block).group(1)
    assert post(c, "/pref", name=name, pref="dislike", next="/nutrition/find?kcal=500&protein=30").status_code == 200
    names = lambda: re.findall(r"<li><span>([^<]+)<small>", c.get("/find?kcal=500&protein=30").text)
    assert name not in names()
    assert name in c.get("/prefs").text
    post(c, "/pref", name=name, pref="none")
    assert name in names() and name not in c.get("/prefs").text
    # مفيش خروج لموقع تاني، ولا قيمة غلط
    assert post(c, "/pref", name="x", pref="dislike", next="//evil.com").request.path == "/nutrition/prefs"
    assert c.post("/pref", data={"name": "x", "pref": "bad", "csrf": token(c)}).status_code == 400


def test_dislike_in_plan_and_backup(tmp_path):
    import json, re
    app = create_app({"TESTING": True, "DATABASE": str(tmp_path / "pl.db")})
    c = signup(app, "planner2")
    post(c, "/profile", **PLAN)
    food = find(c, "فول مدمس")
    for i in range(7):
        d = (date.today() - timedelta(i)).isoformat()
        post(c, "/food", date=d, food_id=food["id"], amount=300)
        post(c, "/day", date=d, weight=80 - i * 0.1, food_done="on")
    page = c.get("/plan").text
    first = re.search(r'<li><span>([^:]+):', page).group(1)
    post(c, "/pref", name=first, pref="dislike", next="/plan")
    assert first not in c.get("/plan").text.split("<ul>", 1)[1]
    keep = re.search(r'<li><span>([^:]+):', c.get("/plan").text).group(1)
    post(c, "/pref", name=keep, pref="like", next="/plan")
    for v in (1, 2, 3):
        assert keep in c.get(f"/plan?v={v}").text      # المحبوب متثبت
    data = c.get("/backup").data
    saved = json.loads(data)["food_prefs"]
    assert {"name": first, "pref": "dislike"} in saved
    # نسخة قديمة من غير food_prefs بتتسترجع عادي
    old = json.loads(data)
    del old["food_prefs"]
    import io
    res = c.post("/restore", data={"csrf": token(c), "confirm": "on", "file": (io.BytesIO(json.dumps(old).encode()), "o.json")},
                 content_type="multipart/form-data", follow_redirects=True)
    assert "رجعت بياناتك" in res.text


def test_search_understands_variants(tmp_path):
    app = create_app({"TESTING": True, "DATABASE": str(tmp_path / "t.db")})
    c = signup(app, "seeker")
    post(c, "/profile", **PLAN)
    names = lambda url: [f["name"] for f in c.get(url).json]
    assert names("/api/foods?q=عصير مانجا")[0] == "عصير مانجو طبيعي"
    assert all("مانجو" in n for n in names("/api/foods?q=عصير مانجا"))
    assert names("/api/foods?q=لحمه")[0].startswith("لحم")
    assert any("دجاج" in n for n in names("/api/foods?q=فراخ"))
    assert any(n.startswith("بطاطس") for n in names("/api/foods?q=بطاطا"))
    assert any("أرز" in n for n in names("/api/foods?q=رز"))
    assert names("/api/foods?q=عصي")[0].startswith("عصير")
    assert any("جمبري" in n for n in names("/api/foods?q=جمبرى مشوى"))
    assert names("/api/foods?q=لحمه ورز")


def test_search_categories_filter(tmp_path):
    app = create_app({"TESTING": True, "DATABASE": str(tmp_path / "t.db")})
    c = signup(app, "filterer")
    post(c, "/profile", **PLAN)
    both = c.get("/api/foods?cat=فواكه&cat=بيض").json
    assert {f["category"] for f in both} == {"فواكه", "بيض"}
    only = c.get("/api/foods?q=مشوي&cat=أسماك ومأكولات بحرية").json
    assert only and {f["category"] for f in only} == {"أسماك ومأكولات بحرية"}
    assert c.get("/api/foods?q=").json == []


def test_day_start_and_manual(tmp_path):
    from datetime import date, datetime, timedelta
    app = create_app({"TESTING": True, "DATABASE": str(tmp_path / "t.db")})
    c = signup(app, "owl")
    post(c, "/profile", **PLAN)
    real = date.today()
    shifted = (datetime.now() - timedelta(hours=11)).date()
    post(c, "/settings/day", day_start=11)
    assert f"<bdi>{shifted}</bdi>" in c.get("/").text
    post(c, "/settings/day", day_start=-1)
    assert f"<bdi>{real}</bdi>" in c.get("/").text and "ابدأ يوم جديد" not in c.get("/").text
    with app.app_context():
        from app.modules.nutrition.engine import db as database
        database.get().execute("UPDATE nf_users SET day_current=?", ((real - timedelta(1)).isoformat(),))
        database.get().commit()
    page = c.get("/").text
    assert f"<bdi>{real - timedelta(1)}</bdi>" in page and "ابدأ يوم جديد" in page
    post(c, "/day/new")
    assert f"<bdi>{real}</bdi>" in c.get("/").text
    post(c, "/settings/day", day_start=0)
    assert f"<bdi>{real}</bdi>" in c.get("/").text


def test_workout_section(tmp_path):
    app = create_app({"TESTING": True, "DATABASE": str(tmp_path / "t.db")})
    c = signup(app, "lifter")
    post(c, "/profile", **PLAN)
    base = c.get("/workout")
    assert base.status_code == 200 and "جيم" in base.text and "رياضة" in base.text
    # الأقسام والتصنيفات
    gym = c.get("/api/exercises?mode=gym").json
    names = {g["name"] for g in gym["groups"]}
    assert {"صدر", "ظهر", "كتف", "باي", "تراي", "رجل"} <= names
    sport = c.get("/api/exercises?mode=sport").json["items"]
    assert any("كورة قدم" == f["name"] for f in sport) and all(f["category"] == "رياضة" or "بره" in f["places"] for f in sport)
    home = c.get("/api/exercises?mode=home").json["items"]
    assert any(f["name"] == "ضغط عادي" for f in home) and not any("جيم" == f["places"][0] and len(f["places"]) == 1 for f in home)
    chest = c.get("/api/exercises?mode=gym&group=صدر").json["items"]
    assert chest and all(f["group"] == "صدر" for f in chest)
    # بحث ذكي
    assert any("بنك مستوي" in f["name"] for f in c.get("/api/exercises?mode=all&q=بنش").json["items"])
    assert c.get("/api/exercises?mode=all&q=سكوات").json["items"][0]["name"].startswith(("اسكوات", "سكوات", "كوساك"))
    assert c.get("/api/exercises?mode=gym&q=ظهر&group=ظهر").json["items"]
    assert c.get("/api/exercises?name=ضغط عادي").json[0]["kind"] == "reps"
    # تسجيل بالمجموعات: (MET-1) × الوزن × الوقت
    page = post(c, "/workout/log", name="بنك مستوي بالبار", sets=4, reps=10, load=60).text
    assert "اتسجل بنك مستوي بالبار" in page and "4 × 10 بوزن 60 كجم" in page
    row = c.get("/api/exercise/last?name=بنك مستوي بالبار").json
    assert row["last"][0]["sets"] == 4 and row["best_load"] == 60
    # الشدة العالية بتزود الحرق، والتمرين بالدقايق
    post(c, "/workout/log", name="عجلة ثابتة", minutes=30)
    post(c, "/workout/log", name="عجلة ثابتة", minutes=30, intensity="high")
    with app.app_context():
        rows = db.get().execute("SELECT * FROM nf_exercise_log ORDER BY id").fetchall()
    assert rows[1]["kcal"] < rows[2]["kcal"] and abs(rows[1]["kcal"] - 5.8 * 80 * 0.5) < 60
    assert rows[0]["minutes"] == 4 * (10 * 3 + 60) / 60
    # قيم غلط
    assert "اختار تمرين" in post(c, "/workout/log", name="تمرين وهمي", sets=3, reps=10).text
    assert "القيمة لازم" in post(c, "/workout/log", name="ضغط عادي", sets=0, reps=10).text


def test_training_day_raises_food_targets(tmp_path):
    app = create_app({"TESTING": True, "DATABASE": str(tmp_path / "t.db")})
    c = signup(app, "athlete")
    post(c, "/profile", **PLAN)
    with app.app_context():
        user = db.get().execute("SELECT * FROM nf_users").fetchone()
    assert nutrition.training(user, 10, 5, 0) is None
    cardio = nutrition.training(user, 400, 45, 0)
    lifting = nutrition.training(user, 400, 45, 12)
    assert cardio["kcal"] == 200 and not cardio["strength"] and cardio["carb_boost"]      # تخسيس: نص الحرق
    assert lifting["protein"] > 0 and nutrition.targets(nutrition.for_day(user, lifting))["protein_min"] \
        > nutrition.targets(user)["protein_min"]
    assert nutrition.targets(nutrition.for_day(user, cardio))["kcal"] == user["kcal_target"] + 200
    keep = dict(user, goal="keep"); gain = dict(user, goal="gain")
    assert nutrition.training(keep, 400, 45, 0)["kcal"] == 300 and nutrition.training(gain, 400, 45, 0)["kcal"] == 400
    # الصفحة بتعرض الهدف المعدل
    before = c.get("/food").text
    assert "يوم تمرين" not in before
    for _ in range(3):
        post(c, "/workout/log", name="جري في الخارج", minutes=40, intensity="high")
    page = c.get("/food").text
    assert "يوم تمرين" in page and "الأساسي" in page


def test_routines(tmp_path):
    app = create_app({"TESTING": True, "DATABASE": str(tmp_path / "t.db")})
    a, b = signup(app, "owner1"), signup(app, "other1")
    for c in (a, b):
        post(c, "/profile", **PLAN)
    post(a, "/workout/log", name="اسكوات خلفي بالبار", sets=4, reps=6, load=80)
    post(a, "/workout/log", name="فرد رجلين على المكنة", sets=3, reps=12, load=40)
    assert "سجل تمارين الأول" in post(b, "/workout/routine/save-day", name="فاضي").text
    assert "اتحفظ روتين يوم الرجل" in post(a, "/workout/routine/save-day", name="يوم الرجل").text
    assert "يوم الرجل" in a.get("/workout").text
    page = a.get("/workout/routine/1").text
    assert "اسكوات خلفي بالبار" in page and 'value="80"' in page
    assert b.get("/workout/routine/1").status_code == 404
    # تسجيل الروتين بدوسة واحدة (يوم جديد: يتسجل تاني النهارده)
    out = post(a, "/workout/routine/1/log").text
    assert "اتسجل روتين يوم الرجل: 2 تمرين" in out
    with app.app_context():
        assert db.get().execute("SELECT COUNT(*) FROM nf_exercise_log").fetchone()[0] == 4
    # تعديل تمرين في الروتين، وإضافة جديد
    post(a, "/workout/routine/1/item/1", sets=5, reps=5, load=90)
    assert 'value="90"' in a.get("/workout/routine/1").text
    post(a, "/workout/routine/add", name="هيب ثرست (Hip Thrust)", sets=3, reps=10, load=60, routine=1)
    assert "هيب ثرست" in a.get("/workout/routine/1").text
    post(a, "/workout/routine/add", name="جري في الخارج", minutes=20, routine="new", new_name="كارديو الصبح")
    assert "كارديو الصبح" in a.get("/workout").text
    # النسخة الاحتياطية بترجع كل حاجة
    saved = a.get("/backup").get_json()
    assert len(saved["routines"]) == 2 and all(r["kcal"] is not None for r in saved["exercise_log"])
    fresh = signup(app, "restored1")
    with fresh.session_transaction() as sess:
        csrf = sess["csrf"]
    done = fresh.post("/restore", follow_redirects=True, content_type="multipart/form-data",
                      data={"csrf": csrf, "confirm": "on",
                            "file": (__import__("io").BytesIO(__import__("json").dumps(saved).encode()), "b.json")})
    assert "رجعت بياناتك" in done.text
    again = fresh.get("/backup").get_json()
    assert again["routines"] == saved["routines"] and again["exercise_log"] == saved["exercise_log"]
    post(a, "/workout/routine/1/item/1", remove=1)
    assert post(b, "/workout/routine/1/delete").status_code == 404
    assert "اتمسح" in post(a, "/workout/routine/1/delete").text


def test_edit_logged_food(tmp_path):
    app = create_app({"TESTING": True, "DATABASE": str(tmp_path / "t.db")})
    c, other = signup(app, "editor"), signup(app, "stranger")
    post(c, "/profile", **PLAN)
    post(other, "/profile", **PLAN)
    bread = next(b for b in c.get("/api/foods?q=عيش بلدي").json if b["unit"] == "piece")
    post(c, "/food", food_id=bread["id"], amount=1, meal="breakfast")
    with app.app_context():
        con = db.get()
        row = con.execute("SELECT * FROM nf_foods_log ORDER BY id DESC LIMIT 1").fetchone()
    # كمية جديدة: كل القيم بتتضرب في نفس النسبة، والوجبة بتتغير
    assert "اتعدل" in post(c, f"/food/{row['id']}/edit", amount=2, meal="dinner").text
    assert post(other, f"/food/{row['id']}/edit", amount=5).status_code == 404
    assert "القيمة لازم" in post(c, f"/food/{row['id']}/edit", amount=99).text
    with app.app_context():
        new = db.get().execute("SELECT * FROM nf_foods_log WHERE id=?", (row["id"],)).fetchone()
    assert new["amount"] == 2 and new["meal"] == "dinner"
    assert abs(new["kcal"] - 2 * row["kcal"]) < 1e-6 and abs(new["carbs"] - 2 * row["carbs"]) < 1e-6
    page = c.get("/food").text
    assert re.search(r'id="slot-dinner".*?</section>', page, re.S).group(0).count('<li class="logged">') == 1
