"""iPhone build: GlowUp runs in-process (no server). Every request goes through glowup_ios.handle, the session
cookie survives a restart, changed files are reported for saving, and notifications are planned ahead."""
import subprocess
import sys
import textwrap
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

SCRIPT = textwrap.dedent(r'''
    import sys, json, tempfile, base64, re, urllib.parse, sqlite3
    for name in ("sklearn", "joblib", "xgboost", "scipy"):
        sys.modules[name] = None
    sys.path.insert(0, ROOT); sys.path.insert(0, ROOT + "/ios/GlowUp/Engine")
    import glowup_ios as gi
    data = tempfile.mkdtemp()
    gi.boot(data)
    body = lambda d: base64.b64encode(urllib.parse.urlencode(d, doseq=True).encode()).decode()
    form = {"Content-Type": "application/x-www-form-urlencoded"}
    page = lambda r: base64.b64decode(r["body"]).decode()

    r = gi.handle("GET", "/", follow=True)
    print("root", r["status"], r["url"])
    html = page(gi.handle("GET", "/register", follow=True))
    csrf = re.search(r'name="csrf" value="([^"]+)"', html).group(1)
    r = gi.handle("POST", "/register", form, body({"csrf": csrf, "display_name": "سارة", "username": "ios",
                                                   "password": "password123", "confirm": "password123"}))
    print("register", r["status"], r["headers"] and dict(r["headers"]).get("Location"))
    print("saved", sorted(p for p, _ in r["changed"])[:3])
    sys.path.insert(0, ROOT + "/tests")
    from conftest import Client
    c = Client(gi._app); c.c = gi._client
    c.onboard(("nutrition", "lifestyle"))
    for key in ("nutrition", "lifestyle"):
        c.post(f"/onboarding/skip/{key}")
    c.get("/onboarding/next")
    c.post("/lifestyle/setup", {"chronotype": "evening", "occupation": "x"})
    sys.path.insert(0, ROOT + "/tests"); from test_nutrition_v18 import PLAN
    c.post("/nutrition/profile", PLAN)
    r = gi.handle("GET", "/nutrition/food", follow=True)
    print("food", r["status"], r["url"], "html.app" in page(r) or 'class="app' in page(r))
    # a fetch() POST: the redirect is followed like a browser does
    csrf = re.search(r'name="csrf" value="([^"]+)"', page(r)).group(1)
    r = gi.handle("POST", "/nutrition/food/custom", form, body({"csrf": csrf, "name": "تجربة", "kcal": "300"}), follow=True)
    print("fetch-post", r["status"], r["url"], "اتضاف" in page(r))
    print("journal", sqlite3.connect(data + "/glowup.db").execute("PRAGMA journal_mode").fetchone()[0])
    # restart: the saved cookie keeps the user signed in
    gi._app = None; gi.boot(data)
    print("after-restart", gi.handle("GET", "/dashboard", follow=True)["url"])
    print("steps", [p for p, _ in gi.set_steps(json.dumps({"2026-12-18": 4321}))["changed"]])
    p = gi.plan("2026-12-18T09:05:00", "[]")
    print("plan", len(p["items"]) > 0, sorted({i["cat"] for i in p["items"]}))
    print("action", gi.action("water_add", "2026-12-18T11:00:00")["text"])
    print("preview", gi.preview("2026-12-18T14:10:00")["title"] != "")
''')


def test_ios_bridge_runs_in_process():
    out = subprocess.run([sys.executable, "-c", f"ROOT = {str(ROOT)!r}\n" + SCRIPT], capture_output=True, text=True,
                         timeout=300, env={"PATH": "/usr/bin:/bin", "HOME": "/tmp"})
    text = out.stdout + out.stderr
    assert out.returncode == 0, text
    assert "root 200 /welcome" in text, text
    assert "register 302" in text and "glowup.db" in text
    assert "food 200 /nutrition/food True" in text, text
    assert "fetch-post 200 /nutrition/food" in text and "True" in text.split("fetch-post")[1].split("\n")[0]
    assert "journal delete" in text
    assert "after-restart /dashboard" in text, text
    assert "steps ['phone_steps.json']" in text
    assert "plan True" in text and "action اتسجلت" in text and "preview True" in text
