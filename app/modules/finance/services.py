"""Dashboard summary for Personal Finance (same sums as /api/monthly-summary and /api/analytics)."""
from datetime import datetime

from flask import url_for

from ...core.utilities import AR_MONTHS

from ...core.database import get_db


def _month_shift(year, month, delta):
    idx = year * 12 + (month - 1) + delta
    return idx // 12, idx % 12 + 1


def summary(uid):
    con = get_db()
    settings = con.execute("SELECT * FROM fn_settings WHERE user_id=?", (uid,)).fetchone()
    if not settings:
        return None
    now = datetime.now()
    month = now.strftime("%Y-%m")

    def one(sql, *args):
        row = con.execute(sql, (uid, *args)).fetchone()
        return (row[0] or 0) if row else 0

    income = one("SELECT SUM(amount) FROM fn_transactions WHERE user_id=? AND txn_type='Income' AND strftime('%Y-%m', txn_date)=?", month)
    spent = one("SELECT SUM(amount) FROM fn_transactions WHERE user_id=? AND txn_type='Expense' AND strftime('%Y-%m', txn_date)=?", month)
    paid_ob = one("SELECT SUM(amount) FROM fn_obligations WHERE user_id=? AND paid=1 AND strftime('%Y-%m', due_date)=?", month)
    unpaid_ob = one("SELECT SUM(amount) FROM fn_obligations WHERE user_id=? AND paid=0 AND strftime('%Y-%m', due_date)=?", month)
    total_expense = spent + paid_ob
    labels, inc_series, exp_series = [], [], []
    for back in range(5, -1, -1):
        y, m = _month_shift(now.year, now.month, -back)
        ym = f"{y:04d}-{m:02d}"
        labels.append(AR_MONTHS[m - 1])
        inc_series.append(round(one("SELECT SUM(amount) FROM fn_transactions WHERE user_id=? AND txn_type='Income' AND strftime('%Y-%m', txn_date)=?", ym)))
        exp_series.append(round(one("SELECT SUM(amount) FROM fn_transactions WHERE user_id=? AND txn_type='Expense' AND strftime('%Y-%m', txn_date)=?", ym)
                                + one("SELECT SUM(amount) FROM fn_obligations WHERE user_id=? AND paid=1 AND strftime('%Y-%m', due_date)=?", ym)))
    exp_series[-1] = round(total_expense)
    chart = None
    if any(inc_series) or any(exp_series):
        chart = {"type": "bar", "labels": labels, "unit": "ج.م",
                 "series": [{"name": "الدخل", "data": inc_series}, {"name": "المصروفات", "data": exp_series}]}
    budget = settings["monthly_budget"] or income
    goals = []
    for g in con.execute("SELECT * FROM fn_savings_goals WHERE user_id=? ORDER BY id DESC LIMIT 3", (uid,)):
        pct = min(100, round(100 * g["current_amount"] / g["target_amount"])) if g["target_amount"] else 0
        goals.append({"title": g["name"], "pct": pct,
                      "detail": f"{round(g['current_amount']):,} من {round(g['target_amount']):,} ج.م",
                      "link": url_for("finance.home") + "#savings"})
    headline = (f"صرفت {round(total_expense):,} ج.م من ميزانية {round(budget):,} ج.م الشهر ده" if budget
                else "سجل دخلك ومصروفاتك عشان نحسب ميزانيتك")
    card = {
        "title": "الإدارة المالية", "icon": "wallet", "headline": headline,
        "stats": [{"label": "دخل الشهر", "value": round(income), "unit": "ج.م"},
                  {"label": "مصروفات الشهر", "value": round(total_expense), "unit": "ج.م"},
                  {"label": "التوفير", "value": round(income - spent - paid_ob - unpaid_ob), "unit": "ج.م"},
                  {"label": "التزامات مستحقة", "value": round(unpaid_ob), "unit": "ج.م"}],
        "chart": chart,
        "empty": None if chart else {"text": "سجل أول دخل أو مصروف وهتشوف اتجاه فلوسك هنا.", "cta": "سجل معاملة",
                                     "url": url_for("finance.home") + "#expenses"},
        "link": url_for("finance.home"),
    }
    return {"progress": None, "cards": [card], "goals": goals,
            "actions": [{"label": "سجل مصروف", "icon": "receipt", "url": url_for("finance.home") + "#expenses"},
                        {"label": "سجل دخل", "icon": "coins", "url": url_for("finance.home") + "#income"}]}


def cleanup(con, uid):
    for t in ("fn_transactions", "fn_obligations", "fn_savings_goals", "fn_budgets", "fn_settings"):
        con.execute(f"DELETE FROM {t} WHERE user_id=?", (uid,))


# ---------------------------------------------------------------- dashboard v2
CAT_AR = {"food": "أكل", "transport": "مواصلات", "bills": "فواتير", "entertainment": "ترفيه", "shopping": "تسوق",
          "health": "صحة", "education": "تعليم", "rent": "إيجار", "insurance": "تأمين", "debt": "ديون وأقساط",
          "housing": "سكن", "other": "أخرى", "misc": "متفرقات", "salary": "راتب"}


def widgets(uid):
    con = get_db()
    settings = con.execute("SELECT * FROM fn_settings WHERE user_id=?", (uid,)).fetchone()
    if not settings:
        return []
    month = datetime.now().strftime("%Y-%m")
    one = lambda sql, *a: (con.execute(sql, (uid, *a)).fetchone()[0] or 0)  # noqa: E731
    income = one("SELECT SUM(amount) FROM fn_transactions WHERE user_id=? AND txn_type='Income' AND strftime('%Y-%m', txn_date)=?", month)
    spent = one("SELECT SUM(amount) FROM fn_transactions WHERE user_id=? AND txn_type='Expense' AND strftime('%Y-%m', txn_date)=?", month)
    paid = one("SELECT SUM(amount) FROM fn_obligations WHERE user_id=? AND paid=1 AND strftime('%Y-%m', due_date)=?", month)
    budget = settings["monthly_budget"] or income
    total = spent + paid
    cats = con.execute("SELECT category, SUM(amount) a FROM fn_transactions WHERE user_id=? AND txn_type='Expense' AND "
                       "strftime('%Y-%m', txn_date)=? GROUP BY category ORDER BY a DESC LIMIT 3", (uid, month)).fetchall()
    return [{"kind": "money", "key": "money", "title": "فلوس الشهر", "art": "wallet", "tint": "finance",
             "spent": round(total), "budget": round(budget or 0), "income": round(income),
             "left": round((budget or 0) - total), "pct": min(100, round(100 * total / budget)) if budget else 0,
             "cats": [{"label": CAT_AR.get(c["category"], c["category"]), "value": round(c["a"]),
                       "pct": round(100 * c["a"] / total) if total else 0} for c in cats],
             "link": url_for("finance.home")}]


def plan(uid):
    con = get_db()
    today = datetime.now().date()
    rows = con.execute("SELECT * FROM fn_obligations WHERE user_id=? AND paid=0 AND due_date <= date(?, '+3 days') "
                       "ORDER BY due_date LIMIT 3", (uid, today.isoformat())).fetchall()
    return [{"text": f"ادفع {r['description'] or CAT_AR.get(r['category'], r['category'])} ({round(r['amount']):,} ج.م)",
             "done": False, "url": url_for("finance.home") + "#obligations"} for r in rows]


METRICS = [{"key": "spend", "label": "المصروفات", "unit": "ج.م", "kind": "bar"}]


def series(uid, key, start, end):
    if key != "spend":
        return {}
    rows = get_db().execute("SELECT txn_date d, SUM(amount) v FROM fn_transactions WHERE user_id=? AND txn_type='Expense' "
                            "AND txn_date BETWEEN ? AND ? GROUP BY txn_date", (uid, start, end))
    return {r["d"]: round(r["v"], 2) for r in rows}


def target(uid, key):
    return None
