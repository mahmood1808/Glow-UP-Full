"""GlowUp application factory."""
import logging

from flask import Flask, g, jsonify, render_template, request, session

from .config import Config


def create_app(test_config=None):
    app = Flask(__name__)
    app.config.update(Config().as_dict())
    app.config.update(test_config or {})
    app.json.ensure_ascii = False
    logging.getLogger("werkzeug").setLevel(logging.WARNING)

    from .core import auth, database, models, utilities
    from .core.registry import registry
    from .modules import load_modules

    load_modules()
    database.init_app(app, registry.modules)

    from . import mobile_hooks
    app.before_request(mobile_hooks.check_app_token)
    app.before_request(auth.load_user)
    app.before_request(mobile_hooks.track_active_user)
    app.before_request(auth.check_csrf)

    from .core.views import account, api, dashboard, onboarding
    for bp in (auth.bp, onboarding.bp, dashboard.bp, account.bp, api.bp):
        app.register_blueprint(bp)
    for spec in registry.modules:
        app.register_blueprint(spec.blueprint_factory(), url_prefix=spec.url_prefix)

    app.jinja_env.filters.update(num=utilities.fmt_num, date_ar=utilities.date_ar,
                                 since=utilities.since_ar)

    @app.context_processor
    def shell_context():
        user = g.get("user")
        enabled = models.enabled_modules(user["id"]) if user else set()
        prefs = models.preferences(user["id"]) if user else {"theme": "auto"}
        return dict(registry=registry, enabled_sections=[m for m in registry.sections if m.key in enabled],
                    csrf_token=session.get("csrf", ""), theme=prefs["theme"],
                    app_version=app.config["VERSION"], current_section=g.get("section"), photo=utilities.photo,
                    app_mode=app.config.get("ANDROID", False),
                    phone_steps=mobile_hooks.phone_steps_on(user["id"]) if user and app.config.get("ANDROID") else False)

    def wants_json():
        return request.path.startswith("/api/") or "/api/" in request.path or request.is_json

    @app.errorhandler(400)
    def bad_request(e):
        if wants_json():
            return jsonify({"error": getattr(e, "description", "طلب غير صحيح")}), 400
        return render_template("errors/error.html", code=400, title="الطلب ده مش صحيح",
                               text=getattr(e, "description", "")), 400

    @app.errorhandler(403)
    def forbidden(e):
        if wants_json():
            return jsonify({"error": "مش مسموح"}), 403
        return render_template("errors/error.html", code=403, title="الصفحة دي مش متاحة ليك",
                               text="لو شايف إن ده غلط، ارجع للرئيسية وجرب تاني."), 403

    @app.errorhandler(404)
    def not_found(e):
        if wants_json():
            return jsonify({"error": "مش موجود"}), 404
        return render_template("errors/error.html", code=404, title="الصفحة دي مش موجودة",
                               text="ممكن الرابط اتغير أو العنصر اتمسح."), 404

    @app.errorhandler(500)
    def server_error(e):
        if wants_json():
            return jsonify({"error": "حصل خطأ في السيرفر. جرب تاني بعد شوية."}), 500
        return render_template("errors/error.html", code=500, title="حصل خطأ عندنا",
                               text="اتسجل الخطأ في نافذة التشغيل. حدّث الصفحة وجرب تاني."), 500

    return app
