"""Nutrition & Fitness module (original project: glowup_v18)."""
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


def _cleanup(con, uid):
    from .services import cleanup
    cleanup(con, uid)


def _schema(con):
    from .engine import db
    db.init(con)


MODULE = ModuleSpec(
    key="nutrition", title="التغذية واللياقة", short="لياقة", icon="bowl", tint="nutrition",
    description="أكلك وتمرينك ووزنك وخطواتك ومياهك",
    setup_blurb="سعراتك وأكلك وتمرينك ووزنك وفحوصات الصحة",
    blueprint_factory=_blueprint, url_prefix="/nutrition", home_endpoint="nutrition.today",
    setup_endpoint="nutrition.profile", is_setup_done=_setup_done, summary=_summary,
    init_schema=_schema, cleanup=_cleanup,
    open_endpoints=("nutrition.data_page", "nutrition.export_backup", "nutrition.restore_backup"),
    tabs=[("nutrition.today", "يومي", "today", ("nutrition.today",)),
          ("nutrition.food_page", "الأكل", "bowl", ("nutrition.food_page", "nutrition.find_page", "nutrition.prefs_page")),
          ("nutrition.workout_page", "التمرين", "dumbbell", ("nutrition.workout_page", "nutrition.routine_page")),
          ("nutrition.statistics", "الإحصائيات", "chart", ("nutrition.statistics",)),
          ("nutrition.settings", "الخطة والإعدادات", "gear",
           ("nutrition.settings", "nutrition.profile", "nutrition.data_page", "nutrition.diet_plan"))],
)
