"""Profile, settings, enabling/disabling sections, password, account deletion."""
from flask import Blueprint, current_app, flash, g, redirect, render_template, request, session, url_for

from .. import models
from ..auth import clean_password, onboarded_required, login_required
from ..registry import registry
from ..utilities import optional_float, safe_next, to_float

bp = Blueprint("account", __name__, url_prefix="/account")


@bp.route("/profile", methods=["GET", "POST"])
@onboarded_required
def profile():
    uid = g.user["id"]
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
        else:
            models.update_user(uid, display_name=name)
            models.update_profile(uid, age=age, gender=gender, height_cm=height, weight_kg=weight,
                                  activity_level=activity)
            models.set_goals(uid, f.getlist("goals"))
            models.record(uid, "core", "حدّثت بياناتك الشخصية", "user", url_for("account.profile"))
            flash("اتحفظت بياناتك", "success")
            return redirect(url_for("account.profile"))
    return render_template("account/profile.html", p=models.profile(uid), genders=models.GENDERS,
                           levels=models.ACTIVITY_LEVELS, goals=models.GENERAL_GOALS,
                           chosen_goals=set(models.goals(uid)))


@bp.route("/settings")
@onboarded_required
def settings():
    uid = g.user["id"]
    states = {m.key: models.module_state(uid, m.key) for m in registry.sections}
    return render_template("account/settings.html", states=states,
                           prefs=models.preferences(uid), data_dir=current_app.config["DATA_DIR"])


@bp.post("/theme")
@login_required
def theme():
    models.set_preference(g.user["id"], theme=request.form.get("theme"))
    if request.headers.get("X-Requested-With") == "fetch":
        return {"ok": True}
    return redirect(safe_next(request.form.get("next"), url_for("account.settings")))


@bp.post("/sections")
@onboarded_required
def sections():
    uid = g.user["id"]
    picked = set(request.form.getlist("sections"))
    if not picked:
        flash("لازم يفضل قسم واحد على الأقل مفعّل", "error")
        return redirect(url_for("account.settings"))
    for m in registry.sections:
        models.set_module(uid, m.key, enabled=m.key in picked)
    flash("اتحفظت الأقسام. البيانات القديمة لأي قسم بتفضل محفوظة لو رجعت فعّلته.", "success")
    return redirect(url_for("account.settings"))


@bp.route("/enable/<key>", methods=["GET", "POST"])
@onboarded_required
def enable_module(key):
    m = registry.get(key)
    if not m or not m.is_section:
        return redirect(url_for("dashboard.home"))
    if request.method == "POST":
        models.set_module(g.user["id"], key, enabled=True)
        models.record(g.user["id"], key, f"فعّلت قسم {m.title}", m.icon)
        return redirect(safe_next(request.form.get("next"), url_for(m.home_endpoint)))
    return render_template("account/enable.html", m=m, next=request.args.get("next", ""))


@bp.post("/password")
@onboarded_required
def password():
    if not models.verify_password(g.user, request.form.get("current", "")):
        flash("كلمة السر الحالية غلط", "error")
    else:
        try:
            new = clean_password(request.form.get("new", ""))
            if new != request.form.get("confirm", ""):
                raise ValueError("كلمتين السر الجداد مش زي بعض")
        except ValueError as e:
            flash(str(e), "error")
        else:
            models.set_password(g.user["id"], new)
            flash("اتغيرت كلمة السر", "success")
    return redirect(url_for("account.settings"))


@bp.post("/delete")
@onboarded_required
def delete():
    if request.form.get("confirm_text", "").strip() != g.user["username"] or \
            not models.verify_password(g.user, request.form.get("password", "")):
        flash("لتأكيد المسح اكتب اسم المستخدم وكلمة السر صح", "error")
        return redirect(url_for("account.settings"))
    models.delete_user(g.user["id"], [m.cleanup for m in registry.modules if m.cleanup])
    session.clear()
    flash("اتمسح حسابك وكل بياناته", "success")
    return redirect(url_for("auth.login"))


@bp.post("/onboarding/redo")
@onboarded_required
def redo_onboarding():
    session["onboarding"] = True
    return redirect(url_for("onboarding.start"))


# ---------------------------------------------------------------- phone: notifications + step counter
@bp.route("/phone", methods=["GET", "POST"])
@login_required
def phone():
    from .. import notify
    from ...mobile_hooks import phone_steps_on, set_phone_steps
    uid = g.user["id"]
    if request.method == "POST":
        notify.save_settings(uid, request.form)
        if current_app.config.get("ANDROID"):
            set_phone_steps(uid, request.form.get("phone_steps") == "1")
        flash("اتحفظت إعدادات الموبايل")
        return redirect(url_for("account.phone"))
    preview = [dict(title=r["title"], body=r["body"], cat=notify.CATEGORIES[r["cat"]][0])
               for r in notify.preview(uid)][:4]
    return render_template("account/phone.html", s=notify.settings(uid), cats=notify.CATEGORIES,
                           steps_on=phone_steps_on(uid), preview=preview)
