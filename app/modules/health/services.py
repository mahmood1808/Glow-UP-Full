"""Dashboard summary for the health module (reads the saved per-user state)."""
from flask import url_for

from .routes import load_state

LEVEL_AR = {"low": "منخفض", "medium": "متوسط", "high": "مرتفع"}
NAMES = (("diabetes", "السكر"), ("heart", "القلب"), ("hypertension", "الضغط"))


BP_LEVEL = {"low_bp": "medium", "normal": "low", "elevated": "medium", "high_stage1": "medium",
            "high_stage2": "high", "crisis": "high"}
HOME_BP = {"indicative_high": "high", "borderline": "medium", "normal": "low"}
HOME_GLU = {"diabetes_range": "high", "prediabetes_range": "medium", "normal": "low"}


def _level(resp):
    """Same rule as resultLevel() in the page."""
    if not isinstance(resp, dict):
        return None
    if resp.get("source") == "home_bp":
        return HOME_BP.get(resp.get("verdict"))
    if resp.get("source") == "home_glucose":
        return HOME_GLU.get(resp.get("verdict"))
    if resp.get("method") == "measured":
        return BP_LEVEL.get(resp.get("category"))
    return resp.get("level")


def summary(uid):
    state = load_state(uid)
    results = state.get("results") or {}
    history = [h for h in state.get("history") or [] if isinstance(h, dict) and "score" in h]
    stats = []
    for key, name in NAMES:
        items = results.get(key) or []
        level = _level(items[-1].get("resp")) if items and isinstance(items[-1], dict) else None
        stats.append({"label": f"خطر {name}", "value": LEVEL_AR.get(level, "—"), "unit": ""})
    if history:
        stats.append({"label": "مؤشر Glow Up", "value": history[-1]["score"], "unit": "/ 100"})
    chart = None
    if len(history) >= 2:
        chart = {"type": "line", "labels": [h["date"][5:] for h in history], "unit": "",
                 "series": [{"name": "مؤشر Glow Up", "data": [h["score"] for h in history]}]}
    anything = any(results.get(k) for k, _ in NAMES) or history
    card = {
        "title": "الصحة", "icon": "heart",
        "headline": "آخر تقديرات الخطر من بياناتك (للتوعية، مش تشخيص)." if anything
        else "اعرف تقدير خطر السكر والقلب والضغط في دقيقتين.",
        "stats": stats if anything else [], "chart": chart,
        "empty": None if anything else {"text": "جاوب على أسئلة بسيطة واعرف مؤشراتك.", "cta": "ابدأ الفحص",
                                        "url": url_for("health.home")},
        "link": url_for("health.home"),
    }
    return {"progress": None, "cards": [card], "goals": [],
            "actions": [{"label": "فحص صحي", "icon": "heart", "url": url_for("health.home")}]}


def cleanup(con, uid):
    con.execute("DELETE FROM hl_state WHERE user_id=?", (uid,))


# ---------------------------------------------------------------- dashboard v2
def widgets(uid):
    state = load_state(uid)
    results = state.get("results") or {}
    rows = []
    for key, name in NAMES:
        items = results.get(key) or []
        level = _level(items[-1].get("resp")) if items and isinstance(items[-1], dict) else None
        if level:
            rows.append({"label": name, "level": level, "text": LEVEL_AR[level]})
    if not rows:
        return []
    return [{"kind": "health", "key": "health", "title": "مؤشراتك الصحية", "art": "heart", "tint": "health",
             "rows": rows, "link": url_for("health.home")}]
