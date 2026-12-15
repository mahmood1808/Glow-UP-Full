"""Authentication (one account for the whole platform) + CSRF protection + login rate limit."""
import re
import secrets
import time
from functools import wraps

from flask import (Blueprint, abort, flash, g, jsonify, redirect, render_template, request, session,
                   url_for)

from . import models
from .utilities import safe_next

bp = Blueprint("auth", __name__)

USERNAME_RE = re.compile(r"[A-Za-z0-9_.\-؀-ۿ]{3,30}")
FAILED = {}                      # "username|ip" -> times of recent wrong passwords
MAX_TRIES, WINDOW = 5, 300
# JSON login for API clients: they get the token afterwards from /api/v1/me
CSRF_EXEMPT = {"/api/v1/auth/login", "/api/v1/auth/register"}


# ------------------------------------------------------------------ request hooks
def load_user():
    g.user = None
    uid = session.get("uid")
    if uid is not None:
        g.user = models.user_by_id(uid)
        if g.user is None:
            session.clear()
    if "csrf" not in session:
        session["csrf"] = secrets.token_hex(16)


def check_csrf():
    """Every state-changing request needs the session token, as a form field or an X-CSRF-Token header."""
    if request.method in ("GET", "HEAD", "OPTIONS") or request.path in CSRF_EXEMPT:
        return None
    sent = request.form.get("csrf") or request.headers.get("X-CSRF-Token") or ""
    if not secrets.compare_digest(sent.encode(), session.get("csrf", "").encode()):
        if request.is_json or request.path.split("/")[2:3] == ["api"] or request.path.startswith("/api/"):
            return jsonify({"error": "انتهت صلاحية الصفحة. حدّث الصفحة وجرب تاني.", "code": "csrf"}), 400
        abort(400, "انتهت صلاحية الصفحة. حدّث الصفحة وجرب تاني.")
    return None


def login_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if not g.user:
            if request.path.startswith("/api/"):
                return jsonify({"error": "سجل دخولك الأول", "code": "auth"}), 401
            return redirect(url_for("auth.login", next=request.full_path))
        return view(*args, **kwargs)
    return wrapped


def onboarded_required(view):
    @login_required
    @wraps(view)
    def wrapped(*args, **kwargs):
        if not g.user["onboarded"]:
            return redirect(url_for("onboarding.start"))
        return view(*args, **kwargs)
    return wrapped


def start_session(uid, remember=True):
    csrf = session.get("csrf")
    session.clear()
    session["uid"] = uid
    session["csrf"] = csrf or secrets.token_hex(16)
    session.permanent = remember
    models.touch_login(uid)


# ------------------------------------------------------------------ validation
def clean_username(raw):
    name = (raw or "").strip()
    if not USERNAME_RE.fullmatch(name):
        raise ValueError("اسم المستخدم من 3 لـ 30 حرف: حروف أو أرقام أو _ . - من غير مسافات")
    return name


def clean_password(raw):
    if len(raw or "") < 8:
        raise ValueError("كلمة السر لازم تكون 8 حروف أو أرقام على الأقل")
    if len(raw) > 200:
        raise ValueError("كلمة السر طويلة جدًا")
    return raw


# ------------------------------------------------------------------ views
@bp.route("/welcome")
def welcome():
    if g.user:
        return redirect(url_for("dashboard.home"))
    return render_template("auth/welcome.html")


@bp.route("/register", methods=["GET", "POST"])
def register():
    if g.user:
        return redirect(url_for("dashboard.home"))
    form = {}
    if request.method == "POST":
        form = request.form
        try:
            name = (form.get("display_name") or "").strip()[:60]
            if len(name) < 2:
                raise ValueError("اكتب اسمك (حرفين على الأقل)")
            username = clean_username(form.get("username"))
            password = clean_password(form.get("password", ""))
            if password != form.get("confirm", ""):
                raise ValueError("كلمتين السر مش زي بعض")
            if models.user_by_username(username):
                raise ValueError("اسم المستخدم ده مستخدم قبل كده، اختار اسم تاني")
        except ValueError as e:
            flash(str(e), "error")
        else:
            uid = models.create_user(username, password, name)
            start_session(uid)
            session["onboarding"] = True
            return redirect(url_for("onboarding.start"))
    return render_template("auth/register.html", form=form)


@bp.route("/login", methods=["GET", "POST"])
def login():
    if g.user:
        return redirect(url_for("dashboard.home"))
    if request.method == "POST":
        username = (request.form.get("username") or "").strip()
        key = f"{username.lower()}|{request.remote_addr}"
        now = time.time()
        recent = [t for t in FAILED.get(key, []) if now - t < WINDOW]
        FAILED[key] = recent
        if len(recent) >= MAX_TRIES:
            flash("محاولات كتير غلط. استنى 5 دقايق وجرب تاني.", "error")
        else:
            user = models.user_by_username(username)
            if models.verify_password(user, request.form.get("password", "")):
                FAILED.pop(key, None)
                start_session(user["id"], remember=bool(request.form.get("remember", "1")))
                if not user["onboarded"]:
                    session["onboarding"] = True
                    return redirect(url_for("onboarding.start"))
                return redirect(safe_next(request.args.get("next"), url_for("dashboard.home")))
            recent.append(now)
            flash("اسم المستخدم أو كلمة السر غلط", "error")
    return render_template("auth/login.html")


@bp.post("/logout")
def logout():
    from .registry import logout_hooks
    for hook in logout_hooks:
        try:
            hook()
        except Exception:        # noqa: BLE001 - logging out must always work
            pass
    session.clear()
    flash("خرجت من حسابك. نشوفك قريب!", "success")
    return redirect(url_for("auth.login"))
