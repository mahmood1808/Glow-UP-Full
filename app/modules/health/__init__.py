"""Health risk module (original project: glow-up-app الصحة). Its own section since v1.1 (was inside Nutrition & Fitness)."""
from ...core.registry import ModuleSpec


def _blueprint():
    from .routes import create_blueprint
    return create_blueprint()


def _summary(uid):
    from .services import summary
    return summary(uid)


def _schema(con):
    from .routes import init_schema
    init_schema(con)


def _cleanup(con, uid):
    from .services import cleanup
    cleanup(con, uid)


MODULE = ModuleSpec(
    key="health", title="الصحة", short="صحة", icon="heart", tint="health",
    description="تقدير خطر السكر والقلب والضغط، وقراءات البيت",
    setup_blurb="خطر السكر والقلب والضغط وقراءات البيت",
    blueprint_factory=_blueprint, url_prefix="/health", home_endpoint="health.home",
    summary=_summary, init_schema=_schema, cleanup=_cleanup,
    tabs=[],
)
