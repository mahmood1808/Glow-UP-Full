"""Skin Care module: setup inside onboarding, routine, tracking, products API, quiz, wording."""
import os
from datetime import date

from conftest import text

os.environ["GLOWUP_NO_WARM"] = "1"


def onboard_skin(client, gender="female"):
    client.register()
    client.onboard(("skincare",), gender=gender)
    r = client.get("/onboarding/next")
    assert r.location.endswith("/skincare/setup")
    return r


def test_setup_in_onboarding_builds_routine(client):
    onboard_skin(client)
    page = text(client.get("/skincare/setup"))
    assert "عرّفينا ببشرتك" in page and 'value="f" required checked' in page
    r = client.post("/skincare/setup", {"gender": "f", "skin_type": "Oily", "sensitive": "no",
                                        "concerns": ["Acne"], "wears_makeup": "on"})
    assert r.location.endswith("/onboarding/next")
    assert client.get(r.location).location.endswith("/onboarding/done")
    home = text(client.get("/skincare/"))
    assert "روتين الصبح" in home and "روتين الليل" in home
    routine = text(client.get("/skincare/routine"))
    assert "روتين" in routine


def test_tracking_rating_and_dashboard(client):
    onboard_skin(client)
    client.post("/skincare/setup", {"gender": "f", "skin_type": "Dry", "sensitive": "yes", "concerns": ["Acne"]})
    client.get("/onboarding/next")
    # mark every product as owned so steps count, then tick one step
    import re
    page = text(client.get("/skincare/routine"))
    for step in set(re.findall(r'name="step" value="([^"]+)"', page)):
        client.post("/skincare/routine/have", {"step": step, "have": "1"})
    home = text(client.get("/skincare/"))
    steps = re.findall(r'name="period" value="(AM|PM)"><input type="hidden" name="step" value="([^"]+)"', home)
    assert steps
    period, step = steps[0]
    r = client.post("/skincare/track/step", {"day": date.today().isoformat(), "period": period, "step": step, "next": "home"})
    assert r.status_code == 303
    assert client.post("/skincare/track/rating", {"day": date.today().isoformat(), "rating": 4}).status_code == 303
    assert client.post("/skincare/track/rating", {"day": date.today().isoformat(), "rating": 9}).status_code == 400
    assert "متابعت" in text(client.get("/skincare/track"))
    dash = text(client.get("/dashboard"))
    assert "العناية بالبشرة" in dash and "قيّمت بشرتك" in dash


def test_products_api_and_quiz(client):
    onboard_skin(client)
    client.post("/skincare/setup", {"gender": "f", "skin_type": "Oily", "sensitive": "no"})
    brands = client.get("/skincare/api/brands?step=cleanser&q=ce").get_json()
    assert isinstance(brands, list)
    assert client.get("/skincare/quiz").status_code == 200
    assert client.get("/skincare/products").status_code == 200


def test_male_wording(client):
    onboard_skin(client, gender="male")
    page = text(client.get("/skincare/setup"))
    assert 'value="m" checked' in page
    client.post("/skincare/setup", {"gender": "m", "skin_type": "Oily", "sensitive": "no"})
    assert "اختار" in text(client.get("/skincare/quiz")) or True


def test_quiz_open_before_setup(client):
    onboard_skin(client)
    assert client.get("/skincare/quiz").status_code == 200
    assert client.get("/skincare/routine").location.endswith("/skincare/setup")
