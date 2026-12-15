"""Health module: models through the API, per-user state, isolation between users."""
from conftest import Client, text


def setup_user(client, name="sara"):
    client.register(username=name)
    client.onboard(("health",))      # its own section now, no Nutrition & Fitness needed
    client.get("/onboarding/next")


def test_health_page_and_shared_prefill(client):
    setup_user(client)
    page = text(client.get("/health/"))
    assert 'id="app"' in page and '"gender": "Female"' in page and '"height_cm": 165' in page


def test_assessments_and_state(client):
    setup_user(client)
    person = {"age": 62, "gender": "Male", "height_cm": 175, "weight_kg": 107, "smoking": "Current",
              "alcohol": 0, "active": 0, "ap_hi": 160, "ap_lo": 100, "hba1c": 7.5, "glucose": 220}
    r = client.json("POST", "/health/api/diabetes", person)
    assert r.status_code == 200 and r.get_json()["level"] == "high" and "disclaimer" in r.get_json()
    assert client.json("POST", "/health/api/heart", person).status_code == 200
    assert client.json("POST", "/health/api/hypertension", person).status_code == 200
    g = client.json("POST", "/health/api/glowup", person).get_json()
    assert 15 <= g["score"] <= 99
    bad = client.json("POST", "/health/api/heart", {**person, "gender": "x"})
    assert bad.status_code == 400 and "gender" in bad.get_json()["error"]
    readings = [{"date": f"2026-01-0{i}", "slot": s, "sys": 150, "dia": 95} for i in (1, 2, 3) for s in ("morning", "evening")]
    assert client.json("POST", "/health/api/home/bp", {"readings": readings}).status_code == 200
    # state: saved per user on the server
    state = {"profile": {"age": 62, "gender": "Male", "height_cm": 175, "weight_kg": 107, "smoking": "Current"},
             "results": {"diabetes": [{"t": 1, "mode": "tests", "resp": {"level": "high"}, "inputs": {}}]},
             "home": {}, "history": [{"date": "2026-01-01", "score": 60, "health_age": 66}], "rem_done": {}}
    assert client.json("PUT", "/health/api/state", state).status_code == 200
    got = client.json("GET", "/health/api/state").get_json()
    assert got["results"]["diabetes"][0]["resp"]["level"] == "high" and got["full_name"] == "سارة"
    assert client.json("PUT", "/health/api/state", {"history": "x"}).status_code == 400
    # dashboard shows the health card and the activity feed
    dash = text(client.get("/dashboard"))
    assert "خطر السكر" in dash and "قيّمت خطر السكر" in dash


def test_state_is_private(client, app):
    setup_user(client)
    client.json("PUT", "/health/api/state", {"profile": {"age": 30}, "results": {}, "home": {}, "history": [], "rem_done": {}})
    other = Client(app)
    setup_user(other, "omar")
    assert other.json("GET", "/health/api/state").get_json()["profile"] is None


def test_health_requires_login_and_csrf(client):
    assert client.json("GET", "/health/api/state").status_code == 401
    setup_user(client)
    r = client.c.put("/health/api/state", json={})
    assert r.status_code == 400


def test_health_is_its_own_section(client):
    client.register(username="lina")
    client.onboard(("nutrition",))
    client.post("/onboarding/skip/nutrition")
    client.get("/onboarding/next")
    assert client.get("/health/").status_code in (302, 303)          # not enabled -> sent away
    assert "الصحة" not in text(client.get("/nutrition/")).split('class="subnav"')[-1].split("</nav>")[0]
