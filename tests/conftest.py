import re
import sys
import tempfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))


@pytest.fixture()
def app(monkeypatch):
    folder = tempfile.mkdtemp(prefix="glowup-test-")
    monkeypatch.setenv("GLOWUP_DATA", folder)
    from app import create_app
    from app.core import auth
    auth.FAILED.clear()
    return create_app({"TESTING": True})


class Client:
    """Test client that knows the CSRF token and the common flows."""

    def __init__(self, app):
        self.app = app
        self.c = app.test_client()

    def token(self):
        with self.c.session_transaction() as s:
            return s.get("csrf", "")

    def get(self, url, **kw):
        return self.c.get(url, **kw)

    def post(self, url, data=None, **kw):
        data = dict(data or {})
        if self.token():
            data.setdefault("csrf", self.token())
        return self.c.post(url, data=data, **kw)

    def json(self, method, url, body=None):
        if not self.token():
            self.c.get("/login")
        return self.c.open(url, method=method, json=body, headers={"X-CSRF-Token": self.token()})

    def register(self, username="sara", password="password123", name="سارة"):
        self.c.get("/register")
        return self.post("/register", {"display_name": name, "username": username,
                                       "password": password, "confirm": password})

    def onboard(self, sections=("nutrition",), gender="female", age=28):
        self.post("/onboarding/", {"display_name": "سارة", "age": age, "gender": gender,
                                   "height_cm": 165, "weight_kg": 70, "activity_level": "light"})
        return self.post("/onboarding/goals", {"goals": ["weight", "money"], "sections": list(sections)})


@pytest.fixture()
def client(app):
    return Client(app)


def text(resp):
    return resp.get_data(as_text=True)


def strip_tags(html):
    return re.sub(r"<[^>]+>", " ", html)
