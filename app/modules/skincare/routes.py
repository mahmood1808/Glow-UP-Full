"""Skin Care module (original project: glowup البشرة) as a GlowUp blueprint.

Kept: profile + skin-type quiz, the brand-first product picker, product checks, the hybrid
recommender (rules + content/KNN), AM/PM routine building with conflict warnings, per-step tracking,
ratings, statistics and improvement timelines, and the masculine wording for male users.
Changed: accounts and CSRF come from the platform, tables carry the sk_ prefix, the 15k-product
dataset loads once in the background instead of at import, and key actions go to the activity feed.
"""
import os
import threading
from datetime import date, timedelta

from flask import Blueprint, abort, current_app, g, jsonify, redirect, render_template, request, session, url_for

from ...core import models as core
from ...core.database import get_db
from ...core.registry import after_setup, guard
from .engine import quiz, tracking, gender
from .engine.ar import (CLASS_AR, CONCERN_AR, MARKET_AR, SKIN_AR, STEP_AR, STEP_HINT, TIER_AR, TIER_DESC, date_ar,
                       day_name)
from .engine.config import CONCERN_RULES, SKIN_TYPE_RULES
from .engine.data import load_glowup
from .engine.profile import UserProfile
from .engine.recommender import Recommender
from .engine.routine import (pic_url, STEPS, STEP_BY_KEY, Catalog, build_routine, check_owned, default_have, owned_flag,
                            routine_warnings, slot_category, steps_for, targeted_concerns)
from .engine.timelines import predict

DATA_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "glowup_clean.csv")
VERSION = "2026-12-14.6"          # version of the original project this module comes from
MARKETS = list(MARKET_AR)


def to_profile(p):
    return UserProfile(skin_type=p["skin_type"], sensitive=p["sensitive"], concerns=p["concerns"],
                       markets=p["markets"] or None, include_unknown_market=False, fragrance_free=False,
                       budgets=p.get("budgets") or None)


class _Data:
    """The product dataset + recommender, loaded once (about 2 s) and shared by all requests."""
    lock = threading.Lock()
    ready = None

    @classmethod
    def get(cls):
        if cls.ready is None:
            with cls.lock:
                if cls.ready is None:
                    df, X, _, tag_cols, _, act_cols = load_glowup(os.environ.get("GLOWUP_SKIN_CSV") or DATA_FILE)
                    rec = Recommender(df, tag_cols, act_cols=act_cols)
                    cls.ready = (rec, Catalog(rec))
        return cls.ready

    @classmethod
    def warm(cls):
        threading.Thread(target=cls.get, daemon=True).start()


def is_setup_done(uid):
    return tracking.get_profile(get_db(), uid) is not None


def create_blueprint(today_fn=None):
    app = Blueprint("skincare", __name__)
    today = today_fn or date.today
    if not os.environ.get("GLOWUP_NO_WARM"):
        _Data.warm()

    class _Lazy:
        """rec / catalog are used exactly like in the original code."""
        def __init__(self, index):
            self.index = index

        def __getattr__(self, name):
            return getattr(_Data.get()[self.index], name)

    rec, catalog = _Lazy(0), _Lazy(1)

    def db():
        return get_db()

    def uid():
        return g.user["id"]

    def log(text, icon="sparkle", endpoint=".home", **kw):
        core.record(g.user["id"], "skincare", text, icon, url_for(endpoint, **kw))

    @app.before_request
    def protect():
        return guard("skincare")

    def login_required(f):
        return f

    @app.app_template_filter("pic")
    def pic(brand, name=""):
        return pic_url(brand, name)

    @app.app_template_filter("hue")
    def hue(text):                       # stable colour for the placeholder thumbnail of a brand
        return sum(ord(ch) for ch in str(text)) * 7 % 360

    @app.after_request
    def _gender_wording(resp):
        try:
            if (resp.mimetype == "text/html" and not resp.direct_passthrough and g.get("user")):
                saved = tracking.get_profile(db(), g.user["id"])
                male = (saved["profile"].get("gender") == "m") if saved else core.profile(g.user["id"]).get("gender") == "male"
                if male:
                    resp.set_data(gender.masculine(resp.get_data(as_text=True)))
        except Exception:
            pass
        return resp

    @app.context_processor
    def inject():
        return dict(user=g.get("user"), VERSION=VERSION, SKIN_AR=SKIN_AR, CONCERN_AR=CONCERN_AR, MARKET_AR=MARKET_AR, STEP_AR=STEP_AR, TIER_AR=TIER_AR, CLASS_AR=CLASS_AR, STEP_HINT=STEP_HINT,
                    day_name=day_name, date_ar=date_ar)

    # ------------------------------------------------------------- home (dashboard)
    def _day_panels(routine, ck, day):
        out = []
        for per, title in (("AM", "روتين الصبح"), ("PM", "روتين الليل")):
            steps = steps_for(routine, per)
            done = set(ck.get(day, {}).get(per.lower() + "_done", []))
            out.append(dict(period=per, title=title, steps=[dict(it, done=it["step_key"] in done) for it in steps],
                            pct=round(100 * len(done & {it["step_key"] for it in steps}) / len(steps)) if steps else 0))
        return out

    @app.route("/")
    def home():
        uid_, t = uid(), today()
        prof, r = tracking.get_profile(db(), uid_), tracking.get_routine(db(), uid_)
        if not prof or not r:                                   # first steps: profile -> products -> routine
            return render_template("modules/skincare/home.html", onboarding=dict(profile=bool(prof), owned=bool(prof and prof["owned"]),
                                                               routine=bool(r)))
        routine = _clean(r["routine"])
        ck = tracking.get_checkins(db(), uid_, _totals(routine))
        st = tracking.stats(ck, r["start"], t)
        preds = predict(prof["profile"]["concerns"], targeted_concerns(routine), ck, r["start"], t)
        order = {"window": 0, "progress": 1, "past": 2, "stalled": 3, "untargeted": 4}
        preds = sorted(preds, key=lambda x: (order.get(x["state"], 5), -x["progress_pct"]))[:3]
        missing = len({it["step_key"] for per in ("AM", "PM") for it in routine[per]
                       if it.get("product") and not owned_flag(it)})
        return render_template("modules/skincare/home.html", onboarding=None, st=st, week=st["grid"][-7:], today=t, preds=preds,
                               panels=_day_panels(routine, ck, t), routine=routine, missing=missing,
                               rating=(ck.get(t) or {}).get("rating"), p=prof["profile"], start=r["start"])

    # ------------------------------------------------------------- 1) about you
    def default_gender():
        return "m" if core.profile(uid()).get("gender") == "male" else "f"

    def build_first_routine():
        """Onboarding: build the routine from the answers (no products yet), then continue onboarding."""
        saved = tracking.get_profile(db(), uid())
        p = saved["profile"]
        routine = build_routine(rec, to_profile(p), saved["owned"], p.get("wears_makeup", True), catalog)
        tracking.save_routine(db(), uid(), routine, today())
        return after_setup("skincare", "skincare.home")

    @app.route("/setup", methods=["GET", "POST"])
    @login_required
    def setup():
        saved = tracking.get_profile(db(), uid())
        p = dict(saved["profile"]) if saved else {}
        if request.args.get("skin_type") in SKIN_TYPE_RULES:             # coming from the quiz
            p["skin_type"] = request.args["skin_type"]
            p["sensitive"] = request.args.get("sensitive") == "yes"
        if request.method == "POST":
            f = request.form
            try:
                prof = UserProfile(skin_type=f.get("skin_type", ""), sensitive=f.get("sensitive") == "yes",
                                   concerns=f.getlist("concerns"), markets=f.getlist("markets") or None,
                                   fragrance_free=False,
                                   budgets=f.getlist("budgets") or None)
            except ValueError:
                return render_template("modules/skincare/setup.html", p=p, skin_types=list(SKIN_TYPE_RULES),
                                       concerns=list(CONCERN_RULES), markets=MARKETS, tiers=TIER_DESC,
                                       err="اختاري نوع البشرة الأول.", default_gender=default_gender())
            tracking.save_profile(db(), uid(), dict(
                skin_type=prof.skin_type, sensitive=prof.sensitive, concerns=prof.concerns,
                markets=prof.markets or [], fragrance_free=prof.fragrance_free, budgets=prof.budgets or [],
                wears_makeup=f.get("wears_makeup") == "on", gender="m" if f.get("gender") == "m" else "f"))
            log("حدّثت بيانات بشرتك" if saved else f"بدأت روتين بشرة {SKIN_AR.get(prof.skin_type, '')}", "sparkle", ".setup")
            if session.get("onboarding"):
                if not tracking.get_routine(db(), uid()):
                    return build_first_routine()
                return after_setup("skincare", "skincare.home")
            return redirect(url_for(".products"))
        return render_template("modules/skincare/setup.html", p=p, skin_types=list(SKIN_TYPE_RULES), concerns=list(CONCERN_RULES),
                               markets=MARKETS, tiers=TIER_DESC, err=None, default_gender=default_gender())

    # ------------------------------------------------------------- 2) products you already use
    @app.route("/api/search")
    @login_required
    def api_search():
        step = STEP_BY_KEY.get(request.args.get("step", ""))
        q = request.args.get("q", "")
        if not step or len(q.strip()) < 2:
            return jsonify([])
        return jsonify(catalog.search_cards(q, slot_category(step)))

    # brand first: 1) pick the brand  2) pick one of its products
    @app.route("/api/brands")
    @login_required
    def api_brands():
        step = STEP_BY_KEY.get(request.args.get("step", ""))
        if not step:
            return jsonify([])
        if request.args.get("all") == "1":                # the page filters this list itself, instantly
            return jsonify(catalog.brands(slot_category(step), "", limit=None))
        return jsonify(catalog.brands(slot_category(step), request.args.get("q", ""), limit=40))

    @app.route("/api/brand_products")
    @login_required
    def api_brand_products():
        step = STEP_BY_KEY.get(request.args.get("step", ""))
        brand = request.args.get("brand", "")
        if not step or not brand:
            return jsonify([])
        return jsonify(catalog.products_of(brand, slot_category(step), request.args.get("q", ""),
                                           all_categories=request.args.get("all") == "1", limit=400))

    # ------------------------------------------------------------- skin-type quiz
    @app.route("/quiz", methods=["GET", "POST"])
    @login_required
    def skin_quiz():
        result = None
        if request.method == "POST":
            try:
                ans = [int(request.form["q%d" % i]) for i in range(len(quiz.SKIN_QUESTIONS))]
                sens = [int(request.form["s%d" % i]) for i in range(len(quiz.SENS_QUESTIONS))]
                if any(not 0 <= a < len(q[1]) for a, q in zip(ans, quiz.SKIN_QUESTIONS)) or \
                        any(x not in (0, 1, 2) for x in sens):
                    raise ValueError
            except (KeyError, ValueError):
                return render_template("modules/skincare/quiz.html", q=quiz, result=None, err="جاوبي على كل الأسئلة الأول.")
            result = quiz.score(ans, sens)
        return render_template("modules/skincare/quiz.html", q=quiz, result=result, err=None)

    def _clean(routine):
        """Routines saved by older versions: drop steps that no longer exist (e.g. the concentrated treatment)
        and fill the 'have it' flag."""
        out = {}
        for per, items in routine.items():
            out[per] = []
            for it in items:
                if it["step_key"] not in STEP_BY_KEY:
                    continue
                it = dict(it)
                it["have"] = owned_flag(it) if "have" in it else default_have(it)
                out[per].append(it)
        return out

    def _visible_steps(p):
        return [s for s in STEPS if not (s.get("optional") and not p.get("wears_makeup"))]

    @app.route("/products", methods=["GET", "POST"])
    @login_required
    def products():
        saved = tracking.get_profile(db(), uid())
        if not saved:
            return redirect(url_for(".setup"))
        steps = _visible_steps(saved["profile"])
        if request.method == "POST":
            owned = {s["key"]: request.form.get("own_" + s["key"], "").strip() for s in steps}
            owned = {k: v for k, v in owned.items() if v}
            checks = check_owned(rec, to_profile(saved["profile"]), owned, catalog)
            tracking.save_owned(db(), uid(), owned, checks)
            return redirect(url_for(".check") if owned else url_for(".build"), code=303)
        cards = {}                                        # saved choices -> full cards (icon, category, tier) for the page
        for s_ in steps:
            typed = saved["owned"].get(s_["key"])
            i = catalog.resolve(typed, s_["category"]) if typed else None
            if i is not None:
                cards[s_["key"]] = catalog._card(i, slot_category(s_))
        return render_template("modules/skincare/products.html", steps=steps, owned=saved["owned"], cards=cards)

    @app.route("/check")
    @login_required
    def check():
        saved = tracking.get_profile(db(), uid())
        if not saved:
            return redirect(url_for(".setup"))
        if not saved["checks"]:
            return redirect(url_for(".products"))
        return render_template("modules/skincare/check.html", checks=saved["checks"])

    # ------------------------------------------------------------- 3) the routine
    @app.route("/build", methods=["GET", "POST"])
    @login_required
    def build():
        saved = tracking.get_profile(db(), uid())
        if not saved:
            return redirect(url_for(".setup"))
        p = saved["profile"]
        routine = build_routine(rec, to_profile(p), saved["owned"], p.get("wears_makeup", True), catalog)
        old = tracking.get_routine(db(), uid())
        if old:                                     # keep "I have it" for the same product when the routine is rebuilt
            prev = {(it["step_key"], (it["product"] or {}).get("row_id")): it.get("have")
                    for items in _clean(old["routine"]).values() for it in items if it.get("product")}
            for items in routine.values():
                for it in items:
                    rid = (it["product"] or {}).get("row_id")
                    if rid is not None and prev.get((it["step_key"], rid)) is not None:
                        it["have"] = bool(prev[(it["step_key"], rid)])
        tracking.save_routine(db(), uid(), routine, today())
        log("اتعمل روتين الصبح والليل", "sparkle", ".routine")
        return redirect(url_for(".routine"), code=303)

    @app.route("/routine")
    @login_required
    def routine():
        r = tracking.get_routine(db(), uid())
        if not r:
            return redirect(url_for(".setup"))
        rt = _clean(r["routine"])
        return render_template("modules/skincare/routine.html", routine=rt, p=tracking.get_profile(db(), uid())["profile"],
                               warnings=routine_warnings(rec, rt))

    @app.route("/routine/have", methods=["POST"])
    @login_required
    def routine_have():
        """'I have this product' / 'I don't have it yet' -- only products she has count in tracking."""
        r = tracking.get_routine(db(), uid())
        key, have = request.form.get("step", ""), request.form.get("have") == "1"
        if not r or key not in STEP_BY_KEY:
            abort(400)
        rt = _clean(r["routine"])
        hit = False
        for items in rt.values():
            for it in items:
                if it["step_key"] == key and it.get("product"):
                    it["have"], hit = have, True
        if not hit:
            abort(400)
        tracking.save_routine(db(), uid(), rt, today())
        return redirect(url_for(".routine"), code=303)

    # ------------------------------------------------------------- 4) tracking
    def _totals(routine):
        routine = _clean(routine)
        return {per: {it["step_key"] for it in steps_for(routine, per)} for per in ("AM", "PM")}

    def _parse_day(txt, start):
        try:
            d = date.fromisoformat(txt)
        except (TypeError, ValueError):
            return None
        return d if start <= d <= today() else None

    @app.route("/track")
    @login_required
    def track():
        r, prof = tracking.get_routine(db(), uid()), tracking.get_profile(db(), uid())
        if not r or not prof:
            return redirect(url_for(".setup"))
        t = today()
        r["routine"] = _clean(r["routine"])
        ck = tracking.get_checkins(db(), uid(), _totals(r["routine"]))
        sel = _parse_day(request.args.get("day"), r["start"]) or t
        st = tracking.stats(ck, r["start"], t)
        panels = _day_panels(r["routine"], ck, sel)
        preds = predict(prof["profile"]["concerns"], targeted_concerns(r["routine"]), ck, r["start"], t)
        missing = [it for per in ("AM", "PM") for it in r["routine"][per] if it.get("product") and not owned_flag(it)]
        return render_template("modules/skincare/track.html", missing=len({it["step_key"] for it in missing}), st=st, preds=preds, start=r["start"], sel=sel, today=t, panels=panels,
                               sel_rating=(ck.get(sel) or {}).get("rating"))

    @app.route("/track/step", methods=["POST"])
    @login_required
    def toggle_step():
        r = tracking.get_routine(db(), uid())
        period, key = request.form.get("period", ""), request.form.get("step", "")
        d = _parse_day(request.form.get("day"), r["start"]) if r else None
        if not r or d is None or period not in ("AM", "PM") or key not in _totals(r["routine"])[period]:
            abort(400)
        tracking.toggle_step(db(), uid(), d, period.lower(), key)
        if key in tracking.done_steps(db(), uid(), d, period.lower()):
            log(f"خلصت خطوة {STEP_AR.get(key, key)} في روتين {'الصبح' if period == 'AM' else 'الليل'}", "sparkle", ".track", day=d.isoformat())
        if request.form.get("next") == "home":
            return redirect(url_for(".home"), code=303)
        return redirect(url_for(".track", day=d.isoformat()), code=303)

    @app.route("/track/rating", methods=["POST"])
    @login_required
    def rating():
        r = tracking.get_routine(db(), uid())
        d = _parse_day(request.form.get("day"), r["start"]) if r else None
        try:
            val = int(request.form["rating"])
        except (KeyError, ValueError):
            abort(400)
        if d is None or not 1 <= val <= 5:
            abort(400)
        tracking.set_rating(db(), uid(), d, val)
        log(f"قيّمت بشرتك النهارده: {val} من 5", "mirror", ".track", day=d.isoformat())
        if request.form.get("next") == "home":
            return redirect(url_for(".home"), code=303)
        return redirect(url_for(".track", day=d.isoformat()), code=303)

    return app

