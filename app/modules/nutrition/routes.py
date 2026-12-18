"""Nutrition & Fitness routes: the glowup_v18 Flask app as a GlowUp blueprint.

Kept from the original: every page, calculation, validation rule and message. Changed for the
platform: authentication and CSRF come from the core, tables carry the nf_ prefix, the fitness
profile (nf_users) is created from the shared GlowUp profile, and key actions are written to the
activity feed.
"""
import json
import math
from datetime import datetime, date, timedelta
from functools import wraps
from pathlib import Path

import pandas as pd
from flask import (Blueprint, Response, abort, current_app, flash, g, jsonify, redirect,
                   render_template, request, session, url_for)

from ...core import models as core
from ...core.registry import after_setup, guard
from .engine import backup, db, exercises, insights, ml, nutrition, phone, reminders, search, stats
from .engine.fitness_calc import MET, REP_EXERCISES, bmr, exercise_kcal, load_foods, reps_kcal

DATA_FILES = Path(__file__).resolve().parent / "data"
MINE = "أكلاتي"
SLOTS = (("breakfast", "الفطار", "mug"), ("lunch", "الغدا", "bowl"),
         ("dinner", "العشا", "pot"), ("snack", "سناك", "apple"))
SLOT_KEYS = tuple(k for k, _, _ in SLOTS)
ICONS = {"مشروبات ساخنة": "mug", "عصائر": "juice", "إضافات": "spoon", "مشروبات": "cup", "أكلات مصرية": "pot",
         "أرز": "bowl", "مكسرات": "bean", "مكونات": "spoon", "صوصات": "spoon", "مربات": "spoon", "زيوت": "drop",
         "آيس كريم": "cup", "معلبات": "pot", "مكملات": "dumbbell", "أغذية أطفال": "bottle", "شوكولاتات": "chocolate", "بسكويت": "cookie", "شيبسي": "chips",
         "حبوب": "bowl", "بقوليات": "bean", "لحوم": "meat", "أسماك": "fish",
         "خضار ومحاشي": "pot", "ساندوتشات": "sandwich", "حلويات": "cake", "خضروات": "carrot",
         "فواكه": "apple", "جبن": "cheese", "بيض": "egg", "عيش": "bread", MINE: "bookmark"}
# المجاميع اللي ينفع يتضاف عليها تحلية، وأنواع التحلية (بالمعلقة الصغيرة)
SWEETENABLE = ("مشروبات ساخنة", "عصائر")
SWEETENERS = {"sugar": ("سكر", "سكر أبيض (معلقة صغيرة)"),
              "honey": ("عسل نحل", "عسل نحل طبيعي (معلقة صغيرة)")}
GOALS = {"lose": ("تخسيس", -400), "keep": ("تثبيت", 0), "gain": ("زيادة", 300)}
MIN_KCAL = {"male": 1500, "female": 1200}


def number(name, low, high, cast=float):
    """رقم من الفورم داخل حدود، وإلا ValueError برسالة."""
    try:
        v = cast(request.form[name])
    except (KeyError, ValueError):
        raise ValueError("اكتب رقم صحيح")
    if not math.isfinite(v) or not low <= v <= high:
        raise ValueError(f"القيمة لازم تكون بين {low} و {high}")
    return v


MANUAL = -1


def current_day(user):
    """اليوم الحالي عند المستخدم: بالساعة اللي اختارها يبدأ منها اليوم، أو باليد."""
    start = user["day_start"] if user and user["day_start"] is not None else 0
    if start == MANUAL:
        try:
            return min(date.fromisoformat(user["day_current"]), date.today())
        except (TypeError, ValueError):
            return date.today()
    return (datetime.now() - timedelta(hours=start)).date()


def parse_date(text):
    now = current_day(g.nfu)
    try:
        d = date.fromisoformat(text or "")
    except ValueError:
        return now
    return max(min(d, now), now - timedelta(365))



def ensure_profile(uid):
    """The fitness profile row; created from the shared GlowUp profile the first time."""
    con = db.get()
    row = con.execute("SELECT * FROM nf_users WHERE id=?", (uid,)).fetchone()
    if row is None:
        p = core.profile(uid)
        weight = p.get("weight_kg")
        con.execute("INSERT INTO nf_users(id, age, sex, height_cm, weight) VALUES(?,?,?,?,?)",
                    (uid, p.get("age") if (p.get("age") or 0) >= 18 else None, p.get("gender"),
                     p.get("height_cm"), weight))
        con.commit()
        row = con.execute("SELECT * FROM nf_users WHERE id=?", (uid,)).fetchone()
    return row


def is_setup_done(uid):
    row = db.get().execute("SELECT kcal_target FROM nf_users WHERE id=?", (uid,)).fetchone()
    return bool(row and row["kcal_target"])


def create_blueprint():
    app = Blueprint("nutrition", __name__)

    foods = load_foods(DATA_FILES / "foods.csv")
    library = exercises.Library(DATA_FILES / "exercises.csv")
    food_entries = [(i, search.prepare(r["name"], r["category"])) for i, r in foods.iterrows()]
    categories = [(c, next((v for k, v in ICONS.items() if c.startswith(k)), "bowl"),
                   int((foods.category == c).sum()))
                  for c in [MINE, *foods.category.unique()]]
    model = ml.load()
    sweeteners = {key: {"label": label, "kcal": float(foods[foods.name == name].energy_kcal.iloc[0])}
                  for key, (label, name) in SWEETENERS.items()}

    def set_active(value):
        """التنبيه بيتحسب لصاحب الحساب المفتوح على الموبايل."""
        f = Path(current_app.config["STEPS_FILE"]).with_name("active_user")
        if not f.exists() or f.read_text() != value:
            f.write_text(value)

    def clear_active():
        if current_app.config["ANDROID"]:
            set_active("")

    from ...core.registry import logout_hooks
    if not any(getattr(h, "__name__", "") == "clear_active" for h in logout_hooks):
        logout_hooks.append(clear_active)

    @app.before_request
    def prepare():
        blocked = guard("nutrition")
        if blocked is not None:
            return blocked
        g.nfu = ensure_profile(g.user["id"])
        g.phone_steps = None
        if current_app.config["ANDROID"] and request.endpoint != "static":
            phone.sync(db.get(), g.nfu, Path(current_app.config["STEPS_FILE"]))
            set_active(str(g.nfu["id"]))
            g.nfu = ensure_profile(g.user["id"])
            # الخدمة تشتغل لو أي حساب على الموبايل مفعل العد
            g.phone_steps = bool(db.get().execute(
                "SELECT 1 FROM nf_users WHERE phone_steps_since IS NOT NULL").fetchone())
            session.permanent = True     # يفضل داخل بعد قفل التطبيق
        return None

    def login_required(view):
        """Login, section and setup checks happen in prepare() (core guard); kept for readability."""
        @wraps(view)
        def wrapped(*a, **kw):
            return view(*a, **kw)
        return wrapped

    def log(text, icon, endpoint=".today", **kw):
        core.record(g.user["id"], "nutrition", text, icon, url_for(endpoint, **kw))

    @app.route("/profile", methods=["GET", "POST"])
    @login_required
    def profile():
        if request.method == "POST":
            try:
                f = request.form
                sex, goal = f.get("sex"), f.get("goal")
                if sex not in MIN_KCAL or goal not in GOALS:
                    raise ValueError("اختار النوع والهدف")
                age = number("age", 18, 90, int)
                height = number("height_cm", 130, 220)
                weight = number("weight", 35, 250)
                if goal == "lose" and weight / (height / 100) ** 2 < 18.5:
                    raise ValueError("وزنك أقل من الطبيعي، فخطة التخسيس مش متاحة. استشير دكتور")
                if f.get("kcal_target", "").strip():
                    kcal = number("kcal_target", MIN_KCAL[sex], 6000, int)
                else:
                    need = bmr(weight, height, age, sex) * 1.2
                    kcal = max(round(need + GOALS[goal][1]), MIN_KCAL[sex])
                goal_weight = goal_start = None
                if goal != "keep" and f.get("goal_weight", "").strip():
                    goal_weight = number("goal_weight", 35, 250)
                    if goal_weight / (height / 100) ** 2 < 18.5:
                        low = math.ceil(18.5 * (height / 100) ** 2)
                        raise ValueError(f"الوزن المستهدف أقل من الطبيعي لطولك. أقل هدف مناسب {low} كجم")
                    same = g.nfu["goal_weight"] == goal_weight and g.nfu["goal"] == goal
                    if not same and (goal_weight >= weight if goal == "lose" else goal_weight <= weight):
                        raise ValueError("الوزن المستهدف لازم يكون "
                                         + ("أقل" if goal == "lose" else "أعلى") + " من وزنك الحالي")
                    goal_start = g.nfu["goal_start"] if same else weight
                reminder = f.get("reminder", "") or "21:00"
                values = (age, sex, height, weight, goal, kcal,
                          number("water_target", 500, 6000, int),
                          number("steps_target", 1000, 40000, int),
                          number("workout_days", 0, 7, int), reminder[:5], goal_weight, goal_start,
                          g.nfu["id"])
            except ValueError as e:
                flash(str(e))
            else:
                db.get().execute(
                    "UPDATE nf_users SET age=?,sex=?,height_cm=?,weight=?,goal=?,kcal_target=?,"
                    "water_target=?,steps_target=?,workout_days=?,reminder=?,goal_weight=?,"
                    "goal_start=? WHERE id=?", values)
                db.get().commit()
                first = not g.nfu["kcal_target"]
                core.update_profile(g.user["id"], age=age, gender=sex, height_cm=height, weight_kg=weight)
                log("حدّثت خطة الأكل والتمرين" if not first else f"بدأت خطة {GOALS[goal][0]}: {kcal} سعر في اليوم",
                    "target", ".profile")
                flash("اتحفظت الخطة")
                if first:
                    return after_setup("nutrition", "nutrition.today")
                return redirect(url_for(".today"))
        return render_template("modules/nutrition/profile.html", goals=GOALS, shared=core.profile(g.user["id"]))

    def back(d, page="today"):
        return redirect(url_for("." + page, date=d.isoformat()))

    def finished_days():
        """السجل لحد آخر يوم خلص: النهارده يدخل بس لو المستخدم قفل تسجيل أكله."""
        h = stats.history(g.nfu)
        if not h.empty and pd.isna(h.food.iloc[-1]):
            h = h.iloc[:-1]
        return h

    def forecast(h):
        """التوقع الحالي، ويتحفظ عشان نقارنه بالحقيقة بعدين."""
        if h.empty:
            return None
        p = ml.predict(model, h, g.nfu["age"], g.nfu["height_cm"],
                       int(g.nfu["sex"] == "male"))
        insights.record_prediction(h, g.nfu, p)
        return p

    def food_prefs():
        """(بحبه، مش بحبه): اللي دوست عليه، والأكل اللي بتسجله كتير بيتحسب بحبه."""
        con = db.get()
        rows = con.execute("SELECT name, pref FROM nf_food_prefs WHERE user_id=?", (g.nfu["id"],)).fetchall()
        disliked = {r["name"] for r in rows if r["pref"] == "dislike"}
        liked = {r["name"] for r in rows if r["pref"] == "like"}
        liked |= {r["name"] for r in con.execute(
            "SELECT name FROM nf_foods_log WHERE user_id=? GROUP BY name HAVING COUNT(*)>=2", (g.nfu["id"],))}
        return liked - disliked, disliked

    def explicit_likes():
        return {r["name"] for r in db.get().execute(
            "SELECT name FROM nf_food_prefs WHERE user_id=? AND pref='like'", (g.nfu["id"],))}

    def saved_meal_macros():
        rows = db.get().execute(
            "SELECT m.id, m.name, SUM(i.kcal) kcal, SUM(i.protein) protein, SUM(i.carbs) carbs,"
            " SUM(i.fat) fat FROM nf_meals m JOIN nf_meal_items i ON i.meal_id=m.id WHERE m.user_id=?"
            " GROUP BY m.id HAVING COUNT(i.protein)=COUNT(*) AND COUNT(i.carbs)=COUNT(*)"
            " AND COUNT(i.fat)=COUNT(*)", (g.nfu["id"],))
        return [dict(r) for r in rows]

    def day_workout(d, rows=None):
        """تمارين اليوم بسعراتها، وتعديل هدف الأكل بسببها."""
        con = db.get()
        if rows is None:
            rows = con.execute("SELECT * FROM nf_exercise_log WHERE user_id=? AND date=? ORDER BY id",
                               (g.nfu["id"], d.isoformat())).fetchall()
        day = con.execute("SELECT weight FROM nf_days WHERE user_id=? AND date=?",
                          (g.nfu["id"], d.isoformat())).fetchone()
        weight = (day and day["weight"]) or g.nfu["weight"]
        items, kcal, minutes, sets = [], 0.0, 0.0, 0
        for r in rows:
            if r["kcal"] is not None:
                k, m = r["kcal"], r["minutes"] or 0
                sets += r["sets"] or 0
                if r["sets"]:
                    label = f"{r['sets']} × {r['reps']}" + (f" بوزن {r['load']:g} كجم" if r["load"] else "")
                else:
                    label = f"{m:g} دقيقة"
                if r["intensity"] == "high":
                    label += "، شدة عالية"
            elif r["unit"] == "rep":
                k = reps_kcal(r["name"], r["amount"], weight)
                m = r["amount"] * REP_EXERCISES[r["name"]][1] / 60
                label = f"{r['amount']:g} عدّة"
            else:
                k, m = exercise_kcal(r["name"], r["amount"], weight), r["amount"]
                label = f"{r['amount']:g} دقيقة"
            kcal, minutes = kcal + k, minutes + m
            items.append(dict(r, kcal=k, minutes=m, label=label))
        train = nutrition.training(g.nfu, kcal, minutes, sets)
        return dict(items=items, kcal=kcal, minutes=minutes, sets=sets, train=train)

    def day_nutrition(d, day, food, totals, du):
        """أهداف التغذية، وتقييم اليوم لو اتقفل، أو الناقص لو لسه."""
        done = bool(day and day["food_done"])
        info = dict(goal=nutrition.targets(du), done=done, verdict=None,
                    left=nutrition.remaining(du, totals), levels=nutrition.LEVELS)
        if done:
            info["verdict"] = nutrition.verdict(du, totals, MIN_KCAL[g.nfu["sex"]])
        return info

    def day_core(d):
        """اللي صفحة يومي وصفحة الأكل بيشتركوا فيه."""
        con = db.get()
        key = (g.nfu["id"], d.isoformat())
        day = con.execute("SELECT * FROM nf_days WHERE user_id=? AND date=?", key).fetchone()
        food = con.execute("SELECT * FROM nf_foods_log WHERE user_id=? AND date=? ORDER BY id", key).fetchall()
        work = day_workout(d)
        du = nutrition.for_day(g.nfu, work["train"])
        low, high = stats.kcal_range(du["kcal_target"])
        eaten = sum(r["kcal"] or 0 for r in food)
        slots = []
        for slot, name, icon_name in SLOTS:
            rows = [r for r in food if r["meal"] == slot]
            slots.append(dict(key=slot, name=name, icon=icon_name, rows=rows,
                              kcal=round(sum(r["kcal"] or 0 for r in rows))))
        return dict(d=d, prev=d - timedelta(1), next=d + timedelta(1), is_today=d == current_day(g.nfu),
                    new_day_ready=g.nfu["day_start"] == MANUAL and current_day(g.nfu) < date.today(),
                    day=day, food=food, totals=nutrition.totals(food), kcal_low=low, kcal_high=high,
                    status=stats.kcal_status(eaten, du["kcal_target"]), slots=slots, work=work, du=du,
                    target=du["kcal_target"], base_target=g.nfu["kcal_target"],
                    other=[r for r in food if r["meal"] not in SLOT_KEYS])

    @app.route("/")
    @login_required
    def today():
        d = parse_date(request.args.get("date"))
        ctx = day_core(d)
        con, key = db.get(), (g.nfu["id"], d.isoformat())
        rows = lambda t: con.execute(
            f"SELECT * FROM nf_{t} WHERE user_id=? AND date=? ORDER BY id", key).fetchall()
        day, water = ctx["day"], rows("water_log")
        weight = (day and day["weight"]) or g.nfu["weight"]
        h = stats.history(g.nfu, d)
        forecast(finished_days())
        last_weight = con.execute(
            "SELECT weight, date FROM nf_days WHERE user_id=? AND weight IS NOT NULL AND date<? "
            "ORDER BY date DESC LIMIT 1", (g.nfu["id"], d.isoformat())).fetchone()
        nutri = day_nutrition(d, day, ctx["food"], ctx["totals"], ctx["du"])
        score = None
        if not h.empty:
            score = dict(streak=stats.streak(h), badges=stats.badges(h, g.nfu))
        return render_template("modules/nutrition/today.html", **ctx, nutri=nutri, score=score, water=water, last_weight=last_weight,
            water_total=sum(r["ml"] for r in water),
            burn=h.burn.iloc[-1] if not h.empty else None)

    @app.get("/food")
    @login_required
    def food_page():
        d = parse_date(request.args.get("date"))
        ctx = day_core(d)
        con = db.get()
        recent = con.execute(
            "SELECT * FROM nf_foods_log WHERE id IN (SELECT MAX(id) FROM nf_foods_log WHERE user_id=?"
            " GROUP BY name, amount, unit) ORDER BY id DESC LIMIT 6", (g.nfu["id"],)).fetchall()
        mine = con.execute("SELECT * FROM nf_custom_foods WHERE user_id=? ORDER BY name",
                           (g.nfu["id"],)).fetchall()
        meals = con.execute(
            "SELECT m.id, m.name, COUNT(i.id) n, SUM(i.kcal) kcal FROM nf_meals m"
            " JOIN nf_meal_items i ON i.meal_id=m.id WHERE m.user_id=? GROUP BY m.id ORDER BY m.name",
            (g.nfu["id"],)).fetchall()
        partial = any(r["protein"] is None or r["fat"] is None or r["carbs"] is None
                      for r in ctx["food"])
        return render_template("modules/nutrition/food.html", **ctx, nutri=day_nutrition(d, ctx["day"], ctx["food"], ctx["totals"], ctx["du"]),
            sweeteners=sweeteners, meals=meals, categories=categories, recent=recent, mine=mine,
            partial=partial)

    @app.get("/settings")
    @login_required
    def settings():
        return render_template("modules/nutrition/settings.html", start=g.nfu["day_start"], current=current_day(g.nfu))

    @app.post("/settings/day")
    @login_required
    def day_settings():
        try:
            start = int(request.form.get("day_start", 0))
        except ValueError:
            start = 0
        if start != MANUAL and not 0 <= start <= 11:
            start = 0
        con = db.get()
        con.execute("UPDATE nf_users SET day_start=?, day_current=? WHERE id=?", (
            start, date.today().isoformat() if start == MANUAL else None, g.nfu["id"]))
        con.commit()
        flash("اتحفظ ميعاد اليوم الجديد")
        return redirect(url_for(".settings"))

    @app.post("/day/new")
    @login_required
    def new_day():
        """في الوضع اليدوي: ابدأ اليوم الجديد دلوقتي."""
        if g.nfu["day_start"] == MANUAL:
            con = db.get()
            con.execute("UPDATE nf_users SET day_current=? WHERE id=?", (date.today().isoformat(), g.nfu["id"]))
            con.commit()
            flash("بدأ يوم جديد")
        return redirect(url_for(".today"))

    @app.get("/api/foods")
    @login_required
    def api_foods():
        text = request.args.get("q", "").strip()
        chosen = [c for c in request.args.getlist("cat") if c]
        if not search.tokens(text) and not chosen:
            return jsonify([])
        take_mine = not chosen or MINE in chosen
        table = [c for c in chosen if c != MINE]
        result = []
        if take_mine:
            rows = list(db.get().execute("SELECT * FROM nf_custom_foods WHERE user_id=? ORDER BY name",
                                         (g.nfu["id"],)))
            if search.tokens(text):
                order = search.rank(text, [(r["id"], search.prepare(r["name"])) for r in rows])
                by_id = {r["id"]: r for r in rows}
                rows = [by_id[i] for i in order]
            result = [dict(id=f"c{r['id']}", name=r["name"], kcal=r["kcal"], unit=r["unit"],
                           mine=True, category=MINE) for r in rows]
        if not chosen or table:
            allowed = [(i, e) for i, e in food_entries if not table or foods.category[i] in table]
            if search.tokens(text):
                order = search.rank(text, allowed)
            else:
                order = sorted((i for i, _ in allowed), key=lambda i: foods.name[i])
            for i in order:
                r = foods.loc[i]
                result.append(dict(id=str(i), name=r["name"], kcal=float(r.energy_kcal), unit=r.unit,
                                   mine=False, sweet=r.category.startswith(SWEETENABLE),
                                   category=r.category))
        # البحث بكلمة: أقرب 80. تصفح تصنيف من غير كتابة: التصنيف كله (فيه تصنيفات فيها أكتر من 150 صنف)
        return jsonify(result[:80] if search.tokens(text) else result[:400])

    def slot_of(form):
        """الوجبة المطلوبة، ولو مش محددة بنخمنها من الساعة."""
        value = form.get("meal")
        if value in SLOT_KEYS:
            return value
        hour = datetime.now().hour
        return "breakfast" if hour < 11 else "lunch" if hour < 16 else "dinner" if hour < 21 else "snack"

    def log_food(d, *items):
        """كل صنف: (الاسم، الكمية، الوحدة، سعرات، بروتين، دهون، كارب، سكر، ألياف)."""
        for name, amount, unit, kcal, *macros in items:
            macros = (*macros, None, None, None, None, None)[:5]
            db.get().execute(
                "INSERT INTO nf_foods_log(user_id,date,name,amount,unit,kcal,protein,fat,carbs,sugar,fiber,meal)"
                " VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                (g.nfu["id"], d.isoformat(), name, amount, unit, kcal, *macros, slot_of(request.form)))
        db.get().commit()
        names = " + ".join(item[0] for item in items)
        flash(f"اتضاف: {names} ({round(sum(item[3] for item in items))} سعر)")
        log(f"سجلت {names} ({round(sum(item[3] for item in items))} سعر)", "bowl", ".food_page", date=d.isoformat())

    def table_food(row, amount):
        factor = amount if row.unit in ("piece", "spoon") else amount / 100
        v = lambda c: None if pd.isna(row[c]) else float(row[c]) * factor
        return (row["name"], amount, row.unit, v("energy_kcal"), v("protein_g"),
                v("fat_g"), v("carbohydrate_g"), v("sugar_g"), v("fiber_g"))

    def sweetener(row):
        """صف التحلية المطلوبة مع المشروب، أو None. ValueError لو العدد غلط."""
        if not row.category.startswith(SWEETENABLE) or not request.form.get("spoons"):
            return None
        spoons = number("spoons", 0, 10)
        if not spoons:
            return None
        kind = request.form.get("sweet")
        if kind not in SWEETENERS:
            raise ValueError("اختار نوع التحلية")
        match = foods[foods.name == SWEETENERS[kind][1]]
        return table_food(match.iloc[0], spoons)

    @app.post("/food")
    @login_required
    def add_food():
        d = parse_date(request.form.get("date"))
        fid = request.form.get("food_id", "")
        try:
            if fid.startswith("c"):
                own = db.get().execute("SELECT * FROM nf_custom_foods WHERE id=? AND user_id=?",
                                       (int(fid[1:]), g.nfu["id"])).fetchone()
                if not own:
                    raise KeyError
            else:
                own, row = None, foods.loc[int(fid)]
        except (ValueError, KeyError, OverflowError):
            flash("اختار الأكلة من القايمة")
            return back(d, "food_page")
        unit = own["unit"] if own else row.unit
        low, high = {"serving": (0.25, 50), "piece": (0.5, 30), "spoon": (0.5, 30)}.get(unit, (1, 3000))
        try:
            amount = number("amount", low, high)
            extra = None if own else sweetener(row)
        except ValueError as e:
            flash(str(e))
            return back(d, "food_page")
        if own:
            per = 1 if own["unit"] == "serving" else 100
            scale = lambda v: None if v is None else v * amount / per
            log_food(d, (own["name"], amount, own["unit"], own["kcal"] * amount / per,
                         scale(own["protein"]), scale(own["fat"]), scale(own["carbs"])))
        else:
            log_food(d, table_food(row, amount), *([extra] if extra else []))
        return back(d, "food_page")

    @app.post("/food/custom")
    @login_required
    def add_custom():
        """أكلة مش موجودة: تتسجل وتتحفظ للمستخدم ده بس."""
        d = parse_date(request.form.get("date"))
        name = request.form.get("name", "").strip()[:80]
        try:
            if not name:
                raise ValueError("اكتب اسم الأكلة")
            kcal = number("kcal", 0, 5000)
            grams = number("grams", 1, 3000) if request.form.get("grams", "").strip() else None
            macros = [request.form.get(k, "").strip() for k in ("protein", "carbs", "fat")]
            if any(macros) and not all(macros):
                raise ValueError("اكتب البروتين والكارب والدهون كلهم، أو سيبهم كلهم فاضيين")
            protein, carbs, fat = (number(k, 0, 3000) for k in ("protein", "carbs", "fat")) \
                if all(macros) else (None, None, None)
            if protein is not None and 4 * protein + 4 * carbs + 9 * fat > kcal * 1.35 + 30:
                raise ValueError("البروتين والكارب والدهون أكبر من السعرات اللي كتبتها، راجع الأرقام")
        except ValueError as e:
            flash(str(e))
            return back(d, "food_page")
        unit = "g" if grams else "serving"
        stored = kcal * 100 / grams if grams else kcal
        keep = (lambda v: None if v is None else v * 100 / grams) if grams else (lambda v: v)
        protein, carbs, fat = keep(protein), keep(carbs), keep(fat)
        con = db.get()
        old = con.execute("SELECT id FROM nf_custom_foods WHERE user_id=? AND name=?",
                          (g.nfu["id"], name)).fetchone()
        if old:
            con.execute("UPDATE nf_custom_foods SET kcal=?, unit=?, protein=?, carbs=?, fat=? WHERE id=?",
                        (stored, unit, protein, carbs, fat, old["id"]))
        else:
            con.execute("INSERT INTO nf_custom_foods(user_id,name,kcal,unit,protein,carbs,fat)"
                        " VALUES(?,?,?,?,?,?,?)", (g.nfu["id"], name, stored, unit, protein, carbs, fat))
        back_ = (lambda v: None if v is None else v * grams / 100) if grams else (lambda v: v)
        log_food(d, (name, grams or 1, unit, kcal, back_(protein), back_(fat), back_(carbs)))
        return back(d, "food_page")

    @app.post("/food/custom/<int:item>/edit")
    @login_required
    def edit_custom(item):
        """تعديل أكلة محفوظة من غير ما تتمسح. القيم بنفس أساس الحفظ (للحصة أو لكل 100 جم)."""
        d = parse_date(request.form.get("date"))
        row = db.get().execute("SELECT * FROM nf_custom_foods WHERE id=? AND user_id=?",
                               (item, g.nfu["id"])).fetchone()
        if not row:
            abort(404)
        try:
            kcal = number("kcal", 0, 5000)
            macros = [request.form.get(k, "").strip() for k in ("protein", "carbs", "fat")]
            if any(macros) and not all(macros):
                raise ValueError("اكتب البروتين والكارب والدهون كلهم، أو سيبهم كلهم فاضيين")
            protein, carbs, fat = (number(k, 0, 3000) for k in ("protein", "carbs", "fat")) \
                if all(macros) else (None, None, None)
            if protein is not None and 4 * protein + 4 * carbs + 9 * fat > kcal * 1.35 + 30:
                raise ValueError("البروتين والكارب والدهون أكبر من السعرات اللي كتبتها، راجع الأرقام")
        except ValueError as e:
            flash(str(e))
            return back(d, "food_page")
        db.get().execute("UPDATE nf_custom_foods SET kcal=?, protein=?, carbs=?, fat=? WHERE id=?",
                         (kcal, protein, carbs, fat, item))
        db.get().commit()
        flash(f"اتعدلت: {row['name']}")
        return back(d, "food_page")

    @app.post("/food/again/<int:item>")
    @login_required
    def again(item):
        d = parse_date(request.form.get("date"))
        r = db.get().execute("SELECT * FROM nf_foods_log WHERE id=? AND user_id=?",
                             (item, g.nfu["id"])).fetchone()
        if not r:
            abort(404)
        log_food(d, tuple(r[k] for k in backup.MACRO))
        return back(d, "food_page")

    @app.post("/food/<int:item>/edit")
    @login_required
    def edit_food(item):
        """تعديل كمية صنف متسجل (أو الوجبة اللي فيها): كل القيم بتتضرب في نفس النسبة."""
        d = parse_date(request.form.get("date"))
        con = db.get()
        r = con.execute("SELECT * FROM nf_foods_log WHERE id=? AND user_id=?", (item, g.nfu["id"])).fetchone()
        if not r:
            abort(404)
        low, high = {"serving": (0.25, 50), "piece": (0.5, 30), "spoon": (0.5, 30),
                     "meal": (0.25, 10)}.get(r["unit"], (1, 3000))
        try:
            amount = number("amount", low, high)
        except ValueError as e:
            flash(str(e))
            return back(d, "food_page")
        meal = request.form.get("meal") if request.form.get("meal") in SLOT_KEYS else r["meal"]
        factor = amount / r["amount"] if r["amount"] else 1
        scale = lambda v: None if v is None else v * factor
        con.execute("UPDATE nf_foods_log SET amount=?, kcal=?, protein=?, fat=?, carbs=?, sugar=?, fiber=?, meal=?"
                    " WHERE id=?", (amount, r["kcal"] * factor, scale(r["protein"]), scale(r["fat"]),
                                    scale(r["carbs"]), scale(r["sugar"]), scale(r["fiber"]), meal, item))
        con.commit()
        flash(f"اتعدل: {r['name']} ({round(r['kcal'] * factor)} سعر)")
        return back(d, "food_page")

    @app.post("/meal/save")
    @login_required
    def save_meal():
        d = parse_date(request.form.get("date"))
        name = request.form.get("name", "").strip()[:60]
        chosen = set(request.form.getlist("item"))
        con = db.get()
        items = [r for r in con.execute(
            "SELECT * FROM nf_foods_log WHERE user_id=? AND date=? ORDER BY id",
            (g.nfu["id"], d.isoformat())) if str(r["id"]) in chosen]
        if not name or not items:
            flash("اكتب اسم الوجبة واختار صنف واحد على الأقل")
            return back(d, "food_page")
        con.execute("DELETE FROM nf_meals WHERE user_id=? AND name=?", (g.nfu["id"], name))
        meal = con.execute("INSERT INTO nf_meals(user_id,name) VALUES(?,?)",
                           (g.nfu["id"], name)).lastrowid
        for r in items:
            con.execute("INSERT INTO nf_meal_items(meal_id," + ",".join(backup.MACRO) + ")"
                        " VALUES(?" + ",?" * len(backup.MACRO) + ")",
                        (meal, *(r[k] for k in backup.MACRO)))
        con.commit()
        flash(f"اتحفظت وجبة: {name}")
        return back(d, "food_page")

    @app.post("/meal/add/<int:meal>")
    @login_required
    def add_meal(meal):
        d = parse_date(request.form.get("date"))
        con = db.get()
        row = con.execute("SELECT * FROM nf_meals WHERE id=? AND user_id=?",
                          (meal, g.nfu["id"])).fetchone()
        if not row:
            abort(404)
        con.execute(
            "INSERT INTO nf_foods_log(user_id,date,meal," + ",".join(backup.MACRO) + ")"
            " SELECT ?,?,?," + ",".join(backup.MACRO) + " FROM nf_meal_items"
            " WHERE meal_id=? ORDER BY id", (g.nfu["id"], d.isoformat(), slot_of(request.form), meal))
        con.commit()
        flash(f"اتضافت وجبة: {row['name']}")
        return back(d, "food_page")

    @app.post("/plan/apply")
    @login_required
    def apply_plan():
        # الرقم بيتحسب هنا تاني، مش بيتاخد من الفورم
        info = insights.actual_burn(finished_days(), g.nfu, MIN_KCAL[g.nfu["sex"]])
        if not info["ready"] or not info["reliable"]:
            flash("البيانات الحالية ما تكفيش لتعديل الخطة")
        else:
            db.get().execute("UPDATE nf_users SET kcal_target=? WHERE id=?",
                             (info["target"], g.nfu["id"]))
            db.get().commit()
            flash(f"اتحدثت خطتك: {info['target']} سعر في اليوم")
        return redirect(url_for(".statistics"))

    @app.get("/plan")
    @login_required
    def diet_plan():
        ready = nutrition.plan_ready(db.get(), g.nfu)
        variant = request.args.get("v", 0, int) % 1000
        liked, disliked = food_prefs()
        meals = nutrition.plan(g.nfu, foods, liked, variant, disliked) if ready["ready"] else []
        return render_template("modules/nutrition/plan.html", d=current_day(g.nfu), ready=ready, meals=meals, variant=variant, liked=liked,
                               explicit=explicit_likes(),
                               goal=nutrition.targets(g.nfu),
                               total=nutrition.plan_totals(meals) if meals else None)

    def safe_next(default):
        target = request.form.get("next", "")
        return target if target.startswith("/") and not target.startswith("//") else default

    @app.get("/find")
    @login_required
    def find_page():
        d = parse_date(request.args.get("date"))
        limits = {"kcal": (50, 2500), "protein": (0, 300), "carbs": (0, 500), "fat": (0, 200)}
        goal, error, results = {}, None, None
        for key, (low, high) in limits.items():
            raw = request.args.get(key, "").strip()
            if not raw:
                continue
            try:
                value = float(raw)
                if not low <= value <= high:      # nan بيفشل هنا كمان
                    raise ValueError
                goal[key] = value
            except ValueError:
                error = f"{ {'kcal': 'السعرات', 'protein': 'البروتين', 'carbs': 'الكارب', 'fat': 'الدهون'}[key] } لازم يكون رقم بين {low} و{high}"
        mode = request.args.get("mode") if request.args.get("mode") in ("single", "combo", "both") else "both"
        category = request.args.get("cat", "")
        if category not in set(foods.category) | {MINE}:
            category = ""
        if "kcal" in request.args and not error and "kcal" not in goal:
            error = "اكتب السعرات اللي عايزها"
        if goal.get("kcal") and not error:
            liked, disliked = food_prefs()
            customs = [dict(r) for r in db.get().execute(
                "SELECT * FROM nf_custom_foods WHERE user_id=?", (g.nfu["id"],))]
            results = nutrition.find_meals(foods, goal, customs, saved_meal_macros(), liked, disliked,
                                           mode, category or None)
        liked, disliked = food_prefs()
        return render_template("modules/nutrition/find.html", d=d, goal=goal, error=error, results=results, mode=mode, category=category,
            categories=[c for c in foods.category.unique()] + [MINE], liked=liked, slots=SLOTS,
            slot=slot_of(request.args), searched="kcal" in request.args)

    @app.post("/find/log")
    @login_required
    def find_log():
        d = parse_date(request.form.get("date"))
        parts = []
        try:
            for raw in request.form.getlist("item")[:6]:
                fid, _, text = raw.partition(":")
                amount = float(text)
                if not math.isfinite(amount) or not 0 < amount <= 3000:
                    raise ValueError
                if fid.startswith("c"):
                    own = db.get().execute("SELECT * FROM nf_custom_foods WHERE id=? AND user_id=?",
                                           (int(fid[1:]), g.nfu["id"])).fetchone()
                    if not own:
                        raise KeyError
                    per = 1 if own["unit"] == "serving" else 100
                    scale = lambda v: None if v is None else v * amount / per
                    parts.append((own["name"], amount, own["unit"], own["kcal"] * amount / per,
                                  scale(own["protein"]), scale(own["fat"]), scale(own["carbs"])))
                elif fid.startswith("f"):
                    parts.append(table_food(foods.loc[int(fid[1:])], amount))
                else:
                    raise ValueError
        except (ValueError, KeyError, OverflowError):
            parts = []
        if not parts:
            flash("اختار وجبة من النتايج")
        else:
            log_food(d, *parts)
        return back(d, "food_page")

    @app.post("/pref")
    @login_required
    def set_pref():
        name = request.form.get("name", "").strip()[:120]
        pref = request.form.get("pref")
        if not name or pref not in ("like", "dislike", "none"):
            abort(400)
        con = db.get()
        if pref == "none":
            con.execute("DELETE FROM nf_food_prefs WHERE user_id=? AND name=?", (g.nfu["id"], name))
            flash(f"رجعنا {name} للوضع العادي")
        else:
            con.execute("INSERT INTO nf_food_prefs(user_id,name,pref) VALUES(?,?,?) ON CONFLICT(user_id,name)"
                        " DO UPDATE SET pref=excluded.pref", (g.nfu["id"], name, pref))
            flash(f"مش هنقترح {name} تاني" if pref == "dislike" else f"هنقدّم {name} في الاقتراحات")
        con.commit()
        return redirect(safe_next(url_for(".prefs_page")))

    @app.get("/prefs")
    @login_required
    def prefs_page():
        rows = db.get().execute("SELECT name, pref FROM nf_food_prefs WHERE user_id=? ORDER BY name",
                                (g.nfu["id"],)).fetchall()
        return render_template("modules/nutrition/prefs.html", d=current_day(g.nfu), disliked=[r["name"] for r in rows if r["pref"] == "dislike"],
                               liked=[r["name"] for r in rows if r["pref"] == "like"])

    @app.get("/api/reminder")
    @login_required
    def api_reminder():
        """التنبيه الذكي للمتصفح: نفس قواعد تطبيق الموبايل."""
        steps = phone.read(Path(current_app.config["STEPS_FILE"])) if current_app.config["ANDROID"] else {}
        return jsonify(reminders.build(db.get(), g.nfu, current_day(g.nfu), steps))

    @app.post("/water")
    @login_required
    def add_water():
        d = parse_date(request.form.get("date"))
        try:
            ml_ = number("ml", 1, 3000, int)
        except ValueError as e:
            flash(str(e))
        else:
            db.get().execute("INSERT INTO nf_water_log(user_id,date,ml) VALUES(?,?,?)",
                             (g.nfu["id"], d.isoformat(), ml_))
            db.get().commit()
            log(f"شربت {ml_} مل مية", "drop", date=d.isoformat())
        return back(d)

    @app.post("/exercise")
    @login_required
    def add_exercise():
        d = parse_date(request.form.get("date"))
        name = request.form.get("name", "")
        if name not in MET and name not in REP_EXERCISES:
            abort(400)
        unit = "rep" if name in REP_EXERCISES else "min"
        try:
            amount = number("amount", 1, 2000 if unit == "rep" else 360)
        except ValueError as e:
            flash(str(e))
        else:
            db.get().execute(
                "INSERT INTO nf_exercise_log(user_id,date,name,amount,unit) VALUES(?,?,?,?,?)",
                (g.nfu["id"], d.isoformat(), name, amount, unit))
            db.get().commit()
        return back(d)

    # ---------- قسم التمرين ----------
    def primary_group(name):
        item = library.by_name.get(name)
        if not item:
            return None
        return item["groups"].get("gym") or item["groups"].get("home") or next(iter(item["groups"].values()))

    def parse_workout(form):
        """بيرجع dict بالقيم المتأكد منها، أو ValueError برسالة."""
        item = library.by_name.get(form.get("name", ""))
        if not item:
            raise ValueError("اختار تمرين من القايمة")
        intensity = "high" if form.get("intensity") == "high" else "normal"

        def num(key, low, high, cast=float, default=None):
            raw = str(form.get(key) or "").strip()
            if not raw:
                if default is None:
                    raise ValueError("كمّل الخانات")
                return default
            try:
                v = cast(raw)
            except ValueError:
                raise ValueError("اكتب رقم صحيح")
            if not math.isfinite(v) or not low <= v <= high:
                raise ValueError(f"القيمة لازم تكون بين {low:g} و{high:g}")
            return v

        out = dict(item=item, name=item["name"], intensity=intensity, sets=None, reps=None, load=None,
                   minutes=None, rest=int(num("rest", 0, 600, float, exercises.SETS_REST)))
        if item["kind"] == "time":
            out["minutes"] = num("minutes", 1, 600)
        else:
            out["sets"], out["reps"] = int(num("sets", 1, 30, int)), int(num("reps", 1, 300, int))
            out["load"] = num("load", 0, 500, float, 0.0) or None
        return out

    def insert_workout(d, w, weight):
        """بيسجل تمرين ومعاه السعرات اللي اتحسبت وقتها."""
        item = w["item"]
        kw = dict(minutes=w["minutes"], sets=w["sets"], reps=w["reps"], rest=w["rest"])
        minutes = exercises.duration_minutes(item, w["intensity"], **kw)
        kcal = exercises.kcal_for(item, weight, w["intensity"], **kw)
        amount = w["minutes"] if item["kind"] == "time" else w["sets"] * w["reps"]
        db.get().execute(
            "INSERT INTO nf_exercise_log(user_id,date,name,amount,unit,sets,reps,load,kcal,minutes,intensity)"
            " VALUES(?,?,?,?,?,?,?,?,?,?,?)",
            (g.nfu["id"], d.isoformat(), w["name"], amount, "min" if item["kind"] == "time" else "set",
             w["sets"], w["reps"], w["load"], kcal, minutes, w["intensity"]))
        return kcal

    def weight_on(d):
        day = db.get().execute("SELECT weight FROM nf_days WHERE user_id=? AND date=?",
                               (g.nfu["id"], d.isoformat())).fetchone()
        return (day and day["weight"]) or g.nfu["weight"]

    def routines_of():
        con = db.get()
        out = []
        for r in con.execute("SELECT * FROM nf_routines WHERE user_id=? ORDER BY name", (g.nfu["id"],)):
            items = con.execute("SELECT * FROM nf_routine_items WHERE routine_id=? ORDER BY id", (r["id"],)).fetchall()
            est = sum(exercises.kcal_for(library.by_name[i["name"]], g.nfu["weight"], i["intensity"] or "normal",
                                         minutes=i["minutes"], sets=i["sets"], reps=i["reps"])
                      for i in items if i["name"] in library.by_name)
            out.append(dict(r, items=items, n=len(items), est=round(est)))
        return out

    def own_routine(rid):
        r = db.get().execute("SELECT * FROM nf_routines WHERE id=? AND user_id=?", (rid, g.nfu["id"])).fetchone()
        if not r:
            abort(404)
        return r

    @app.get("/workout")
    @login_required
    def workout_page():
        d = parse_date(request.args.get("date"))
        ctx = day_core(d)
        con = db.get()
        recent = con.execute(
            "SELECT name FROM nf_exercise_log WHERE user_id=? AND kcal IS NOT NULL GROUP BY name"
            " ORDER BY MAX(id) DESC LIMIT 8", (g.nfu["id"],)).fetchall()
        week = {}
        since = (d - timedelta(6)).isoformat()
        for r in con.execute("SELECT name, sets FROM nf_exercise_log WHERE user_id=? AND date BETWEEN ? AND ?"
                             " AND sets IS NOT NULL", (g.nfu["id"], since, d.isoformat())):
            group = primary_group(r["name"])
            if group:
                week[group] = week.get(group, 0) + r["sets"]
        train_days = con.execute(
            "SELECT COUNT(DISTINCT date) FROM nf_exercise_log WHERE user_id=? AND date BETWEEN ? AND ?",
            (g.nfu["id"], since, d.isoformat())).fetchone()[0]
        return render_template("modules/nutrition/workout.html", **ctx, modes=exercises.MODES, routines=routines_of(), recent=[r["name"] for r in recent],
            week=sorted(week.items(), key=lambda p: -p[1]), train_days=train_days,
            weight_kg=weight_on(d),
            mode_counts={m: sum(1 for i in library.items if m in i["modes"]) for m in exercises.MODE_KEYS})

    @app.get("/api/exercises")
    @login_required
    def api_exercises():
        mode = request.args.get("mode", "gym")
        if mode not in (*exercises.MODE_KEYS, "all"):
            mode = "gym"
        exact = request.args.get("name")
        if exact:
            item = library.by_name.get(exact)
            return jsonify([item] if item else [])
        limit = min(max(request.args.get("limit", 80, int), 1), 120)
        found, total = library.find(request.args.get("q", ""), mode, request.args.getlist("group"), limit)
        for item in found:
            item["group"] = item["groups"].get(mode) or next(iter(item["groups"].values()))
        return jsonify(dict(items=found, total=total, groups=library.group_names(mode) if mode != "all" else []))

    @app.get("/api/exercise/last")
    @login_required
    def api_exercise_last():
        name = request.args.get("name", "")
        con = db.get()
        rows = con.execute(
            "SELECT date, sets, reps, load, minutes, intensity FROM nf_exercise_log WHERE user_id=? AND name=?"
            " AND kcal IS NOT NULL ORDER BY date DESC, id DESC LIMIT 3", (g.nfu["id"], name)).fetchall()
        best = con.execute(
            "SELECT MAX(load) FROM nf_exercise_log WHERE user_id=? AND name=? AND load IS NOT NULL",
            (g.nfu["id"], name)).fetchone()[0]
        return jsonify(dict(last=[dict(r) for r in rows], best_load=best))

    @app.post("/workout/log")
    @login_required
    def workout_log():
        d = parse_date(request.form.get("date"))
        try:
            w = parse_workout(request.form)
        except ValueError as e:
            flash(str(e))
        else:
            kcal = insert_workout(d, w, weight_on(d))
            db.get().commit()
            log(f"اتمرنت {w['name']} (حوالي {round(kcal)} سعر)", "dumbbell", ".workout_page", date=d.isoformat())
            flash(f"اتسجل {w['name']}، حرق حوالي {round(kcal)} سعر")
        return back(d, "workout_page")

    @app.post("/workout/routine/save-day")
    @login_required
    def routine_from_day():
        d = parse_date(request.form.get("date"))
        name = request.form.get("name", "").strip()[:60]
        con = db.get()
        rows = con.execute("SELECT * FROM nf_exercise_log WHERE user_id=? AND date=? AND kcal IS NOT NULL ORDER BY id",
                           (g.nfu["id"], d.isoformat())).fetchall()
        if not name:
            flash("اكتب اسم للروتين")
        elif not rows:
            flash("سجل تمارين الأول وبعدين احفظها كروتين")
        else:
            rid = con.execute("INSERT INTO nf_routines(user_id,name) VALUES(?,?)", (g.nfu["id"], name)).lastrowid
            for r in rows:
                con.execute("INSERT INTO nf_routine_items(routine_id,name,sets,reps,load,minutes,intensity)"
                            " VALUES(?,?,?,?,?,?,?)", (rid, r["name"], r["sets"], r["reps"], r["load"],
                                                       None if r["sets"] else r["minutes"], r["intensity"]))
            con.commit()
            flash(f"اتحفظ روتين {name}")
        return back(d, "workout_page")

    @app.post("/workout/routine/add")
    @login_required
    def routine_add():
        """بيضيف تمرين لروتين موجود، أو لروتين جديد بالاسم."""
        d = parse_date(request.form.get("date"))
        con = db.get()
        try:
            w = parse_workout(request.form)
            target = request.form.get("routine", "")
            if target == "new":
                name = request.form.get("new_name", "").strip()[:60]
                if not name:
                    raise ValueError("اكتب اسم الروتين الجديد")
                rid = con.execute("INSERT INTO nf_routines(user_id,name) VALUES(?,?)", (g.nfu["id"], name)).lastrowid
            else:
                rid = own_routine(int(target))["id"]
        except ValueError as e:
            flash(str(e))
            return back(d, "workout_page")
        con.execute("INSERT INTO nf_routine_items(routine_id,name,sets,reps,load,minutes,intensity) VALUES(?,?,?,?,?,?,?)",
                    (rid, w["name"], w["sets"], w["reps"], w["load"], w["minutes"], w["intensity"]))
        con.commit()
        flash(f"اتضاف {w['name']} للروتين")
        return back(d, "workout_page")

    @app.get("/workout/routine/<int:rid>")
    @login_required
    def routine_page(rid):
        r = own_routine(rid)
        items = db.get().execute("SELECT * FROM nf_routine_items WHERE routine_id=? ORDER BY id", (rid,)).fetchall()
        d = parse_date(request.args.get("date"))
        shown = [dict(i, item=library.by_name.get(i["name"])) for i in items]
        total = sum(exercises.kcal_for(x["item"], weight_on(d), x["intensity"] or "normal", minutes=x["minutes"],
                                       sets=x["sets"], reps=x["reps"]) for x in shown if x["item"])
        return render_template("modules/nutrition/routine.html", r=r, items=shown, d=d, total=round(total))

    @app.post("/workout/routine/<int:rid>/item/<int:item>")
    @login_required
    def routine_item(rid, item):
        own_routine(rid)
        con = db.get()
        row = con.execute("SELECT * FROM nf_routine_items WHERE id=? AND routine_id=?", (item, rid)).fetchone()
        if not row:
            abort(404)
        if request.form.get("remove"):
            con.execute("DELETE FROM nf_routine_items WHERE id=?", (item,))
        else:
            try:
                w = parse_workout({**request.form, "name": row["name"]})
            except ValueError as e:
                flash(str(e))
            else:
                con.execute("UPDATE nf_routine_items SET sets=?,reps=?,load=?,minutes=?,intensity=? WHERE id=?",
                            (w["sets"], w["reps"], w["load"], w["minutes"], w["intensity"], item))
        con.commit()
        return redirect(url_for(".routine_page", rid=rid, date=request.form.get("date", "")))

    @app.post("/workout/routine/<int:rid>/rename")
    @login_required
    def routine_rename(rid):
        own_routine(rid)
        name = request.form.get("name", "").strip()[:60]
        if name:
            db.get().execute("UPDATE nf_routines SET name=? WHERE id=?", (name, rid))
            db.get().commit()
        return redirect(url_for(".routine_page", rid=rid, date=request.form.get("date", "")))

    @app.post("/workout/routine/<int:rid>/delete")
    @login_required
    def routine_delete(rid):
        own_routine(rid)
        db.get().execute("DELETE FROM nf_routines WHERE id=?", (rid,))
        db.get().commit()
        flash("اتمسح الروتين")
        return back(parse_date(request.form.get("date")), "workout_page")

    @app.post("/workout/routine/<int:rid>/log")
    @login_required
    def routine_log(rid):
        r = own_routine(rid)
        d = parse_date(request.form.get("date"))
        con = db.get()
        weight, total, count = weight_on(d), 0.0, 0
        for row in con.execute("SELECT * FROM nf_routine_items WHERE routine_id=? ORDER BY id", (rid,)):
            try:
                w = parse_workout(dict(name=row["name"], sets=row["sets"] or "", reps=row["reps"] or "",
                                       load=row["load"] or "", minutes=row["minutes"] or "",
                                       intensity=row["intensity"] or "normal"))
            except ValueError:
                continue
            total += insert_workout(d, w, weight)
            count += 1
        con.commit()
        if count:
            log(f"خلصت روتين {r['name']}: {count} تمرين", "dumbbell", ".workout_page", date=d.isoformat())
        flash(f"اتسجل روتين {r['name']}: {count} تمرين، حرق حوالي {round(total)} سعر" if count else "الروتين فاضي")
        return back(d, "workout_page")

    def upsert_day(d, **fields):
        """بيغير الخانات المطلوبة بس في سجل اليوم."""
        con = db.get()
        con.execute("INSERT OR IGNORE INTO nf_days(user_id,date) VALUES(?,?)", (g.nfu["id"], d.isoformat()))
        for column, value in fields.items():
            assert column in ("weight", "steps", "steps_auto", "food_done")
            con.execute(f"UPDATE nf_days SET {column}=? WHERE user_id=? AND date=?",
                        (value, g.nfu["id"], d.isoformat()))
        con.commit()

    def day_form(page="today"):
        d = parse_date(request.form.get("date"))
        return d, page if request.form.get("next") != "food" else "food_page"

    @app.post("/day")
    @login_required
    def save_day():
        d = parse_date(request.form.get("date"))
        try:
            weight = number("weight", 35, 250) if request.form.get("weight") else None
            steps = number("steps", 0, 80000, int) if request.form.get("steps") else None
        except ValueError as e:
            flash(str(e))
            return back(d)
        upsert_day(d, weight=weight, steps=steps, steps_auto=0,
                   food_done=1 if request.form.get("food_done") else 0)
        flash("اتحفظ")
        return back(d)

    @app.post("/day/weight")
    @login_required
    def save_weight():
        d, page = day_form()
        try:
            weight = number("weight", 35, 250) if request.form.get("weight", "").strip() else None
        except ValueError as e:
            flash(str(e))
            return back(d, page)
        upsert_day(d, weight=weight)
        if weight and d == current_day(g.nfu):
            core.update_profile(g.user["id"], weight_kg=weight)       # the latest weight is shared
        if weight:
            log(f"سجلت وزنك: {weight:g} كجم", "scale", date=d.isoformat())
        flash("اتحفظ الوزن" if weight else "اتمسح الوزن")
        return back(d, page)

    @app.post("/day/steps")
    @login_required
    def save_steps():
        d, page = day_form()
        try:
            steps = number("steps", 0, 80000, int) if request.form.get("steps", "").strip() else None
        except ValueError as e:
            flash(str(e))
            return back(d, page)
        # خانة فاضية: نرجع لعداد الموبايل (لو متفعل)
        upsert_day(d, steps=steps, steps_auto=0)
        flash("اتحفظت الخطوات")
        return back(d, page)

    @app.post("/day/done")
    @login_required
    def save_done():
        d, page = day_form()
        upsert_day(d, food_done=1 if request.form.get("done") == "1" else 0)
        flash("اتقفل تسجيل أكل اليوم" if request.form.get("done") == "1" else "اتفتح تسجيل أكل اليوم")
        return back(d, page)

    @app.post("/delete/<kind>/<int:item>")
    @login_required
    def delete(kind, item):
        table = {"food": "nf_foods_log", "water": "nf_water_log", "exercise": "nf_exercise_log",
                 "custom": "nf_custom_foods", "meal": "nf_meals"}.get(kind)
        if not table:
            abort(404)
        page = "food_page" if kind in ("food", "custom", "meal") else "workout_page" if kind == "exercise" else "today"
        cur = db.get().execute(f"DELETE FROM {table} WHERE id=? AND user_id=?", (item, g.nfu["id"]))
        db.get().commit()
        if not cur.rowcount:
            abort(404)
        return back(parse_date(request.form.get("date")), page)

    @app.post("/steps/auto")
    @login_required
    def auto_steps():
        if not current_app.config["ANDROID"]:
            abort(404)
        con = db.get()
        if request.form.get("on") == "1":
            # موبايل واحد = شخص واحد
            con.execute("UPDATE nf_users SET phone_steps_since=NULL WHERE id<>?", (g.nfu["id"],))
            con.execute("UPDATE nf_users SET phone_steps_since=COALESCE(phone_steps_since,?)"
                        " WHERE id=?", (date.today().isoformat(), g.nfu["id"]))
            core.set_preference(g.user["id"], phone_steps=True)
            flash("اتفعل عد الخطوات من الموبايل")
        else:
            con.execute("UPDATE nf_users SET phone_steps_since=NULL WHERE id=?", (g.nfu["id"],))
            core.set_preference(g.user["id"], phone_steps=False)
            flash("اتوقف عد الخطوات")
        con.commit()
        return redirect(url_for(".profile", _anchor="steps"))

    def download(content, name):
        return Response(json.dumps(content, ensure_ascii=False), mimetype="application/json",
                        headers={"Content-Disposition": f'attachment; filename="{name}"',
                                 "Cache-Control": "no-store"})

    @app.get("/data")
    @login_required
    def data_page():
        return render_template("modules/nutrition/data.html")

    @app.get("/backup")
    @login_required
    def export_backup():
        if not g.nfu["kcal_target"]:
            flash("لسه مفيش بيانات تتحفظ")
            return redirect(url_for(".data_page"))
        return download(backup.export(db.get(), g.nfu), f"glowup-backup-{date.today()}.json")

    @app.post("/restore")
    @login_required
    def restore_backup():
        upload = request.files.get("file")
        if not upload or not request.form.get("confirm"):
            flash("اختار الملف ووافق على الاستبدال")
            return redirect(url_for(".data_page"))
        try:
            data = json.loads(upload.read().decode("utf-8-sig"))
            backup.restore(db.get(), g.nfu, data, MIN_KCAL)
        except (ValueError, RecursionError):
            flash("الملف ده مش نسخة احتياطية سليمة، وما اتغيرش أي حاجة")
            return redirect(url_for(".data_page"))
        flash("رجعت بياناتك")
        return redirect(url_for(".today"))

    @app.post("/research")
    @login_required
    def export_research():
        if not request.form.get("consent"):
            flash("لازم توافق الأول")
            return redirect(url_for(".data_page"))
        content = backup.research(db.get(), g.nfu)
        return download(content, f"glowup-research-{content['participant']}.json")

    @app.route("/stats")
    @login_required
    def statistics():
        h = finished_days()
        week, month = stats.summary(h, g.nfu, 7), stats.summary(h, g.nfu, 30)
        prediction = forecast(h)
        extra = dict(
            report=insights.weekly_report(h, g.nfu), goal=insights.goal_progress(h, g.nfu),
            actual=insights.actual_burn(h, g.nfu, MIN_KCAL[g.nfu["sex"]]),
            accuracy=insights.accuracy(g.nfu))
        chart = []
        if not h.empty:
            for _, r in h.iloc[-30:].iterrows():
                chart.append(dict(
                    date=r.date[5:], food=None if pd.isna(r.food) else round(r.food),
                    weight=None if pd.isna(r.weight) else round(r.weight, 1),
                    water=int(r.water), steps=None if pd.isna(r.steps) else int(r.steps),
                    trained=bool(r.trained),
                    status=None if pd.isna(r.food) else
                    stats.kcal_status(r.food, r.target)))
        week_nutri = []
        if not h.empty:
            for _, r in h.iloc[-7:].iterrows():
                if pd.isna(r.food):
                    continue
                rows = db.get().execute("SELECT * FROM nf_foods_log WHERE user_id=? AND date=?",
                                        (g.nfu["id"], r.date)).fetchall()
                train = nutrition.training(g.nfu, r.ex_kcal, r.minutes, r.sets)
                week_nutri.append(dict(date=r.date[5:], **nutrition.verdict(
                    nutrition.for_day(g.nfu, train), nutrition.totals(rows), MIN_KCAL[g.nfu["sex"]])))
        extra["week_nutri"] = week_nutri
        extra["levels"] = nutrition.LEVELS
        low, high = stats.kcal_range(g.nfu["kcal_target"])
        return render_template("modules/nutrition/stats.html", **extra, low=low, high=high, week=week, month=month, p=prediction, chart=chart,
                               streak=0 if h.empty else stats.streak(h))

    return app

