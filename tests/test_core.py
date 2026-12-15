"""Core platform: auth, onboarding, dashboard, settings, API, persistence."""
from conftest import text


def test_guest_sees_welcome_and_protected_pages_redirect(client):
    r = client.get("/")
    assert r.status_code == 302 and "/welcome" in r.location
    assert "GlowUp" in text(client.get("/welcome"))
    r = client.get("/dashboard")
    assert r.status_code == 302 and "/login" in r.location
    r = client.get("/nutrition/")
    assert r.status_code == 302 and "/login" in r.location


def test_register_validation(client):
    client.get("/register")
    r = client.post("/register", {"display_name": "س", "username": "ab", "password": "x", "confirm": "x"})
    assert r.status_code == 200 and "اكتب اسمك" in text(r)
    r = client.post("/register", {"display_name": "سارة", "username": "sara", "password": "password123",
                                  "confirm": "different1"})
    assert "مش زي بعض" in text(r)


def test_csrf_required(client):
    client.get("/register")
    r = client.c.post("/register", data={"display_name": "سارة", "username": "sara", "password": "password123",
                                         "confirm": "password123"})
    assert r.status_code == 400


def test_full_onboarding_into_nutrition_setup(client):
    r = client.register()
    assert r.status_code == 302 and "/onboarding" in r.location
    r = client.onboard(("nutrition",))
    assert r.status_code == 302 and r.location.endswith("/onboarding/next")
    r = client.get("/onboarding/next")
    assert r.location.endswith("/nutrition/profile")
    page = text(client.get("/nutrition/profile"))
    assert "بياناتي وخطتي" in page and 'value="28"' in page and 'value="165.0"' in page  # prefilled from onboarding
    r = client.post("/nutrition/profile", {"age": 28, "sex": "female", "height_cm": 165, "weight": 70,
                                           "goal": "lose", "water_target": 2000, "steps_target": 7000,
                                           "workout_days": 3, "reminder": "21:00"})
    assert r.status_code == 302 and r.location.endswith("/onboarding/next")
    r = client.get("/onboarding/next")
    assert r.location.endswith("/onboarding/done")
    assert client.get("/dashboard").status_code == 200


def test_login_logout_and_rate_limit(client):
    client.register()
    client.onboard(("nutrition",))
    client.post("/logout")
    client.get("/login")
    for _ in range(5):
        r = client.post("/login", {"username": "sara", "password": "wrong-pass"})
        assert "غلط" in text(r)
    r = client.post("/login", {"username": "sara", "password": "password123"})
    assert "محاولات كتير" in text(r)


def test_skip_module_setup_and_enable_later(client):
    client.register()
    client.onboard(("nutrition",))
    client.get("/onboarding/next")
    r = client.post("/onboarding/skip/nutrition")
    r = client.get(r.location)
    assert r.location.endswith("/onboarding/done")
    # entering the section later asks its own questions
    r = client.get("/nutrition/")
    assert r.location.endswith("/nutrition/profile")


def test_api_v1(client):
    client.register()
    client.onboard(("nutrition",))
    me = client.json("GET", "/api/v1/me").get_json()
    assert me["username"] == "sara" and me["profile"]["height_cm"] == 165 and "nutrition" in me["sections"]
    mods = client.json("GET", "/api/v1/modules").get_json()
    assert any(m["key"] == "nutrition" for m in mods)
    assert client.json("GET", "/api/v1/dashboard").status_code == 200


def test_data_survives_restart(client, app):
    client.register()
    client.onboard(("nutrition",))
    from app import create_app
    again = create_app({"TESTING": True})
    from conftest import Client
    c2 = Client(again)
    c2.c.get("/login")
    r = c2.post("/login", {"username": "sara", "password": "password123"})
    assert r.status_code == 302


def test_settings_sections_and_delete(client):
    client.register()
    client.onboard(("nutrition",))
    client.post("/onboarding/skip/nutrition")
    client.get("/onboarding/next")
    assert client.get("/account/settings").status_code == 200
    r = client.post("/account/sections", {"sections": []})
    assert "قسم واحد على الأقل" in text(client.get(r.location))
    r = client.post("/account/delete", {"confirm_text": "sara", "password": "password123"})
    assert r.location.endswith("/login")
    client.get("/login")
    r = client.post("/login", {"username": "sara", "password": "password123"})
    assert "غلط" in text(r)
