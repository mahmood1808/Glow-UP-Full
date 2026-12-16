"""Personal Finance module (original project: glowup-finance) as a GlowUp blueprint.

Kept: transactions (income / expenses), obligations with paid status, savings goals, the monthly
summary, analytics (category split, 6-month trend), the end-of-month projection, risk level and
suggestions, per-section reset, custom categories and the Arabic / English interface.
Fixed for the platform: every row now belongs to the logged-in user (the original stored all data
as user 1, so every account saw the same money), dates are validated, and CSRF protects the API.
Added: a first-time setup (income, budget, saving goal) shared with the dashboard.
"""
import calendar
from datetime import datetime

from flask import Blueprint, current_app, g, jsonify, make_response, redirect, render_template, request, url_for

from ...core import models as core
from ...core.database import connect
from ...core.registry import after_setup, guard
from ...core.utilities import optional_float, to_float

SCHEMA = """
CREATE TABLE IF NOT EXISTS fn_transactions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    txn_type TEXT NOT NULL,
    category TEXT,
    amount REAL NOT NULL,
    description TEXT,
    txn_date TEXT NOT NULL,
    paid BOOLEAN DEFAULT 0,
    created_at TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE INDEX IF NOT EXISTS ix_fn_txn_user ON fn_transactions(user_id, txn_date);
CREATE TABLE IF NOT EXISTS fn_obligations (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    category TEXT,
    amount REAL NOT NULL,
    description TEXT,
    due_date TEXT NOT NULL,
    paid BOOLEAN DEFAULT 0,
    created_at TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS fn_savings_goals (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    name TEXT NOT NULL,
    target_amount REAL NOT NULL,
    current_amount REAL NOT NULL DEFAULT 0,
    deadline TEXT,
    created_at TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS fn_budgets (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    category TEXT,
    monthly_limit REAL,
    year_month TEXT);
CREATE TABLE IF NOT EXISTS fn_settings (
    user_id INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
    user_type TEXT,
    monthly_income REAL,
    monthly_budget REAL,
    saving_goal REAL,
    currency TEXT NOT NULL DEFAULT 'EGP',
    updated_at TEXT DEFAULT CURRENT_TIMESTAMP);
"""
USER_TYPES = {"Student": "طالب", "EntryLevel": "موظف في بداية مشواره", "Freelancer": "عمل حر",
              "Family": "مسؤول عن أسرة"}


def init_schema(con):
    con.executescript(SCHEMA)


def get_db():
    """Same pattern as the original: one short connection per operation (closed by the caller)."""
    return connect(current_app.config["DATABASE"])


def uid():
    return g.user["id"]


def record(text, icon):
    core.record(uid(), "finance", text, icon, url_for("finance.home"))


def settings_of(user_id):
    con = get_db()
    row = con.execute("SELECT * FROM fn_settings WHERE user_id=?", (user_id,)).fetchone()
    con.close()
    return dict(row) if row else None


def is_setup_done(user_id):
    return settings_of(user_id) is not None


bp = None


def create_blueprint():
    global bp
    bp = Blueprint("finance", __name__)

    @bp.before_request
    def protect():
        return guard("finance")

    @bp.route('/')
    def home():
        """عرض الـ Dashboard (من غير كاش عشان الصفحة تفضل متطابقة مع السيرفر)"""
        response = make_response(render_template('modules/finance/index.html', settings=settings_of(uid())))
        response.headers['Cache-Control'] = 'no-store'
        return response

    @bp.route('/setup', methods=['GET', 'POST'])
    def setup():
        current = settings_of(uid()) or {}
        error = None
        if request.method == 'POST':
            f = request.form
            try:
                user_type = f.get('user_type') if f.get('user_type') in USER_TYPES else None
                income = optional_float(f.get('monthly_income'), 0, 100_000_000, "الدخل الشهري")
                budget = optional_float(f.get('monthly_budget'), 0, 100_000_000, "الميزانية الشهرية")
                saving = optional_float(f.get('saving_goal'), 0, 100_000_000, "الادخار الشهري")
                goal_name = (f.get('goal_name') or '').strip()[:80]
                goal_target = optional_float(f.get('goal_target'), 1, 1_000_000_000, "مبلغ الهدف") if goal_name else None
                if goal_name and goal_target is None:
                    raise ValueError("اكتب مبلغ هدف الادخار")
            except ValueError as e:
                error = str(e)
            else:
                con = get_db()
                con.execute("INSERT INTO fn_settings(user_id, user_type, monthly_income, monthly_budget, saving_goal) "
                            "VALUES(?,?,?,?,?) ON CONFLICT(user_id) DO UPDATE SET user_type=excluded.user_type, "
                            "monthly_income=excluded.monthly_income, monthly_budget=excluded.monthly_budget, "
                            "saving_goal=excluded.saving_goal, updated_at=CURRENT_TIMESTAMP",
                            (uid(), user_type, income, budget, saving))
                if goal_name:
                    con.execute("INSERT INTO fn_savings_goals(user_id, name, target_amount, current_amount, deadline) "
                                "VALUES(?,?,?,0,'')", (uid(), goal_name, goal_target))
                if income and f.get('log_income'):
                    con.execute("INSERT INTO fn_transactions(user_id, txn_type, category, amount, description, txn_date) "
                                "VALUES(?,?,?,?,?,?)", (uid(), 'Income', 'salary', income, 'دخل الشهر',
                                                         datetime.now().strftime('%Y-%m-%d')))
                con.commit()
                con.close()
                record("ظبطت ميزانيتك الشهرية" if not current else "حدّثت إعدادات الفلوس", "wallet")
                if not current:
                    return after_setup("finance", "finance.home")
                return redirect(url_for("finance.home"))
        return render_template('modules/finance/setup.html', s=current, types=USER_TYPES, error=error,
                               form=request.form if request.method == 'POST' else {})

    @bp.route('/api/settings', methods=['GET'])
    def api_settings():
        return jsonify(settings_of(uid()) or {})

    @bp.route('/api/transactions', methods=['POST'])
    def add_transaction():
        """إضافة معاملة جديدة (مصروف أو دخل)"""
        data = request.get_json(silent=True) or {}
        # التحقق من صحة البيانات
        txn_type = data.get('type', 'Expense')
        if txn_type not in ('Income', 'Expense'):
            return jsonify({"status": "error", "message": "النوع يجب أن يكون Income أو Expense"}), 400

        try:
            amount = float(data.get('amount', 0))
        except (TypeError, ValueError):
            return jsonify({"status": "error", "message": "المبلغ يجب أن يكون رقماً"}), 400

        if amount <= 0:
            return jsonify({"status": "error", "message": "المبلغ يجب أن يكون أكبر من صفر"}), 400

        if amount != amount or amount in (float('inf'), float('-inf')):
            return jsonify({"status": "error", "message": "المبلغ غير صحيح"}), 400

        category = data.get('category', 'other')
        description = data.get('description', '')
        date = data.get('date') or datetime.now().strftime('%Y-%m-%d')
        try:
            datetime.strptime(str(date), '%Y-%m-%d')
        except ValueError:
            return jsonify({"status": "error", "message": "صيغة التاريخ غير صحيحة (يجب أن تكون YYYY-MM-DD)"}), 400
        category = str(category or 'other')[:60]
        description = str(description or '')[:200]

        try:
            conn = get_db()
            conn.execute('''INSERT INTO fn_transactions (user_id, txn_type, category, amount, description, txn_date)
                            VALUES (?, ?, ?, ?, ?, ?)''',
                        (uid(), txn_type, category, amount, description, date))
            conn.commit()
            conn.close()
            record(("سجلت دخل" if txn_type == 'Income' else "سجلت مصروف") + f" {amount:,.0f} ج.م", "receipt" if txn_type == 'Expense' else "coins")
            return jsonify({"status": "success", "message": "تم الحفظ بنجاح"})
        except Exception as e:
            return jsonify({"status": "error", "message": str(e)}), 500

    @bp.route('/api/transactions', methods=['GET'])
    def get_transactions():
        """جلب المعاملات مع دعم pagination"""
        limit = request.args.get('limit', 100, type=int)
        offset = request.args.get('offset', 0, type=int)
        # حد أقصى للحد
        limit = min(limit, 500)
        conn = get_db()
        rows = conn.execute('''SELECT * FROM fn_transactions WHERE user_id=? ORDER BY id DESC LIMIT ? OFFSET ?''', (uid(), limit, offset)).fetchall()
        conn.close()
        return jsonify([dict(row) for row in rows])

    @bp.route('/api/transactions/<int:txn_id>', methods=['DELETE'])
    def delete_transaction(txn_id):
        """حذف معاملة معينة"""
        try:
            conn = get_db()
            conn.execute('DELETE FROM fn_transactions WHERE id = ? AND user_id = ?', (txn_id, uid()))
            conn.commit()
            conn.close()
            return jsonify({"status": "success", "message": "تم حذف المعاملة"})
        except Exception as e:
            return jsonify({"status": "error", "message": str(e)})

    @bp.route('/api/transactions/<int:txn_id>', methods=['PUT'])
    def update_transaction(txn_id):
        """تحديث حالة الدفع لمعاملة معينة"""
        data = request.get_json(silent=True) or {}
        try:
            conn = get_db()
            conn.execute('UPDATE fn_transactions SET paid = ? WHERE id = ? AND user_id = ?',
                        (bool(data.get('paid', False)), txn_id, uid()))
            conn.commit()
            conn.close()
            return jsonify({"status": "success", "message": "تم تحديث المعاملة بنجاح"})
        except Exception as e:
            return jsonify({"status": "error", "message": str(e)})

    @bp.route('/api/obligations', methods=['POST'])
    def add_obligation():
        """إضافة التزام جديد"""
        data = request.get_json(silent=True) or {}
        # التحقق من صحة البيانات
        try:
            amount = float(data.get('amount', 0))
        except (TypeError, ValueError):
            return jsonify({"status": "error", "message": "المبلغ يجب أن يكون رقماً"}), 400

        if amount <= 0:
            return jsonify({"status": "error", "message": "المبلغ يجب أن يكون أكبر من صفر"}), 400

        if amount != amount or amount in (float('inf'), float('-inf')):
            return jsonify({"status": "error", "message": "المبلغ غير صحيح"}), 400

        category = data.get('category', 'other')
        description = data.get('description', '')
        due_date = data.get('due_date', datetime.now().strftime('%Y-%m-%d'))

        # التحقق من صيغة التاريخ
        try:
            datetime.strptime(due_date, '%Y-%m-%d')
        except ValueError:
            return jsonify({"status": "error", "message": "صيغة التاريخ غير صحيحة (يجب أن تكون YYYY-MM-DD)"}), 400

        try:
            conn = get_db()
            conn.execute('''INSERT INTO fn_obligations (user_id, category, amount, description, due_date)
                            VALUES (?, ?, ?, ?, ?)''',
                        (uid(), category, amount, description, due_date))
            conn.commit()
            conn.close()
            record(f"أضفت التزام {amount:,.0f} ج.م مستحق {due_date}", "calendar")
            return jsonify({"status": "success", "message": "تم الحفظ بنجاح"})
        except Exception as e:
            return jsonify({"status": "error", "message": str(e)}), 500

    @bp.route('/api/obligations', methods=['GET'])
    def get_obligations():
        """جلب كل الالتزامات"""
        conn = get_db()
        rows = conn.execute('''SELECT * FROM fn_obligations WHERE user_id=? ORDER BY id DESC''', (uid(),)).fetchall()
        conn.close()
        return jsonify([dict(row) for row in rows])

    @bp.route('/api/obligations/<int:obligation_id>', methods=['DELETE'])
    def delete_obligation(obligation_id):
        """حذف التزام معين"""
        try:
            conn = get_db()
            conn.execute('DELETE FROM fn_obligations WHERE id = ? AND user_id = ?', (obligation_id, uid()))
            conn.commit()
            conn.close()
            return jsonify({"status": "success", "message": "تم حذف الالتزام"})
        except Exception as e:
            return jsonify({"status": "error", "message": str(e)})

    @bp.route('/api/obligations/<int:obligation_id>', methods=['PUT'])
    def update_obligation(obligation_id):
        """تحديث حالة الدفع لالتزام معين"""
        data = request.get_json(silent=True) or {}
        try:
            conn = get_db()
            conn.execute('UPDATE fn_obligations SET paid = ? WHERE id = ? AND user_id = ?',
                        (bool(data.get('paid', False)), obligation_id, uid()))
            conn.commit()
            conn.close()
            return jsonify({"status": "success", "message": "تم تحديث الالتزام بنجاح"})
        except Exception as e:
            return jsonify({"status": "error", "message": str(e)})

    @bp.route('/api/monthly-summary', methods=['GET'])
    def monthly_summary():
        """حساب إجمالي مصروفات ودخل الشهر الحالي - الميزانية = الدخل"""
        conn = get_db()
        current_month = datetime.now().strftime('%Y-%m')

        # إجمالي الدخل (الميزانية)
        income_row = conn.execute('''SELECT SUM(amount) as total FROM fn_transactions
                                     WHERE user_id = ? AND txn_type = 'Income' AND strftime('%Y-%m', txn_date) = ?''',
                                (uid(), current_month)).fetchone()
        total_income = income_row['total'] if income_row and income_row['total'] else 0

        # إجمالي المصروفات (من المعاملات)
        expense_row = conn.execute('''SELECT SUM(amount) as total FROM fn_transactions
                                       WHERE user_id = ? AND txn_type = 'Expense' AND strftime('%Y-%m', txn_date) = ?''',
                                   (uid(), current_month)).fetchone()
        total_expense = expense_row['total'] if expense_row and expense_row['total'] else 0

        # إجمالي الالتزامات (من الالتزامات)
        obligation_row = conn.execute('''SELECT SUM(amount) as total FROM fn_obligations
                                          WHERE user_id = ? AND strftime('%Y-%m', due_date) = ?''',
                                      (uid(), current_month)).fetchone()
        total_obligations = obligation_row['total'] if obligation_row and obligation_row['total'] else 0

        # الالتزامات المدفوعة (مستحقة في الشهر الحالي فقط) بتتحسب ضمن إجمالي المصروفات
        paid_row = conn.execute('''SELECT SUM(amount) as total FROM fn_obligations
                                   WHERE user_id = ? AND paid = 1 AND strftime('%Y-%m', due_date) = ?''',
                                (uid(), current_month)).fetchone()
        paid_obligations = paid_row['total'] if paid_row and paid_row['total'] else 0

        # المصروفات الفعلية = المعاملات + الالتزامات المدفوعة
        raw_expense = total_expense
        total_expense = raw_expense + paid_obligations

        # الميزانية = الدخل
        total_budget = total_income

        conn.close()

        # التوقع الذكي: 70% من مصاريف الشهر الحالي + 30% من الميزانية
        smart_prediction = round((total_expense * 0.7) + (total_budget * 0.3), 2)

        # مستوى الخطر
        if total_budget == 0:
            risk_level = "Low"
        elif total_expense > total_budget:
            risk_level = "High"
        elif total_expense > total_budget * 0.8:
            risk_level = "Medium"
        else:
            risk_level = "Low"

        return jsonify({
            "month": current_month,
            "planned_budget": (settings_of(uid()) or {}).get("monthly_budget"),
            "total_income": round(total_income, 2),
            "total_expense": round(total_expense, 2),
            "total_obligations": round(total_obligations, 2),
            "paid_obligations": round(paid_obligations, 2),
            "total_budget": round(total_budget, 2),
            "smart_prediction": smart_prediction,
            "risk_level": risk_level,
            "savings_potential": round(total_income - raw_expense - total_obligations, 2)
        })

    # ==============================
    # التحليلات والتوقعات
    # ==============================
    def _month_shift(year, month, delta):
        """يرجع (سنة، شهر) بعد إزاحة عدد شهور."""
        idx = year * 12 + (month - 1) + delta
        return idx // 12, idx % 12 + 1

    @bp.route('/api/analytics', methods=['GET'])
    def analytics():
        """توزيع المصروفات + اتجاه آخر 6 شهور + توقع آخر الشهر + توصيات"""
        conn = get_db()
        now = datetime.now()
        current_month = now.strftime('%Y-%m')
        month_start = current_month + '-01'
        days_in_month = calendar.monthrange(now.year, now.month)[1]
        day = now.day

        def one(sql, params=()):
            row = conn.execute(sql, params).fetchone()
            return (row[0] or 0) if row else 0

        # ---- الشهر الحالي ----
        income = one("SELECT SUM(amount) FROM fn_transactions WHERE user_id = ? AND txn_type='Income' AND strftime('%Y-%m', txn_date)=?", (uid(), current_month))
        spent_txn = one("SELECT SUM(amount) FROM fn_transactions WHERE user_id = ? AND txn_type='Expense' AND strftime('%Y-%m', txn_date)=?", (uid(), current_month))
        paid_ob = one("SELECT SUM(amount) FROM fn_obligations WHERE user_id = ? AND paid=1 AND strftime('%Y-%m', due_date) = ?", (uid(), current_month))
        unpaid_ob = one("SELECT SUM(amount) FROM fn_obligations WHERE user_id = ? AND paid=0 AND strftime('%Y-%m', due_date)=?", (uid(), current_month))
        spent_total = spent_txn + paid_ob

        # ---- توزيع الفئات (نفس منطق إجمالي المصروفات) ----
        cats = {}
        for r in conn.execute("""SELECT category, SUM(amount) AS t FROM fn_transactions
                                 WHERE user_id = ? AND txn_type='Expense' AND strftime('%Y-%m', txn_date)=?
                                 GROUP BY category""", (uid(), current_month)):
            cats[r['category'] or 'other'] = cats.get(r['category'] or 'other', 0) + r['t']
        for r in conn.execute("""SELECT category, SUM(amount) AS t FROM fn_obligations
                                 WHERE user_id = ? AND paid=1 AND strftime('%Y-%m', due_date) = ? GROUP BY category""", (uid(), current_month)):
            cats[r['category'] or 'other'] = cats.get(r['category'] or 'other', 0) + r['t']
        categories = sorted(
            [{"category": k, "amount": round(v, 2)} for k, v in cats.items()],
            key=lambda x: -x["amount"])

        # ---- اتجاه آخر 6 شهور ----
        trend = []
        for back in range(5, -1, -1):
            y, m = _month_shift(now.year, now.month, -back)
            ym = f"{y:04d}-{m:02d}"
            inc = one("SELECT SUM(amount) FROM fn_transactions WHERE user_id = ? AND txn_type='Income' AND strftime('%Y-%m', txn_date)=?", (uid(), ym))
            exp = one("SELECT SUM(amount) FROM fn_transactions WHERE user_id = ? AND txn_type='Expense' AND strftime('%Y-%m', txn_date)=?", (uid(), ym))
            ob = one("SELECT SUM(amount) FROM fn_obligations WHERE user_id = ? AND paid=1 AND strftime('%Y-%m', due_date)=?", (uid(), ym))
            trend.append({"month": ym, "income": round(inc, 2), "expense": round(exp + ob, 2)})
        trend[-1]["expense"] = round(spent_total, 2)  # نفس رقم الكارت

        # ---- التوقع ----
        projected_variable = (spent_txn / day) * days_in_month if spent_txn > 0 else 0
        projected_total = projected_variable + paid_ob + unpaid_ob
        if income <= 0:
            risk = "Low"
        elif projected_total > income:
            risk = "High"
        elif projected_total > income * 0.8:
            risk = "Medium"
        else:
            risk = "Low"
        predicted_savings = income - projected_total
        savings_pct = round(predicted_savings / income * 100) if income > 0 else 0

        # ---- التوصيات ----
        suggestions = []
        if income <= 0 and spent_total <= 0:
            suggestions.append({"name": "ابدأ بتسجيل دخلك ومصروفاتك", "detail": "التوقعات بتظهر بعد أول معاملات"})
        else:
            if categories and spent_total > 0:
                top = categories[0]
                suggestions.append({
                    "name": "أعلى فئة صرف هذا الشهر",
                    "detail": f"{top['category']} ({round(top['amount'] / spent_total * 100)}% من المصروفات)",
                    "key": top["category"]})
            if income > 0:
                if risk == "High":
                    suggestions.append({"name": "المتوقع يتجاوز دخلك", "detail": f"بزيادة {round(projected_total - income):,} ج.م، قلل المصروفات المتغيرة"})
                elif risk == "Medium":
                    suggestions.append({"name": "قريب من حد الدخل", "detail": "المتوقع أعلى من 80% من دخلك، راقب الصرف"})
                days_left = days_in_month - day + 1
                free = income - spent_total - unpaid_ob
                if free > 0:
                    suggestions.append({"name": "المتاح يوميًا لباقي الشهر", "detail": f"{round(free / days_left):,} ج.م في اليوم"})
                else:
                    suggestions.append({"name": "المتاح خلص", "detail": "الدخل ما بيغطيش باقي الشهر، أجّل المصروفات غير الضرورية"})
            planned = (settings_of(uid()) or {}).get("monthly_budget")
        if planned and spent_total > 0:
            left = planned - spent_total
            suggestions.append({"name": "ميزانيتك الشهرية", "detail": f"صرفت {round(spent_total):,} من {round(planned):,} ج.م"
                                + (f"، فاضل {round(left):,} ج.م" if left >= 0 else f"، أعلى منها بـ {round(-left):,} ج.م")})
        if unpaid_ob > 0:
                suggestions.append({"name": "التزامات لسه ما اتدفعتش", "detail": f"{round(unpaid_ob):,} ج.م مستحقة هذا الشهر"})

        conn.close()
        return jsonify({
            "month": current_month,
            "categories": categories,
            "trend": trend,
            "prediction": {
                "spent_so_far": round(spent_total, 2),
                "projected_expense": round(projected_total, 2),
                "income": round(income, 2),
                "risk_level": risk,
                "predicted_savings": round(predicted_savings, 2),
                "savings_percent": savings_pct,
            },
            "suggestions": suggestions,
            "planned_budget": (settings_of(uid()) or {}).get("monthly_budget"),
        })

    # ==============================
    # أهداف الادخار
    # ==============================
    def _parse_amount(value, label, allow_zero=False):
        """تحويل المبلغ لرقم والتأكد إنه صالح. بيرمي ValueError برسالة عربي."""
        try:
            number = float(value)
        except (TypeError, ValueError):
            raise ValueError(f"{label} لازم يكون رقم")
        if number != number or number in (float('inf'), float('-inf')):
            raise ValueError(f"{label} لازم يكون رقم صحيح")
        if number < 0 or (number == 0 and not allow_zero):
            raise ValueError(f"{label} مينفعش يكون سالب" if allow_zero
                             else f"{label} لازم يكون أكبر من صفر")
        return round(number, 2)

    @bp.route('/api/savings-goals', methods=['GET'])
    def get_savings_goals():
        """جلب كل أهداف الادخار"""
        conn = get_db()
        rows = conn.execute('SELECT * FROM fn_savings_goals WHERE user_id=? ORDER BY id DESC', (uid(),)).fetchall()
        conn.close()
        return jsonify([dict(row) for row in rows])

    @bp.route('/api/savings-goals', methods=['POST'])
    def add_savings_goal():
        """إضافة هدف ادخار جديد"""
        data = request.get_json(silent=True) or {}
        try:
            name = (data.get('name') or '').strip()
            if not name:
                raise ValueError("اسم الهدف مطلوب")
            target = _parse_amount(data.get('target_amount'), "المبلغ المستهدف")
            current = _parse_amount(data.get('current_amount') or 0, "المبلغ الحالي", allow_zero=True)
            deadline = (data.get('deadline') or '').strip()

            conn = get_db()
            cur = conn.execute('''INSERT INTO fn_savings_goals (user_id, name, target_amount, current_amount, deadline)
                                  VALUES (?, ?, ?, ?, ?)''', (uid(), name, target, current, deadline))
            conn.commit()
            goal_id = cur.lastrowid
            conn.close()
            record(f"بدأت هدف ادخار: {name}", "piggy")
            return jsonify({"status": "success", "message": "تم إضافة الهدف بنجاح", "id": goal_id})
        except ValueError as e:
            return jsonify({"status": "error", "message": str(e)}), 400
        except Exception as e:
            return jsonify({"status": "error", "message": str(e)}), 500

    @bp.route('/api/savings-goals/<int:goal_id>', methods=['PUT'])
    def update_savings_goal(goal_id):
        """تعديل هدف ادخار (الاسم / المبلغ المستهدف / المبلغ الحالي / الموعد) - أي حقل اختياري"""
        data = request.get_json(silent=True) or {}
        try:
            fields, values = [], []
            if 'name' in data:
                name = (data.get('name') or '').strip()
                if not name:
                    raise ValueError("اسم الهدف مطلوب")
                fields.append('name = ?')
                values.append(name)
            if 'target_amount' in data:
                fields.append('target_amount = ?')
                values.append(_parse_amount(data['target_amount'], "المبلغ المستهدف"))
            if 'current_amount' in data:
                fields.append('current_amount = ?')
                values.append(_parse_amount(data['current_amount'], "المبلغ الحالي", allow_zero=True))
            if 'deadline' in data:
                fields.append('deadline = ?')
                values.append((data.get('deadline') or '').strip())
            if not fields:
                raise ValueError("مفيش بيانات للتعديل")

            conn = get_db()
            cur = conn.execute(f"UPDATE fn_savings_goals SET {', '.join(fields)} WHERE id = ? AND user_id = ?",
                               (*values, goal_id, uid()))
            conn.commit()
            updated = cur.rowcount
            conn.close()
            if not updated:
                return jsonify({"status": "error", "message": "الهدف مش موجود"}), 404
            return jsonify({"status": "success", "message": "تم تحديث الهدف بنجاح"})
        except ValueError as e:
            return jsonify({"status": "error", "message": str(e)}), 400
        except Exception as e:
            return jsonify({"status": "error", "message": str(e)}), 500

    @bp.route('/api/savings-goals/<int:goal_id>', methods=['DELETE'])
    def delete_savings_goal(goal_id):
        """حذف هدف ادخار"""
        try:
            conn = get_db()
            cur = conn.execute('DELETE FROM fn_savings_goals WHERE id = ? AND user_id = ?', (goal_id, uid()))
            conn.commit()
            deleted = cur.rowcount
            conn.close()
            if not deleted:
                return jsonify({"status": "error", "message": "الهدف مش موجود"}), 404
            return jsonify({"status": "success", "message": "تم حذف الهدف"})
        except Exception as e:
            return jsonify({"status": "error", "message": str(e)}), 500

    @bp.route('/api/reset', methods=['POST'])
    def reset_data():
        """تصفير قسم واحد بس: income (الدخل) / expenses (المصروفات) / obligations (الالتزامات)"""
        data = request.get_json(silent=True) or {}
        scope = data.get('scope')
        queries = {
            'income': ("DELETE FROM fn_transactions WHERE txn_type = 'Income' AND user_id = ?", "تم تصفير الدخل"),
            'expenses': ("DELETE FROM fn_transactions WHERE txn_type = 'Expense' AND user_id = ?", "تم تصفير المصروفات"),
            'obligations': ("DELETE FROM fn_obligations WHERE user_id = ?", "تم تصفير الالتزامات"),
        }
        if scope not in queries:
            return jsonify({"status": "error", "message": "الصفحة قديمة في المتصفح. اعمل Refresh بـ Ctrl+F5 وجرب تاني"}), 400
        try:
            sql, message = queries[scope]
            conn = get_db()
            conn.execute(sql, (uid(),))
            conn.commit()
            conn.close()
            return jsonify({"status": "success", "message": message})
        except Exception as e:
            return jsonify({"status": "error", "message": str(e)}), 500


    return bp
