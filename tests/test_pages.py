"""Every page of every section renders for a fully set-up user, with CSRF fields filled and no route clashes."""
import re
import subprocess
import sys
from pathlib import Path

from conftest import text

ROOT = Path(__file__).resolve().parent.parent


def test_no_duplicate_routes(app):
    seen = {}
    for rule in app.url_map.iter_rules():
        for method in rule.methods - {"HEAD", "OPTIONS"}:
            key = (rule.rule, method)
            assert key not in seen, f"route clash {key}: {seen[key]} / {rule.endpoint}"
            seen[key] = rule.endpoint


def test_demo_account_every_page(app, client, monkeypatch):
    import os
    env = {**os.environ, "GLOWUP_DATA": os.environ["GLOWUP_DATA"], "GLOWUP_NO_WARM": "1"}
    subprocess.run([sys.executable, "-W", "ignore", str(ROOT / "scripts" / "seed_demo.py")], cwd=ROOT, env=env, check=True)
    client.get("/login")
    assert client.post("/login", {"username": "demo", "password": "demo12345"}).status_code == 302
    pages = ["/dashboard", "/account/profile", "/account/settings",
             "/nutrition/", "/nutrition/food", "/nutrition/workout", "/nutrition/stats", "/nutrition/settings",
             "/nutrition/profile", "/nutrition/data", "/nutrition/plan", "/nutrition/prefs", "/nutrition/find?kcal=500",
             "/health/", "/skincare/", "/skincare/routine", "/skincare/track", "/skincare/products", "/skincare/setup",
             "/skincare/quiz", "/skincare/check", "/finance/", "/finance/setup", "/lifestyle/", "/lifestyle/setup"]
    for url in pages:
        r = client.get(url)
        assert r.status_code in (200, 302), (url, r.status_code)
        if r.status_code == 200:
            html = text(r)
            assert 'name="csrf" value=""' not in html, url
            assert "Traceback" not in html, url
    for url in ["/finance/api/analytics", "/finance/api/monthly-summary", "/lifestyle/api/dashboard",
                "/lifestyle/api/reports/weekly", "/nutrition/api/reminder", "/health/api/state", "/api/v1/dashboard"]:
        assert client.get(url).status_code == 200, url


def test_static_assets_exist(app):
    with app.test_client() as c:
        for url in ["/static/css/glowup.css", "/static/js/glowup.js", "/static/js/dashboard.js",
                    "/static/js/vendor/chart.umd.min.js", "/static/images/favicon.svg"] + \
                   [f"/static/css/modules/{m}.css" for m in ("nutrition", "health", "skincare", "finance", "lifestyle")] + \
                   [f"/static/js/modules/{m}.js" for m in ("nutrition", "health", "finance", "lifestyle")]:
            assert c.get(url).status_code == 200, url
