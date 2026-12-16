"""Glow Up - تحميل موديلات الأمراض المحفوظة والتنبؤ بيها."""
import json
from pathlib import Path

import numpy as np
import pandas as pd

MODELS = Path(__file__).resolve().parent.parent / "models"


def _sigmoid(z):
    return 1 / (1 + np.exp(-z))


# ---------- السكر ----------
class _SavedPreprocess:
    """Same transform as preprocess.joblib (StandardScaler on the numbers + OneHotEncoder(drop='first')
    on gender/smoking), read from the fitted values exported in preprocess_params.json. Used only when
    the installed scikit-learn cannot open the original pickle (it was saved with 1.6.1)."""

    def __init__(self, path):
        p = json.load(open(path, encoding="utf-8"))
        self.numeric, self.categorical = p["numeric"], p["categorical"]
        self.mean, self.scale = np.array(p["mean"]), np.array(p["scale"])
        self.categories = p["categories"]

    def transform(self, frame):
        nums = (frame[self.numeric].to_numpy(dtype=float) - self.mean) / self.scale
        cats = []
        for col, values in zip(self.categorical, self.categories):
            for value in values[1:]:                      # drop="first"
                cats.append((frame[col].to_numpy() == value).astype(float))
        return np.column_stack([nums, *cats]) if cats else nums


def _load_preprocess():
    import warnings
    try:
        import joblib                            # not installed on the phone build: the JSON copy is used
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")          # version warnings: the fallback covers a real failure
            return joblib.load(MODELS / "preprocess.joblib")
    except Exception:            # noqa: BLE001 - version mismatch of scikit-learn / no joblib
        return _SavedPreprocess(MODELS / "preprocess_params.json")


_prep = _load_preprocess()
_cfg = json.load(open(MODELS / "config.json", encoding="utf-8"))
_labs = np.load(MODELS / "logreg_diabetes.npz")
_nolabs = np.load(MODELS / "logreg_nolabs.npz")


def predict_diabetes(age, gender, bmi, smoking, hba1c=None, glucose=None):
    """gender: Female/Male | smoking: Never/Former/Current"""
    has_labs = hba1c is not None and glucose is not None
    row = pd.DataFrame([{
        "age": age, "gender": gender, "bmi": bmi, "smoking": smoking,
        "HbA1c_level": hba1c if has_labs else 0.0,   # قيمة وهمية، بتتشال في نسخة من غير تحاليل
        "glucose": glucose if has_labs else 0.0,
    }])
    x = np.asarray(_prep.transform(row), dtype=float)
    if has_labs:
        p = float(_sigmoid(x @ _labs["w"] + float(_labs["b"]))[0])
        thr, model = _cfg["with_labs_threshold"], "with_labs"
    else:
        x = np.delete(x, _cfg["no_labs_drop_cols"], axis=1)
        p = float(_sigmoid(x @ _nolabs["w"] + float(_nolabs["b"]))[0])
        thr, model = _cfg["no_labs_threshold"], "no_labs"
    level = "high" if p >= thr else ("medium" if p >= thr / 2 else "low")
    return {"probability": round(p, 4), "level": level, "threshold": thr, "model": model}


# ---------- القلب ----------
_heart_cfg = json.load(open(MODELS / "heart_config.json", encoding="utf-8"))
_heart = {name: np.load(MODELS / f"heart_logreg_{name}.npz") for name in _heart_cfg["variants"]}


def predict_heart(age, gender, bmi, smoke, alco, active,
                  ap_hi=None, ap_lo=None, cholesterol=None, gluc=None):
    """gender: Female/Male | smoke, alco, active: 0/1 | cholesterol, gluc: 1 أو 2 أو 3"""
    has_bp = ap_hi is not None and ap_lo is not None
    has_labs = has_bp and cholesterol is not None and gluc is not None
    variant = "A_full" if has_labs else ("B_no_labs" if has_bp else "C_basic")

    values = {"age": age, "male": 1 if gender == "Male" else 0, "bmi": bmi,
              "ap_hi": ap_hi, "ap_lo": ap_lo, "cholesterol": cholesterol, "gluc": gluc,
              "smoke": smoke, "alco": alco, "active": active}
    m = _heart[variant]
    x = np.array([values[c] for c in _heart_cfg["variants"][variant]], dtype=float)
    p = float(_sigmoid(((x - m["mu"]) / m["sd"]) @ m["w"] + float(m["b"])))
    thr = _heart_cfg["threshold"]
    level = "high" if p >= thr else ("medium" if p >= thr / 2 else "low")
    return {"probability": round(p, 4), "level": level, "threshold": thr, "model": variant}


# ---------- الضغط ----------
_htn_cfg = json.load(open(MODELS / "htn_config.json", encoding="utf-8"))
_htn = {name: np.load(MODELS / f"htn_logreg_{name}.npz") for name in _htn_cfg["variants"]}


def classify_blood_pressure(ap_hi, ap_lo):
    """تصنيف مباشر لقراءة الضغط بقواعد ESC/WHO (من غير موديل). توعية مش تشخيص."""
    if ap_hi > 180 or ap_lo > 120:
        return "crisis"
    if ap_hi >= 160 or ap_lo >= 100:
        return "high_stage2"
    if ap_hi >= 140 or ap_lo >= 90:
        return "high_stage1"
    if ap_hi >= 130 or ap_lo >= 85:
        return "elevated"
    if ap_hi < 90 or ap_lo < 60:
        return "low_bp"
    return "normal"


def predict_hypertension(age, gender, bmi, smoke, alco, active, cholesterol=None, gluc=None):
    """تقدير خطر الضغط المرتفع لما مفيش قياس. gender: Female/Male | smoke, alco, active: 0/1"""
    variant = "H_A" if (cholesterol is not None and gluc is not None) else "H_B"
    values = {"age": age, "male": 1 if gender == "Male" else 0, "bmi": bmi,
              "cholesterol": cholesterol, "gluc": gluc,
              "smoke": smoke, "alco": alco, "active": active}
    m = _htn[variant]
    x = np.array([values[c] for c in _htn_cfg["variants"][variant]], dtype=float)
    p = float(_sigmoid(((x - m["mu"]) / m["sd"]) @ m["w"] + float(m["b"])))
    thr = _htn_cfg["threshold"][variant]
    level = "high" if p >= thr else ("medium" if p >= thr / 2 else "low")
    return {"probability": round(p, 4), "level": level, "threshold": thr, "model": variant}


# ---------- التجميع: تقييم كامل للمستخدم ----------
FAMILY_FACTOR = {"diabetes": 2.0, "heart": 1.5}   # معاملات على الـ odds (تقريبية من أبحاث، مش من الموديل)


def adjust_for_family(p, disease, has_family_history):
    if not has_family_history:
        return p
    p = min(max(p, 1e-6), 1 - 1e-6)
    odds = p / (1 - p) * FAMILY_FACTOR[disease]
    return odds / (1 + odds)


def _level(p, thr):
    return "high" if p >= thr else ("medium" if p >= thr / 2 else "low")


def assess_all(profile):
    """
    profile (dict):
      مطلوب: age, gender (Female/Male), height_cm, weight_kg, smoking (Never/Former/Current),
             alcohol (0/1), active (0/1)
      اختياري: ap_hi, ap_lo (الضغط) | hba1c, glucose (تحاليل السكر) | cholesterol, gluc (1 أو 2 أو 3)
               family_diabetes, family_heart (True/False)
    """
    p = profile
    bmi = p["weight_kg"] / (p["height_cm"] / 100) ** 2
    smoke_now = 1 if p["smoking"] == "Current" else 0

    # --- السكر ---
    d = predict_diabetes(p["age"], p["gender"], bmi, p["smoking"], p.get("hba1c"), p.get("glucose"))
    d_adj = adjust_for_family(d["probability"], "diabetes", p.get("family_diabetes", False))

    # --- القلب ---
    h = predict_heart(p["age"], p["gender"], bmi, smoke_now, p["alcohol"], p["active"],
                      ap_hi=p.get("ap_hi"), ap_lo=p.get("ap_lo"),
                      cholesterol=p.get("cholesterol"), gluc=p.get("gluc"))
    h_adj = adjust_for_family(h["probability"], "heart", p.get("family_heart", False))

    # --- الضغط: قياس مباشر لو موجود، غير كده موديل ---
    if p.get("ap_hi") is not None and p.get("ap_lo") is not None:
        bp = {"method": "measured", "category": classify_blood_pressure(p["ap_hi"], p["ap_lo"])}
    else:
        r = predict_hypertension(p["age"], p["gender"], bmi, smoke_now, p["alcohol"], p["active"],
                                 p.get("cholesterol"), p.get("gluc"))
        bp = {"method": "model", **r}

    return {
        "bmi": round(bmi, 1),
        "diabetes": {"probability": round(d_adj, 4), "level": _level(d_adj, d["threshold"]),
                     "threshold": d["threshold"], "model": d["model"],
                     "family_adjusted": bool(p.get("family_diabetes", False))},
        "heart": {"probability": round(h_adj, 4), "level": _level(h_adj, h["threshold"]),
                  "threshold": h["threshold"], "model": h["model"],
                  "family_adjusted": bool(p.get("family_heart", False))},
        "blood_pressure": bp,
        "disclaimer": "تقدير مبدئي للتوعية، مش تشخيص طبي. استشر دكتور.",
    }


# ---------- تقييم كل مرض لوحده (للواجهة) ----------
DISCLAIMER = "تقدير مبدئي للتوعية، مش تشخيص طبي. استشر دكتور."


def _bmi(p):
    return p["weight_kg"] / (p["height_cm"] / 100) ** 2


def assess_diabetes(p):
    bmi = _bmi(p)
    d = predict_diabetes(p["age"], p["gender"], bmi, p["smoking"], p.get("hba1c"), p.get("glucose"))
    prob = adjust_for_family(d["probability"], "diabetes", p.get("family_diabetes", False))
    return {"bmi": round(bmi, 1), "probability": round(prob, 4), "level": _level(prob, d["threshold"]),
            "threshold": d["threshold"], "model": d["model"],
            "family_adjusted": bool(p.get("family_diabetes", False))}


def assess_heart(p):
    bmi = _bmi(p)
    smoke_now = 1 if p["smoking"] == "Current" else 0
    h = predict_heart(p["age"], p["gender"], bmi, smoke_now, p["alcohol"], p["active"],
                      ap_hi=p.get("ap_hi"), ap_lo=p.get("ap_lo"),
                      cholesterol=p.get("cholesterol"), gluc=p.get("gluc"))
    prob = adjust_for_family(h["probability"], "heart", p.get("family_heart", False))
    return {"bmi": round(bmi, 1), "probability": round(prob, 4), "level": _level(prob, h["threshold"]),
            "threshold": h["threshold"], "model": h["model"],
            "family_adjusted": bool(p.get("family_heart", False))}


def assess_hypertension(p):
    bmi = _bmi(p)
    if p.get("ap_hi") is not None and p.get("ap_lo") is not None:
        return {"bmi": round(bmi, 1), "method": "measured",
                "category": classify_blood_pressure(p["ap_hi"], p["ap_lo"]),
                "ap_hi": p["ap_hi"], "ap_lo": p["ap_lo"]}
    smoke_now = 1 if p["smoking"] == "Current" else 0
    r = predict_hypertension(p["age"], p["gender"], bmi, smoke_now, p["alcohol"], p["active"],
                             p.get("cholesterol"), p.get("gluc"))
    return {"bmi": round(bmi, 1), "method": "model", **r}


# ---------- فحص البيت (3 أيام فأكتر) ----------
def _avg(values):
    return sum(values) / len(values)


def evaluate_home_bp(readings):
    """readings: [{date, slot: morning/evening, sys, dia}]. متوسط 135/85 أو أعلى = مؤشر ارتفاع."""
    n = len(readings)
    days = len({r["date"] for r in readings})
    a_sys = _avg([r["sys"] for r in readings])
    a_dia = _avg([r["dia"] for r in readings])

    def by_slot(slot):
        part = [r for r in readings if r["slot"] == slot]
        if not part:
            return None
        return {"n": len(part), "sys": round(_avg([r["sys"] for r in part])),
                "dia": round(_avg([r["dia"] for r in part]))}

    if a_sys >= 135 or a_dia >= 85:
        verdict = "indicative_high"
    elif a_sys >= 130 or a_dia >= 80:
        verdict = "borderline"
    else:
        verdict = "normal"
    return {"n": n, "days": days, "avg_sys": round(a_sys), "avg_dia": round(a_dia),
            "morning": by_slot("morning"), "evening": by_slot("evening"),
            "verdict": verdict,
            "urgent": any(r["sys"] > 180 or r["dia"] > 120 for r in readings),
            "reliability": "strong" if (n >= 12 and days >= 3) else "ok"}


def evaluate_home_glucose(readings):
    """readings: [{date, value}] سكر صايم mg/dL. 126 أو أعلى = نطاق السكر، 100 إلى 125 = ما قبل السكر."""
    values = [r["value"] for r in readings]
    avg = _avg(values)
    if avg >= 126:
        verdict = "diabetes_range"
    elif avg >= 100 or any(v >= 126 for v in values):
        verdict = "prediabetes_range"
    else:
        verdict = "normal"
    return {"n": len(values), "days": len({r["date"] for r in readings}),
            "avg": round(avg), "min": min(values), "max": max(values),
            "verdict": verdict,
            "low_flag": any(v < 70 for v in values),
            "very_high_flag": any(v >= 300 for v in values)}
# ---------- مؤشر الـ Glow Up الصحي والتذكيرات الطبية ----------
def glowup_summary(profile):
    """يحسب مؤشر الصحة الحيوية (0-100)، العمر الصحي، والتذكيرات الطبية الذكية."""
    res = assess_all(profile)
    age = profile["age"]
    bmi = res["bmi"]

    # 1. تحويل احتمالات الخطر لسكور صحة من 100
    p_d = res["diabetes"]["probability"]
    p_h = res["heart"]["probability"]
    if res["blood_pressure"]["method"] == "measured":
        bp_pen = {"low_bp": 0.15,"normal": 0.05, "elevated": 0.20, "high_stage1": 0.45,
                  "high_stage2": 0.70, "crisis": 0.95}[res["blood_pressure"]["category"]]
    else:
        bp_pen = res["blood_pressure"]["probability"]

    raw_risk = 0.40 * p_h + 0.30 * p_d + 0.30 * bp_pen
    score = int(round(max(15, min(99, 100 * (1 - raw_risk * 0.85)))))

    # 2. تقدير العمر الصحي (Health Age) مقارنة بالعمر الحقيقي
    delta_age = 0.0
    if bmi >= 30:
        delta_age += 3.5
    elif bmi >= 25:
        delta_age += 1.5
    elif 18.5 <= bmi < 25:
        delta_age -= 1.0

    if profile["smoking"] == "Current":
        delta_age += 4.0
    if profile.get("active") == 1:
        delta_age -= 2.5
    else:
        delta_age += 1.5

    if res["blood_pressure"]["method"] == "measured":
        cat = res["blood_pressure"]["category"]
        if cat in ("high_stage1", "high_stage2", "crisis"):
            delta_age += 3.0
    elif bp_pen >= 0.3:
        delta_age += 2.0

    health_age = max(18, int(round(age + delta_age)))

    # 3. توليد تذكيرات طبية مخصصة حسب حالة المستخدم
    reminders = []
    if profile.get("ap_hi") is None:
        reminders.append({
            "id": "rem_bp_check", "freq": "أسبوعي",
            "title": "قياس ضغط الدم",
            "desc": "قيس ضغطك مرتين في الصباح والمساء وسجلهم لتحديث مؤشر القلب والضغط."
        })
    elif res["blood_pressure"].get("category") not in ("normal", None):
        reminders.append({
            "id": "rem_bp_follow", "freq": "كل 3 أيام",
            "title": "متابعة ضغط الدم",
            "desc": "قراءتك الأخيرة أعلى من الطبيعي؛ تابع الضغط بعد 5 دقايق راحة وقلل الصوديوم."
        })

    if profile.get("hba1c") is None:
        reminders.append({
            "id": "rem_hba1c", "freq": "كل 3 شهور",
            "title": "تحليل السكر التراكمي (HbA1c)",
            "desc": "إضافة تحليل HbA1c وسكر صايم بترفع دقة تقييم السكر لأكثر من 95%."
        })

    if bmi >= 25:
        target_w = round(24.5 * ((profile["height_cm"] / 100) ** 2), 1)
        reminders.append({
            "id": "rem_weight", "freq": "أسبوعي",
            "title": f"متابعة الوزن (الهدف الصحي: {target_w} كجم)",
            "desc": "نزول 5% من الوزن بيحسن حساسية الإنسولين وضغط الدم بشكل ملحوظ."
        })

    if profile.get("active") == 0:
        reminders.append({
            "id": "rem_walk", "freq": "يومي",
            "title": "مشي سريع 30 دقيقة",
            "desc": "150 دقيقة نشاط أسبوعياً بتقلل خطر أمراض القلب والضغط وتصغّر عمرك الصحي."
        })

    if profile["smoking"] == "Current":
        reminders.append({
            "id": "rem_smoke", "freq": "يومي",
            "title": "تحدي تقليل التدخين",
            "desc": "تقليل السجاير النهاردة بيحسن مرونة الأوعية الدموية وضغط الدم خلال أسابيع."
        })

    if not reminders:
        reminders.append({
            "id": "rem_maintain", "freq": "شهري",
            "title": "فحص دوري وقائي",
            "desc": "مؤشراتك ممتازة! حافظ على قياس الوزن والضغط مرة شهرياً للحفاظ على الـ Glow Up."
        })

    return {
        "score": score,
        "health_age": health_age,
        "real_age": age,
        "assessment": res,
        "reminders": reminders,
        "disclaimer": DISCLAIMER,
    }