"""Dashboard summary for Skin Care, reusing the original tracking statistics and timelines."""
from datetime import date

from flask import url_for

from ...core.database import get_db
from .engine import tracking
from .engine.routine import STEP_BY_KEY, default_have, owned_flag, steps_for, targeted_concerns
from .engine.timelines import predict
from .engine.ar import SKIN_AR


def _clean(routine):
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


def summary(uid, today=None):
    con = get_db()
    prof, r = tracking.get_profile(con, uid), tracking.get_routine(con, uid)
    if not prof:
        return None
    if not r:
        return {"progress": None, "goals": [], "actions": [{"label": "جهّز روتينك", "icon": "sparkle",
                                                          "url": url_for("skincare.home")}],
                "cards": [{"title": "العناية بالبشرة", "icon": "sparkle", "headline": "", "stats": [], "chart": None,
                           "empty": {"text": "اختار منتجاتك ونجهزلك روتين الصبح والليل.", "cta": "جهّز روتينك",
                                     "url": url_for("skincare.products")},
                           "link": url_for("skincare.home")}]}
    today = today or date.today()
    routine = _clean(r["routine"])
    totals = {per: {it["step_key"] for it in steps_for(routine, per)} for per in ("AM", "PM")}
    ck = tracking.get_checkins(con, uid, totals)
    st = tracking.stats(ck, r["start"], today)
    c = ck.get(today) or {}
    progress = round(100 * (c.get("am", 0) + c.get("pm", 0)) / 2)
    grid = st["grid"]
    chart = None
    if any(x["pct"] for x in grid):
        chart = {"type": "bar", "labels": [x["day"].isoformat()[5:] for x in grid], "unit": "%",
                 "series": [{"name": "الالتزام اليومي", "data": [x["pct"] if x["active"] else 0 for x in grid]}]}
    preds = predict(prof["profile"].get("concerns", []), targeted_concerns(routine), ck, r["start"], today)
    goals = [{"title": f"تحسّن {p['name']}", "pct": p["progress_pct"],
              "detail": f"المدة المعتادة {p['min_weeks']}–{p['max_weeks']} أسابيع التزام",
              "link": url_for("skincare.track")} for p in preds if p.get("targeted")][:2]
    card = {
        "title": "العناية بالبشرة", "icon": "sparkle",
        "headline": f"بشرة {SKIN_AR.get(prof['profile'].get('skin_type'), '')} · اليوم {st['days_since_start']} من الروتين",
        "stats": [{"label": "روتين الصبح", "value": round(100 * c.get("am", 0)), "unit": "%"},
                  {"label": "روتين الليل", "value": round(100 * c.get("pm", 0)), "unit": "%"},
                  {"label": "التزام 7 أيام", "value": st["adh7"], "unit": "%"},
                  {"label": "أيام متتالية", "value": st["streak"], "unit": "يوم"}],
        "chart": chart,
        "empty": None if chart else {"text": "علّم على خطوات روتينك كل يوم عشان تشوف التزامك.", "cta": "سجل روتين النهارده",
                                     "url": url_for("skincare.home")},
        "link": url_for("skincare.home"),
    }
    return {"progress": progress, "progress_label": "روتين الصبح والليل", "cards": [card], "goals": goals,
            "actions": [{"label": "روتين النهارده", "icon": "sparkle", "url": url_for("skincare.home")}]}


def cleanup(con, uid):
    for t in ("sk_profiles", "sk_routines2", "sk_steps_done", "sk_ratings"):
        con.execute(f"DELETE FROM {t} WHERE user_id=?", (uid,))


# ---------------------------------------------------------------- dashboard v2
def _state(uid):
    con = get_db()
    prof, r = tracking.get_profile(con, uid), tracking.get_routine(con, uid)
    if not prof or not r:
        return None
    routine = _clean(r["routine"])
    totals = {per: {it["step_key"] for it in steps_for(routine, per)} for per in ("AM", "PM")}
    return con, routine, totals, r


def widgets(uid):
    st = _state(uid)
    if not st:
        return []
    con, routine, totals, r = st
    from .engine.ar import STEP_AR
    today = date.today()
    periods = []
    for per, name, art in (("AM", "روتين الصبح", "sun"), ("PM", "روتين الليل", "moon")):
        done = tracking.done_steps(con, uid, today, per.lower())
        steps = [it for it in steps_for(routine, per)]
        periods.append({"key": per, "name": name, "art": art, "total": len(steps),
                        "done": len([s for s in steps if s["step_key"] in done]),
                        "steps": [{"name": STEP_AR.get(s["step_key"], s["step_key"]), "key": s["step_key"],
                                   "done": s["step_key"] in done} for s in steps]})
    return [{"kind": "routine", "key": "routine", "title": "روتين البشرة", "art": "bottle", "tint": "skincare",
             "periods": periods, "day": today.isoformat(), "link": url_for("skincare.home")}]


def plan(uid):
    st = _state(uid)
    if not st:
        return []
    con, routine, totals, r = st
    today = date.today()
    items = []
    for per, text in (("AM", "روتين البشرة الصبح"), ("PM", "روتين البشرة بالليل")):
        if totals[per]:
            done = tracking.done_steps(con, uid, today, per.lower())
            items.append({"text": text, "done": totals[per] <= done, "url": url_for("skincare.home")})
    return items


METRICS = [{"key": "adherence", "label": "روتين البشرة", "unit": "%", "kind": "bar"}]


def series(uid, key, start, end):
    st = _state(uid)
    if not st or key != "adherence":
        return {}
    con, routine, totals, r = st
    ck = tracking.get_checkins(con, uid, totals)
    out = {}
    for d, c in ck.items():
        iso = d.isoformat()
        if start <= iso <= end:
            out[iso] = round(100 * (c.get("am", 0) + c.get("pm", 0)) / 2)
    return out


def target(uid, key):
    return None
