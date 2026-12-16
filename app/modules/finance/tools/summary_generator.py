import sqlite3
import json
from pathlib import Path
from datetime import datetime

def generate_summary_report():
    """إنشاء تقرير ملخص شامل"""
    conn = sqlite3.connect(str(Path(__file__).parent.parent / "finance.db"))
    conn.row_factory = sqlite3.Row

    # إجمالي الدخل والمصروفات والالتزامات
    current_month = datetime.now().strftime('%Y-%m')

    income = conn.execute('''SELECT SUM(amount) as total FROM transactions
                            WHERE txn_type = 'Income' AND strftime('%Y-%m', txn_date) = ?''',
                         (current_month,)).fetchone()['total'] or 0

    expenses = conn.execute('''SELECT SUM(amount) as total FROM transactions
                              WHERE txn_type = 'Expense' AND strftime('%Y-%m', txn_date) = ?''',
                           (current_month,)).fetchone()['total'] or 0

    obligations = conn.execute('''SELECT SUM(amount) as total FROM obligations
                                 WHERE strftime('%Y-%m', due_date) = ?''',
                             (current_month,)).fetchone()['total'] or 0

    # الفئات
    expense_categories = conn.execute('''SELECT category, SUM(amount) as total
                                        FROM transactions
                                        WHERE txn_type = 'Expense' AND strftime('%Y-%m', txn_date) = ?
                                        GROUP BY category''',
                                     (current_month,)).fetchall()

    obligation_categories = conn.execute('''SELECT category, SUM(amount) as total
                                          FROM obligations
                                          WHERE strftime('%Y-%m', due_date) = ?
                                          GROUP BY category''',
                                        (current_month,)).fetchall()

    report = {
        "month": current_month,
        "total_income": round(income, 2),
        "total_expenses": round(expenses, 2),
        "total_obligations": round(obligations, 2),
        "expense_by_category": [{"category": row["category"], "amount": round(row["total"], 2)}
                                for row in expense_categories],
        "obligation_by_category": [{"category": row["category"], "amount": round(row["total"], 2)}
                                   for row in obligation_categories],
        "generated_at": datetime.now().isoformat()
    }

    conn.close()

    # حفظ التقرير
    with open(Path(__file__).parent.parent / "outputs" / "summary.json", "w") as f:
        json.dump(report, f, indent=2)

    return report

if __name__ == '__main__':
    generate_summary_report()