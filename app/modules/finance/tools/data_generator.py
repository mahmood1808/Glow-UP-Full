"""
Personal Finance Synthetic Data Generator
لنظام GLOWUP - وحدة التمويل الشخصي
"""

import pandas as pd
import numpy as np
import random
from datetime import datetime, timedelta

# ==============================
# التكوينات الأساسية
# ==============================
RANDOM_SEED = 42
np.random.seed(RANDOM_SEED)
random.seed(RANDOM_SEED)

NUM_USERS = 10          # عدد المستخدمين الوهميين
MONTHS = 24             # 24 شهر لكل مستخدم
START_DATE = datetime(2023, 1, 1)
CURRENCY = "EGP"

# الشهور التي يزيد فيها الصرف (رمضان، موسم المدارس، الأعياد)
HIGH_SPEND_MONTHS = [4, 8, 9]  # أبريل (رمضان)، أغسطس، سبتمبر (مدارس)

# أنماط المستخدمين والدخل الشهري المتوقع (min, max)
USER_TYPES = {
    "Student":      (1500, 4000),
    "EntryLevel":   (6000, 12000),
    "Freelancer":   (3000, 30000),
    "MidLevel":     (12000, 25000),
    "Family":       (20000, 45000),
    "IslamicTrader": (15000, 80000),  # تاجر يلتزم بالمبادئ الإسلامية
    "IslamicInvestor": (8000, 40000),   # مستثمر يلتزم بالمبادئ الإسلامية
    "ZakatPayer":   (5000, 25000),    # دافع الزكاة
    "HajjSaver":    (10000, 35000),   # مدخر للحج والعمرة
}

# فئات التمويل الإسلامي (متوافقة مع الشريعة)
ISLAMIC_CATEGORIES = {
    "murabaha": ["شراء بالتقسيط", "بيع الآجل", "مرابحة"],
    "ijara": ["تأجير تمويلي", "إيجار منتهى بالتمليك", "إجارة"],
    "musharaka": ["شراكة", "مضاربة", "استثمار مشترك"],
    "mudharaba": ["استثمار بالعمل", "مضاربة"],
    "sukuk": ["صكوك", "صكوك إسلامية"],
    "waqf": ["وقف", "صدقة جارية"],
    "zakat": ["زكاة", "الزكاة الواجبة"],
    "hajj": ["الحج", "العمرة", "نفقات الحج"],
    "umrah": ["العمرة", "نفقات العمرة"],
    "sadaqah": ["صدقة", "صدقة واجبة"],
    "qard": ["قرض حسن", "قرض إسلامي"],
    "infaq": ["إنفاق خيري", "تبرع"],
}

# فئات المصروفات المصرية (key = اسم داخلي للنماذج، value = أمثلة للعرض)
CATEGORIES = {
    "housing": ["إيجار", "كهرباء", "مياه", "غاز", "إنترنت", "موبايل"],
    "food": ["مطاعم", "سوبر ماركت", "كافيه", "وجبات سريعة"],
    "transport": ["مترو", "أوبر", "تاكسي", "بنزين", "أتوبيس"],
    "health": ["دكتور", "دواء", "تأمين"],
    "education": ["مدرسة", "دورات", "كتب"],
    "entertainment": ["نترFLIX", "نزهات", "ألعاب"],
    "shopping": ["ملابس", "إلكترونيات", "أدوات منزلية"],
    "debt": ["قرض", "بطاقة ائتمان", "أقساط"],
    "savings": ["صندوق طوارئ", "استثمار"],
    "other": ["أخرى"],
}

# نسب الصرف المتوقعة لكل فئة من الدخل (تقريبية)
CATEGORY_SHARES = {
    "housing": 0.25,
    "food": 0.20,
    "transport": 0.10,
    "health": 0.05,
    "education": 0.05,
    "entertainment": 0.05,
    "shopping": 0.10,
    "debt": 0.10,
    "savings": 0.05,
    "other": 0.05,
}

# معدل ضريبة الزكاة (2.5%)
ISLAMIC_TAX_RATE = 0.025


def generate_user_profile(user_id: int, user_type: str) -> dict:
    """يولد بروفايل مالي لمستخدم واحد."""
    income_min, income_max = USER_TYPES[user_type]
    monthly_income = round(random.uniform(income_min, income_max), 2)

    # الميزانية الشهرية = نسبة من الدخل (عادة 70-90%)
    budget_ratio = round(random.uniform(0.70, 0.90), 2)
    monthly_budget = round(monthly_income * budget_ratio, 2)

    # هدف ادخار شهري
    saving_goal = round(monthly_income * 0.10, 2)

    return {
        "user_id": user_id,
        "user_type": user_type,
        "monthly_income": monthly_income,
        "monthly_budget": monthly_budget,
        "saving_goal": saving_goal,
        "currency": CURRENCY,
    }

def is_islamic_user(user_type: str) -> bool:
    """التحقق مما إذا كان نوع المستخدم من نوع المستخدم الإسلامي."""
    return user_type.startswith("Islamic")

def get_islamic_portfolio_allocation(user_type: str) -> dict:
    """الحصول على تخصيص المحفظة الاستثماري للمستخدم الإسلامي."""
    # توزيع المستويات بناءً على نوع المستخدم
    if user_type == "IslamicInvestor":
        return {
            "cash": 0.20,
            "sukuk": 0.30,
            "musharaka": 0.20,
            "ijara": 0.10,
            "mudharaba": 0.15,
            "traditional": 0.05
        }
    elif user_type == "IslamicTrader":
        return {
            "cash": 0.10,
            "sukuk": 0.25,
            "musharaka": 0.25,
            "ijara": 0.15,
            "mudharaba": 0.15,
            "traditional": 0.10
        }
    else:
        # أنواع مستخدمين إسلاميين أخرى
        return {
            "cash": 0.15,
            "sukuk": 0.20,
            "musharaka": 0.15,
            "ijara": 0.10,
            "mudharaba": 0.10,
            "traditional": 0.30
        }


def generate_transactions(profile: dict, year: int, month: int) -> list:
    """يولد قائمة معاملات لشهر واحد لمستخدم."""
    transactions = []
    user_id = profile["user_id"]
    monthly_income = profile["monthly_income"]
    monthly_budget = profile["monthly_budget"]
    
    # أيام الشهر
    if month == 12:
        next_month = datetime(year + 1, 1, 1)
    else:
        next_month = datetime(year, month + 1, 1)
    num_days = (next_month - datetime(year, month, 1)).days
    
    # هل هذا شهر إنفاق عالي؟
    is_high_spend = month in HIGH_SPEND_MONTHS
    
    # -------------------
    # 1. الدخل (Income)
    # -------------------
    # للدوام: دخل ثابت شهرياً
    # للفريلانسر: دخل متقلب (+/- 30%)
    if profile["user_type"] == "Freelancer":
        income_variation = random.uniform(0.7, 1.3)
        actual_income = monthly_income * income_variation
    else:
        actual_income = monthly_income

    # للمستخدمين الإسلاميين: تطبيق معدل ضريبة الزكاة
    if is_islamic_user(profile["user_type"]):
        actual_income = actual_income * (1 - ISLAMIC_TAX_RATE)
    
    income_date = datetime(year, month, random.randint(1, 28))
    transactions.append({
        "user_id": user_id,
        "date": income_date.strftime("%Y-%m-%d"),
        "transaction_type": "Income",
        "category": "salary",
        "subcategory": "مرتب",
        "amount": round(actual_income, 2),
        "description": "مرتب شهري",
        "account": "البنك",
        "monthly_budget": monthly_budget,
    })
    
    # -------------------
    # 2. المصروفات (Expenses)
    # -------------------
    # مجموع المصروف المستهدف من الميزانية
    total_expense_target = monthly_budget * random.uniform(0.6, 0.95)

    if is_high_spend:
        total_expense_target *= 1.2  # زيادة في مواسم الإنفاق

    remaining_target = total_expense_target

    # اختيار الفئات المناسبة بناءً على نوع المستخدم
    if user_type.startswith("Islamic"):
        # للمستثمرين المسلمين، نستخدم فئات التمويل الإسلامي
        categories_to_use = ISLAMIC_CATEGORIES
        shares = {"murabaha": 0.3, "ijara": 0.2, "musharaka": 0.15, "mudharaba": 0.15,
                 "sukuk": 0.1, "waqf": 0.03, "zakat": 0.03, "hajj": 0.02,
                 "umrah": 0.02, "sadaqah": 0.02, "qard": 0.02, "infaq": 0.02}
        # إضافة الفئات التقليدية بشكل أقل للدمج
        for cat_key, cat_examples in CATEGORIES.items():
            if cat_key not in categories_to_use:
                categories_to_use[cat_key] = cat_examples
                shares[cat_key] = 0.05
    else:
        # للمستثمرين التقليديين
        categories_to_use = CATEGORIES
        shares = CATEGORY_SHARES

    # توزيع المصروف على الفئات حسب النسب
    for cat_key, cat_examples in categories_to_use.items():
        if remaining_target <= 0:
            break

        share = shares.get(cat_key, 0.05)
        cat_amount = total_expense_target * share

        # عدد المعاملات لهذه الفئة في الشهر (1-4 معاملة)
        num_tx = random.randint(1, 4)
        per_tx = cat_amount / num_tx if num_tx > 0 else 0

        for _ in range(num_tx):
            if remaining_target <= 0:
                break

            # مقدار كل معاملة مع تباين بسيط
            tx_amount = round(max(per_tx * random.uniform(0.6, 1.4), 5.0), 2)

            # لا نتجاوز الهدف المتبقي
            if tx_amount > remaining_target:
                tx_amount = round(remaining_target, 2)

            day = random.randint(1, num_days)
            tx_date = datetime(year, month, day)

            transactions.append({
                "user_id": user_id,
                "date": tx_date.strftime("%Y-%m-%d"),
                "transaction_type": "Expense",
                "category": cat_key,
                "subcategory": random.choice(cat_examples),
                "amount": round(tx_amount, 2),
                "description": f"دفعة {random.choice(cat_examples)}",
                "account": random.choice(["الكاش", "البطاقة", "المحفظة"]),
                "monthly_budget": monthly_budget,
            })

            remaining_target -= tx_amount

    return transactions


def generate_dataset(num_users: int = NUM_USERS, months: int = MONTHS) -> pd.DataFrame:
    """يولد كامل بيانات مجموعة البيانات."""
    all_transactions = []
    all_profiles = []
    
    for uid in range(1, num_users + 1):
        user_type = random.choice(list(USER_TYPES.keys()))
        profile = generate_user_profile(uid, user_type)
        all_profiles.append(profile)
        
        current = START_DATE
        for _ in range(months):
            year = current.year
            month = current.month
            txs = generate_transactions(profile, year, month)
            all_transactions.extend(txs)
            
            # شهر تالي
            if month == 12:
                current = datetime(year + 1, 1, 1)
            else:
                current = datetime(year, month + 1, 1)
    
    df = pd.DataFrame(all_transactions)
    df["date"] = pd.to_datetime(df["date"])
    df = df.sort_values(["user_id", "date"]).reset_index(drop=True)
    
    profiles_df = pd.DataFrame(all_profiles)
    
    return df, profiles_df


# ==============================
# تشغيل المولد وحفظ الملفات
# ==============================
if __name__ == "__main__":
    print("جاري توليد البيانات المصرية...")
    df, profiles = generate_dataset(num_users=NUM_USERS, months=MONTHS)
    
    # حفظ في فولدر data (relative to project root)
    df.to_csv("data/egyptian_finance_data.csv", index=False, encoding="utf-8-sig")
    profiles.to_csv("data/user_profiles.csv", index=False, encoding="utf-8-sig")
    
    print(f"تم توليد {len(df)} معاملة لـ {NUM_USERS} مستخدم على مدى {MONTHS} شهر.")
    print(f"ملفات الحفظ: data/egyptian_finance_data.csv, data/user_profiles.csv")
    print("\nعينة من البيانات:")
    print(df.head(10))