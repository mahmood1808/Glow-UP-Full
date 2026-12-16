"""Lifestyle & Daily Habits module (original project: Mind Garden)."""
from ...core.registry import ModuleSpec


def _blueprint():
    from .routes import create_blueprint
    return create_blueprint()


def _setup_done(uid):
    from .routes import is_setup_done
    return is_setup_done(uid)


def _summary(uid):
    from .services import summary
    return summary(uid)


def _schema(con):
    from .engine.db import init
    init(con)


def _cleanup(con, uid):
    from .services import cleanup
    cleanup(con, uid)


MODULE = ModuleSpec(
    key="lifestyle", title="العادات ونمط الحياة", short="عاداتي", icon="leaf", tint="lifestyle",
    description="نومك وعاداتك ومهامك وأهدافك وإنتاجيتك",
    setup_blurb="نومك وعاداتك ومهامك وإنتاجيتك",
    blueprint_factory=_blueprint, url_prefix="/lifestyle", home_endpoint="lifestyle.home",
    setup_endpoint="lifestyle.setup", is_setup_done=_setup_done, summary=_summary,
    init_schema=_schema, cleanup=_cleanup,
    tabs=[("lifestyle.home#dashboard", "نظرة عامة", "home", ()),
          ("lifestyle.home#sleep", "النوم واليوم", "bed", ()),
          ("lifestyle.home#habits", "العادات", "check", ()),
          ("lifestyle.home#tasks", "المهام", "task", ()),
          ("lifestyle.home#goals", "الأهداف", "target", ()),
          ("lifestyle.home#analytics", "الإنتاجية", "chart", ()),
          ("lifestyle.home#predictions", "توقعات الذكاء", "brain", ()),
          ("lifestyle.home#report", "التقرير الأسبوعي", "list", ()),
          ("lifestyle.home#profile", "بياناتي", "user", ())],
)
