"""Phone build: the app must run with only Flask + numpy + pandas (no scikit-learn / joblib / xgboost on the
phone), the local server must refuse requests without the app token, and the notification bridge must work."""
import subprocess
import sys
import textwrap
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

SCRIPT = textwrap.dedent(r'''
    import sys, json, tempfile, urllib.request, urllib.error
    for name in ("sklearn", "joblib", "xgboost", "scipy"):
        sys.modules[name] = None                      # importing them now raises ImportError, like on the phone
    sys.path.insert(0, ROOT); sys.path.insert(0, ROOT + "/android/app/src/main/python")
    import glowup_mobile as gm
    data = tempfile.mkdtemp()
    port = gm.start(data, "tok123")
    base = f"http://127.0.0.1:{port}"
    try:
        urllib.request.urlopen(base + "/login"); print("NO-TOKEN-ALLOWED")
    except urllib.error.HTTPError as e:
        print("no token ->", e.code)
    req = urllib.request.Request(base + "/login", headers={"Cookie": "gu_app=tok123"})
    print("token ->", urllib.request.urlopen(req).status)

    app = gm.get_app(data)
    sys.path.insert(0, ROOT + "/tests")
    from conftest import Client
    c = Client(app); c.c.set_cookie("gu_app", "tok123")
    c.register(username="phone")
    c.onboard(("nutrition", "health", "skincare", "finance", "lifestyle"))
    for key in ("nutrition", "skincare", "finance", "lifestyle"):
        c.post(f"/onboarding/skip/{key}")
    c.get("/onboarding/next")
    c.post("/lifestyle/setup", {"chronotype": "evening", "occupation": "x"})
    pages = ["/dashboard", "/nutrition/", "/nutrition/workout", "/health/", "/skincare/", "/finance/", "/lifestyle/",
             "/account/phone", "/account/settings"]
    print("pages", [c.c.get(p, follow_redirects=True).status_code for p in pages])
    # models without scikit-learn / xgboost
    r = c.json("POST", "/lifestyle/api/predict/productivity", {"save": False, "features": {
        "sleep_hours": 8, "screen_time_hours": 3, "steps": 9000, "exercise_minutes": 30, "caffeine_mg": 100, "bedtime_num": 5}})
    print("productivity", r.status_code, r.get_json().get("label"))
    from app.modules.health.engine import health_models as hm
    print("diabetes", hm.predict_diabetes(45, "Male", 31.0, "Former")["level"])
    from app.modules.skincare.engine.recommender import NearestNeighbors
    print("knn", NearestNeighbors.__module__)
    # notification bridge
    print("tick", json.loads(gm.tick(data, "2026-12-15T14:10:00")))
    print("preview", len(json.loads(gm.preview(data, "2026-12-15T14:10:00"))))
    print("action", gm.action(data, "water_add"))
    print("goal", gm.steps_goal(data))
''')


def test_phone_build_runs_without_heavy_ml_libraries():
    out = subprocess.run([sys.executable, "-c", f"ROOT = {str(ROOT)!r}\n" + SCRIPT], capture_output=True, text=True,
                         timeout=300, env={"GLOWUP_NO_WARM": "1", "PATH": "/usr/bin:/bin", "HOME": "/tmp"})
    text = out.stdout + out.stderr
    assert out.returncode == 0, text
    assert "no token -> 403" in text and "token -> 200" in text
    assert "pages [200, 200, 200, 200, 200, 200, 200, 200, 200]" in text, text
    assert "productivity 200" in text and "diabetes" in text and "knn recommender" in text.replace("app.modules.skincare.engine.", "")
    assert "tick [" in text and "action اتسجلت" in text
