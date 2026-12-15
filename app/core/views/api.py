"""Versioned JSON API (/api/v1) for a future mobile app.

The modules already expose JSON endpoints under /<module>/api/...; this blueprint adds the
platform-level ones: who am I, the shared profile, enabled sections and the aggregated dashboard.
Authentication is the same session cookie the web app uses; a token scheme can be added here
without touching the modules.
"""
from flask import Blueprint, g, jsonify, request, session

from .. import models
from ..auth import clean_password, clean_username, login_required, start_session
from ..registry import registry
from .dashboard import collect

bp = Blueprint("api", __name__, url_prefix="/api/v1")


def _me():
    uid = g.user["id"]
    return {"id": uid, "username": g.user["username"], "display_name": g.user["display_name"],
            "onboarded": bool(g.user["onboarded"]), "profile": models.profile(uid),
            "goals": models.goals(uid), "sections": sorted(models.enabled_modules(uid)),
            "csrf_token": session.get("csrf")}


@bp.get("/health")
def health():
    return jsonify({"ok": True, "modules": [m.key for m in registry.modules]})


@bp.post("/auth/login")
def login():
    data = request.get_json(silent=True) or {}
    user = models.user_by_username(str(data.get("username", "")).strip())
    if not models.verify_password(user, str(data.get("password", ""))):
        return jsonify({"error": "اسم المستخدم أو كلمة السر غلط"}), 401
    start_session(user["id"])
    g.user = models.user_by_id(user["id"])
    return jsonify(_me())


@bp.post("/auth/register")
def register():
    data = request.get_json(silent=True) or {}
    try:
        username = clean_username(data.get("username"))
        password = clean_password(str(data.get("password", "")))
        name = str(data.get("display_name", "")).strip()[:60]
        if len(name) < 2:
            raise ValueError("اكتب اسمك")
        if models.user_by_username(username):
            raise ValueError("اسم المستخدم مستخدم قبل كده")
    except ValueError as e:
        return jsonify({"error": str(e)}), 400
    uid = models.create_user(username, password, name)
    start_session(uid)
    g.user = models.user_by_id(uid)
    return jsonify(_me()), 201


@bp.get("/me")
@login_required
def me():
    return jsonify(_me())


@bp.get("/modules")
@login_required
def modules():
    uid = g.user["id"]
    return jsonify([{"key": m.key, "title": m.title, "section": m.parent or m.key,
                     "enabled": models.module_state(uid, m.parent or m.key)["enabled"],
                     "setup_done": m.is_setup_done(uid), "base_url": m.url_prefix}
                    for m in registry.modules])


@bp.get("/dashboard")
@login_required
def dashboard():
    return jsonify({"summaries": collect(g.user["id"]),
                    "activity": models.recent_activity(g.user["id"], 20)})
