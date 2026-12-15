"""Onboarding: general questions once, then each chosen section asks its own questions (its setup page)."""
from flask import Blueprint, flash, g, redirect, render_template, request, session, url_for

from .. import models
from ..auth import login_required
from ..registry import registry
from ..utilities import optional_float, to_float

bp = Blueprint("onboarding", __name__, url_prefix="/onboarding")


def steps_for(uid):
    """The visible step list: 2 general steps + one per chosen section that has its own setup."""
    chosen = models.enabled_modules(uid)
    out = [("info", "عنك"), ("goals", "أهدافك")]
    for m in registry.sections:
        if m.key in chosen and m.setup_endpoint:
            out.append((m.key, m.title))
    return out


@bp.app_context_processor
def onboarding_context():
    if not g.get("user") or not session.get("onboarding"):
        return {}
    return dict(onboarding_steps=steps_for(g.user["id"]))


@bp.route("/", methods=["GET", "POST"])
@login_required
def start():
    session["onboarding"] = True
    uid = g.user["id"]
    p = models.profile(uid)
    if request.method == "POST":
        f = request.form
        try:
            name = (f.get("display_name") or "").strip()[:60]
            if len(name) < 2:
                raise ValueError("اكتب اسمك")
            age = int(to_float(f.get("age"), 13, 100, "السن"))
            gender = f.get("gender")
            if gender not in models.GENDERS:
                raise ValueError("اختار النوع")
            height = optional_float(f.get("height_cm"), 120, 230, "الطول")
            weight = optional_float(f.get("weight_kg"), 30, 300, "الوزن")
            activity = f.get("activity_level") if f.get("activity_level") in models.ACTIVITY_LEVELS else None
        except ValueError as e:
            flash(str(e), "error")
            p = {**p, **{k: f.get(k) for k in models.PROFILE_FIELDS}}
        else:
            models.update_user(uid, display_name=name)
            models.update_profile(uid, age=age, gender=gender, height_cm=height, weight_kg=weight,
                                  activity_level=activity)
            models.save_answers(uid, "general", dict(age=age, gender=gender, height_cm=height,
                                                     weight_kg=weight, activity_level=activity))
            return redirect(url_for("onboarding.goals"))
    return render_template("onboarding/info.html", p=p, step="info",
                           genders=models.GENDERS, levels=models.ACTIVITY_LEVELS)


@bp.route("/goals", methods=["GET", "POST"])
@login_required
def goals():
    session["onboarding"] = True
    uid = g.user["id"]
    if request.method == "POST":
        picked = [k for k in request.form.getlist("sections") if registry.get(k) and registry.get(k).is_section]
        if not picked:
            flash("اختار قسم واحد على الأقل، وتقدر تضيف الباقي بعدين من الإعدادات", "error")
        else:
            models.set_goals(uid, request.form.getlist("goals"))
            for m in registry.sections:
                models.set_module(uid, m.key, enabled=m.key in picked)
            models.save_answers(uid, "goals", dict(goals=request.form.getlist("goals"), sections=picked))
            session["skipped"] = []
            return redirect(url_for("onboarding.next_setup"))
    chosen_goals = set(models.goals(uid))
    chosen = models.enabled_modules(uid) or {m.key for m in registry.sections}
    return render_template("onboarding/goals.html", step="goals", goals=models.GENERAL_GOALS,
                           chosen_goals=chosen_goals, chosen=chosen)


@bp.route("/next")
@login_required
def next_setup():
    uid = g.user["id"]
    skipped = set(session.get("skipped", []))
    for m in registry.sections:
        if not models.module_state(uid, m.key)["enabled"] or not m.setup_endpoint or m.key in skipped:
            continue
        if not m.is_setup_done(uid):
            return redirect(url_for(m.setup_endpoint))
        models.set_module(uid, m.key, setup_done=True)
    models.update_user(uid, onboarded=1)
    session.pop("onboarding", None)
    session.pop("skipped", None)
    return redirect(url_for("onboarding.done"))


@bp.post("/skip/<key>")
@login_required
def skip(key):
    skipped = set(session.get("skipped", []))
    skipped.add(key)
    session["skipped"] = sorted(skipped)
    return redirect(url_for("onboarding.next_setup"))


@bp.route("/done")
@login_required
def done():
    uid = g.user["id"]
    sections = [m for m in registry.sections if models.module_state(uid, m.key)["enabled"]]
    ready = {m.key: m.is_setup_done(uid) for m in sections}
    return render_template("onboarding/done.html", sections=sections, ready=ready)
