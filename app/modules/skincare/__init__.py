"""Skin Care module (original project: glowup البشرة)."""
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
    from .engine.tracking import SCHEMA
    con.executescript(SCHEMA)


def _cleanup(con, uid):
    from .services import cleanup
    cleanup(con, uid)


MODULE = ModuleSpec(
    key="skincare", title="العناية بالبشرة", short="البشرة", icon="sparkle", tint="skincare",
    description="روتين الصبح والليل، منتجاتك، ومتابعة بشرتك",
    setup_blurb="نوع بشرتك ومشاكلها وروتين مناسب ليها",
    blueprint_factory=_blueprint, url_prefix="/skincare", home_endpoint="skincare.home",
    setup_endpoint="skincare.setup", is_setup_done=_setup_done, summary=_summary,
    init_schema=_schema, cleanup=_cleanup, open_endpoints=("skincare.skin_quiz",),
    tabs=[("skincare.home", "النهارده", "home", ("skincare.home",)),
          ("skincare.routine", "روتيني", "list", ("skincare.routine", "skincare.build", "skincare.check")),
          ("skincare.track", "متابعتي", "chart", ("skincare.track",)),
          ("skincare.products", "منتجاتي", "bottle", ("skincare.products",)),
          ("skincare.setup", "بياناتي", "user", ("skincare.setup", "skincare.skin_quiz"))],
)
