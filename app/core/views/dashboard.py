"""Main dashboard.

Each module may expose, in its services.py, any of:
    summary(uid)              -> goals + quick actions (and the cards used by the JSON API)
    widgets(uid)              -> today cards (ring / trend / routine / money / health)
    plan(uid)                 -> today's plan items  [{text, done, url, task?}]
    habit_tiles(uid)          -> daily habit tiles
    METRICS + series(uid, key, start, end) + target(uid, key) -> "progress over time" chart
The page only shows what the user's enabled sections provide, so it adapts from one section to all four.
"""
import importlib
from datetime import date, timedelta
from pathlib import Path

from flask import Blueprint, current_app, g, jsonify, redirect, render_template, request, url_for

from .. import models
from ..auth import login_required, onboarded_required
from ..registry import registry
from ..utilities import AR_DAYS, AR_MONTHS, date_ar, greeting, photo

bp = Blueprint("dashboard", __name__)
HERO_DIR = Path(__file__).resolve().parent.parent.parent / "static" / "images" / "dashboard"
HERO = {   # one slide per enabled section: caption, illustration fallback, where it leads
    "nutrition": ("كل خطوة صغيرة بتفرق", ("apple", "drop", "dumbbell"), "nutrition.today"),
    "health": ("اعرف مؤشراتك الصحية بدري", ("heart", "drop", "leaf"), "health.home"),
    "skincare": ("بشرتك بتحب الاستمرار", ("bottle", "drop", "sun"), "skincare.home"),
    "finance": ("فلوسك تحت السيطرة", ("wallet", "coins", "target"), "finance.home"),
    "lifestyle": ("يوم منظم = عقل مرتاح", ("moon", "book", "leaf"), "lifestyle.home"),
}


def _services(module):
    try:
        return importlib.import_module(f"app.modules.{module.key}.services")
    except ImportError:
        return None


def _ready_modules(uid):
    enabled = models.enabled_modules(uid)
    out = []
    for m in registry.modules:
        if (m.parent or m.key) in enabled:
            try:
                if m.is_setup_done(uid):
                    out.append(m)
            except Exception:                      # noqa: BLE001
                current_app.logger.exception("setup check failed for %s", m.key)
    return out


def _call(module, name, *args, default=None):
    svc = _services(module)
    fn = getattr(svc, name, None) if svc else None
    if not fn:
        return default
    try:
        return fn(*args)
    except Exception:                              # noqa: BLE001 - a failing module never breaks the dashboard
        current_app.logger.exception("%s.%s failed", module.key, name)
        return default


def collect(uid):
    """{module key: summary dict} (used by the JSON API)."""
    out = {}
    for m in _ready_modules(uid):
        if m.summary:
            out[m.key] = _call(m, "summary", uid)
    return out


def hero_image(section_key):
    for ext in ("webp", "jpg", "jpeg", "png"):
        if (HERO_DIR / f"hero-{section_key}.{ext}").exists():
            return f"images/dashboard/hero-{section_key}.{ext}"
    return None


@bp.route("/")
def index():
    if not g.user:
        return redirect(url_for("auth.welcome"))
    return home()


@bp.route("/dashboard")
@onboarded_required
def home():
    uid = g.user["id"]
    ready = _ready_modules(uid)
    keys = {m.key for m in ready}
    sections = [m for m in registry.sections if models.module_state(uid, m.key)["enabled"]]
    pending = [m for m in sections if m.setup_endpoint and m.key not in keys]

    summaries = {m.key: _call(m, "summary", uid) for m in ready if m.summary}
    widgets = []
    for m in ready:
        for w in _call(m, "widgets", uid, default=[]) or []:
            widgets.append(dict(w, module=m.key))

    # today's plan: every section adds its own items
    plan = []
    for m in ready:
        for item in _call(m, "plan", uid, default=[]) or []:
            plan.append(dict(item, module=m.key, tint=registry.section_of(m.key).tint))
    plan = sorted(plan, key=lambda i: i["done"])[:6]

    # daily habits: the Lifestyle section owns habits; Nutrition fills in when Lifestyle is not used
    habits, habits_from = [], None
    for key in ("lifestyle", "nutrition"):
        m = registry.get(key)
        if m in ready:
            habits = _call(m, "habit_tiles", uid, default=[]) or []
            if habits:
                habits_from = key
                break

    # progress over time: one tab per metric of the enabled sections
    metrics = []
    for m in ready:
        svc = _services(m)
        for metric in getattr(svc, "METRICS", []) if svc else []:
            metrics.append(dict(metric, id=f"{m.key}.{metric['key']}", tint=registry.section_of(m.key).tint))

    # quick actions: at most four, one per section first
    actions, seen = [], set()
    for depth in range(4):
        for m in ready:
            acts = (summaries.get(m.key) or {}).get("actions") or []
            if depth < len(acts) and acts[depth]["url"] not in seen and len(actions) < 4:
                seen.add(acts[depth]["url"])
                actions.append(dict(acts[depth], tint=registry.section_of(m.key).tint))

    goals = [dict(goal, tint=registry.section_of(k).tint) for k, s in summaries.items() if s
             for goal in s.get("goals", [])][:4]
    progress = [s["progress"] for s in summaries.values() if s and s.get("progress") is not None]
    overall = round(sum(progress) / len(progress)) if progress else None
    if overall is None:
        title = "ابدأ يومك بأول تسجيل"
    elif overall >= 70:
        title = "إنت على الطريق الصحيح!"
    elif overall >= 35:
        title = "كمّل، فاضلك شوية"
    else:
        title = "يوم جديد، ابدأ بخطوة صغيرة"
    slides = []
    for m in sections:
        if m.key in HERO:
            caption, arts, endpoint = HERO[m.key]
            slides.append({"key": m.key, "tint": m.tint, "caption": caption, "arts": arts,
                           "title": m.title, "url": url_for(endpoint), "photo": photo(m.key)})
    start = date.today().toordinal() % len(slides) if slides else 0
    slides = slides[start:] + slides[:start]          # a different section leads each day
    hero = {"title": title, "overall": overall, "slides": slides,
            "section": slides[0]["tint"] if slides else "nutrition"}

    return render_template(
        "dashboard/home.html", widgets=widgets, plan=plan, habits=habits, habits_from=habits_from,
        metrics=metrics, actions=actions, goals=goals, hero=hero, pending=pending, sections=sections,
        single=len(sections) == 1, activity=models.recent_activity(uid, 5),
        greeting=greeting(), today=date_ar(date.today(), True))


# ---------------------------------------------------------------- chart data
RANGES = {"week": 7, "month": 30, "quarter": 91}


@bp.get("/api/v1/series")
@login_required
def series():
    uid = g.user["id"]
    metric = request.args.get("metric", "")
    days = RANGES.get(request.args.get("range", "week"), 7)
    key, _, name = metric.partition(".")
    m = registry.get(key)
    if not m or m not in _ready_modules(uid):
        return jsonify({"error": "المؤشر ده مش متاح"}), 404
    svc = _services(m)
    meta = next((x for x in getattr(svc, "METRICS", []) if x["key"] == name), None)
    if not meta:
        return jsonify({"error": "المؤشر ده مش متاح"}), 404
    end = date.today()
    start = end - timedelta(days - 1)
    values = _call(m, "series", uid, name, start.isoformat(), end.isoformat(), default={}) or {}
    labels, data = [], []
    if days <= 31:
        for i in range(days):
            d = start + timedelta(i)
            labels.append(AR_DAYS[d.weekday()] if days == 7 else f"{d.day}/{d.month}")
            v = values.get(d.isoformat())
            data.append(None if v is None else round(float(v), 1))
    else:                                   # 3 months: weekly averages of the logged days
        for w in range(13):
            ws = start + timedelta(7 * w)
            bucket = [float(values[(ws + timedelta(i)).isoformat()]) for i in range(7)
                      if (ws + timedelta(i)).isoformat() in values and values[(ws + timedelta(i)).isoformat()] is not None]
            labels.append(f"{ws.day} {AR_MONTHS[ws.month - 1][:3]}")
            data.append(round(sum(bucket) / len(bucket), 1) if bucket else None)
    return jsonify({"labels": labels, "values": data, "unit": meta["unit"], "kind": meta["kind"],
                    "label": meta["label"] + (" (متوسط يومي لكل أسبوع)" if days > 31 else ""),
                    "target": _call(m, "target", uid, name)})
