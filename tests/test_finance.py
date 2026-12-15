"""Finance module: setup, per-user isolation (the original shared all data as user 1), analytics."""
from datetime import datetime

from conftest import Client, text


def setup_user(client, name="sara", income=10000):
    client.register(username=name)
    client.onboard(("finance",))
    r = client.get("/onboarding/next")
    assert r.location.endswith("/finance/setup")
    r = client.post("/finance/setup", {"user_type": "EntryLevel", "monthly_income": income, "monthly_budget": 8000,
                                       "saving_goal": 1000, "goal_name": "لابتوب", "goal_target": 20000, "log_income": "1"})
    assert r.location.endswith("/onboarding/next")
    client.get("/onboarding/next")


def test_setup_and_page(client):
    setup_user(client)
    page = text(client.get("/finance/"))
    assert 'id="fin-root"' in page and "ميزانيتك الشهرية 8,000" in page
    s = client.json("GET", "/finance/api/monthly-summary").get_json()
    assert s["total_income"] == 10000 and s["planned_budget"] == 8000
    goals = client.json("GET", "/finance/api/savings-goals").get_json()
    assert goals[0]["name"] == "لابتوب"


def test_transactions_obligations_goals_flow(client):
    setup_user(client)
    today = datetime.now().strftime("%Y-%m-%d")
    assert client.json("POST", "/finance/api/transactions", {"type": "Expense", "category": "food", "amount": 250, "description": "سوبر ماركت"}).status_code == 200
    assert client.json("POST", "/finance/api/transactions", {"type": "Expense", "amount": -5}).status_code == 400
    assert client.json("POST", "/finance/api/transactions", {"type": "Expense", "amount": 5, "date": "bad"}).status_code == 400
    assert client.json("POST", "/finance/api/obligations", {"category": "rent", "amount": 3000, "due_date": today}).status_code == 200
    obl = client.json("GET", "/finance/api/obligations").get_json()[0]
    assert client.json("PUT", f"/finance/api/obligations/{obl['id']}", {"paid": True}).status_code == 200
    s = client.json("GET", "/finance/api/monthly-summary").get_json()
    assert s["total_expense"] == 3250 and s["paid_obligations"] == 3000
    a = client.json("GET", "/finance/api/analytics").get_json()
    assert a["categories"][0]["category"] == "rent" and len(a["trend"]) == 6 and a["suggestions"]
    goal = client.json("GET", "/finance/api/savings-goals").get_json()[0]
    assert client.json("PUT", f"/finance/api/savings-goals/{goal['id']}", {"current_amount": 5000}).status_code == 200
    dash = text(client.get("/dashboard"))
    assert "الإدارة المالية" in dash or "الفلوس" in dash
    assert "لابتوب" in dash and "سجلت مصروف 250" in dash
    assert client.json("POST", "/finance/api/reset", {"scope": "expenses"}).status_code == 200
    assert client.json("GET", "/finance/api/monthly-summary").get_json()["total_expense"] == 3000


def test_users_do_not_see_each_other(client, app):
    setup_user(client)
    client.json("POST", "/finance/api/transactions", {"type": "Expense", "category": "food", "amount": 999})
    mine = client.json("GET", "/finance/api/transactions").get_json()
    other = Client(app)
    setup_user(other, "omar", income=5000)
    theirs = other.json("GET", "/finance/api/transactions").get_json()
    assert all(t["amount"] != 999 for t in theirs)
    # cannot delete or edit someone else's rows
    target = next(t for t in mine if t["amount"] == 999)
    other.json("DELETE", f"/finance/api/transactions/{target['id']}")
    assert any(t["id"] == target["id"] for t in client.json("GET", "/finance/api/transactions").get_json())
    assert other.json("GET", "/finance/api/monthly-summary").get_json()["total_income"] == 5000


def test_api_needs_login_and_csrf(client):
    assert client.json("GET", "/finance/api/transactions").status_code == 401
    setup_user(client)
    assert client.c.post("/finance/api/transactions", json={"type": "Expense", "amount": 5}).status_code == 400
