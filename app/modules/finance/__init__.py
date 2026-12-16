"""Personal Finance module (original project: glowup-finance)."""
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
    from .routes import init_schema
    init_schema(con)


def _cleanup(con, uid):
    from .services import cleanup
    cleanup(con, uid)


MODULE = ModuleSpec(
    key="finance", title="الإدارة المالية", short="الفلوس", icon="wallet", tint="finance",
    description="دخلك ومصروفاتك والتزاماتك وأهداف الادخار",
    setup_blurb="دخلك وميزانيتك وأهداف الادخار",
    blueprint_factory=_blueprint, url_prefix="/finance", home_endpoint="finance.home",
    setup_endpoint="finance.setup", is_setup_done=_setup_done, summary=_summary,
    init_schema=_schema, cleanup=_cleanup,
    tabs=[],
)
