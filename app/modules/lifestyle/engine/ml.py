"""Loads the two trained models and wraps their prediction logic.

Expected files inside the `models/` folder (created in the Colab notebook):
    habit_adherence_model.pkl      Model 1 (Linear Regression)
    habit_adherence_features.pkl   list of the 9 feature names, in order
    productivity_model.pkl         Model 2 (XGBoost classifier)
    productivity_meta.pkl          {"features": [...], "classes": {0:"Low",1:"Moderate",2:"High"}}
"""
import json
import math
import os

import numpy as np
import pandas as pd

try:
    import joblib
except ImportError:          # phone build: the portable JSON copies of the models are used instead
    joblib = None

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
MODELS_DIR = os.environ.get("LH_MODELS", os.path.join(os.path.dirname(BASE_DIR), "models"))

FILES = {
    "habit_model": "habit_adherence_model.pkl",
    "habit_features": "habit_adherence_features.pkl",
    "prod_model": "productivity_model.pkl",
    "prod_meta": "productivity_meta.pkl",
}

# Same clipping bounds the models were trained with (1% / 99% quantiles).
CLIP = {
    "steps": (1534.11, 20223.79),
    "exercise_minutes": (0.0, 90.0),
    "caffeine_mg": (5.0, 800.0),
    "screen_time_hours": (2.0, 13.5),
}

_loaded = {}
_errors = {}


class ModelUnavailable(Exception):
    pass


class PortableXGB:
    """XGBoost multi:softprob trees exported to JSON (tools/export_portable_models.py).
    Same maths as the booster: margin = base_score[class] + sum of the class's tree leaves, then softmax."""

    def __init__(self, doc):
        self.trees, self.tree_info = doc["trees"], doc["tree_info"]
        self.base, self.k = doc["base_score"], doc["num_class"]
        self.classes_ = list(range(self.k))

    def _margin(self, x):
        out = list(self.base)
        for t, cls in zip(self.trees, self.tree_info):
            left, right, feat, cond, dleft = t["left"], t["right"], t["feat"], t["cond"], t["dleft"]
            n = 0
            while left[n] != -1:
                v = x[feat[n]]
                if v is None or (isinstance(v, float) and math.isnan(v)):
                    n = left[n] if dleft[n] else right[n]
                else:
                    n = left[n] if v < cond[n] else right[n]
            out[cls] += cond[n]                # a leaf keeps its value in split_conditions
        return out

    def predict_proba(self, X):
        rows = X.to_numpy(dtype=float) if hasattr(X, "to_numpy") else np.asarray(X, dtype=float)
        res = []
        for x in rows:
            z = self._margin(list(x))
            mx = max(z)
            e = [math.exp(a - mx) for a in z]
            s = sum(e)
            res.append([a / s for a in e])
        return np.array(res)


class PortableLinear:
    def __init__(self, doc):
        self.coef, self.intercept = np.array(doc["coef"], dtype=float), float(doc["intercept"])

    def predict(self, X):
        rows = X.to_numpy(dtype=float) if hasattr(X, "to_numpy") else np.asarray(X, dtype=float)
        return rows @ self.coef + self.intercept


def _load_portable():
    """JSON copies of the models (used when joblib / xgboost / a matching scikit-learn are not available)."""
    out = {}
    hp = os.path.join(MODELS_DIR, "habit_adherence_portable.json")
    pp = os.path.join(MODELS_DIR, "productivity_portable.json")
    if os.path.exists(hp):
        doc = json.load(open(hp, encoding="utf-8"))
        out["habit_model"], out["habit_features"] = PortableLinear(doc), doc["features"]
    if os.path.exists(pp):
        doc = json.load(open(pp, encoding="utf-8"))
        out["prod_model"] = PortableXGB(doc)
        out["prod_meta"] = {"features": doc["features"], "classes": {int(k): v for k, v in doc["classes"].items()}}
    return out


def load_models():
    _loaded.clear()
    _errors.clear()
    import warnings
    for key, fname in FILES.items():
        path = os.path.join(MODELS_DIR, fname)
        try:
            if joblib is None:
                raise ImportError("joblib is not installed")
            with warnings.catch_warnings():
                warnings.simplefilter("ignore")        # library version notes; real failures are reported below
                _loaded[key] = joblib.load(path)
        except Exception as e:  # missing file, missing xgboost, version mismatch...
            _errors[key] = "%s: %s: %s" % (fname, type(e).__name__, e)
    # fill whatever could not be opened from the portable JSON copies (same trained values)
    portable = _load_portable()
    pairs = (("habit_model", "habit_features"), ("prod_model", "prod_meta"))
    for pair in pairs:
        if not all(k in _loaded for k in pair) and all(k in portable for k in pair):
            for k in pair:
                _loaded[k] = portable[k]
                _errors.pop(k, None)


def status():
    def part(keys):
        return {
            "ready": all(k in _loaded for k in keys),
            "errors": [_errors[k] for k in keys if k in _errors],
        }

    return {
        "habit_adherence": part(["habit_model", "habit_features"]),
        "productivity": part(["prod_model", "prod_meta"]),
        "models_dir": MODELS_DIR,
    }


def bedtime_to_num(t):
    """'02:10' -> 8.17 (hours after 6 PM). Same formula as the notebook."""
    if t is None or t == "" or (isinstance(t, float) and np.isnan(t)):
        return None
    h, m = [int(x) for x in str(t).split(":")[:2]]
    return ((h + m / 60.0) - 18) % 24


def _need(part):
    st = status()[part]
    if not st["ready"]:
        raise ModelUnavailable(
            "الموديل مش محمّل. لو المشكلة xgboost، شغّل run.bat تاني عشان يثبت المكتبات. %s"
            % "; ".join(st["errors"])
        )


def clip_inputs(feat):
    f = dict(feat)
    for k, (lo, hi) in CLIP.items():
        if f.get(k) is not None:
            f[k] = float(min(max(float(f[k]), lo), hi))
    return f


# ---------------------------------------------------------------- Model 2
def _prod_proba(f):
    meta = _loaded["prod_meta"]
    model = _loaded["prod_model"]
    features = meta["features"]
    X = pd.DataFrame([[float(f[c]) for c in features]], columns=features)
    proba = model.predict_proba(X)[0]
    names = meta["classes"]
    return {names[int(c)]: float(p) for c, p in zip(model.classes_, proba)}


def predict_productivity(feat):
    _need("productivity")
    f = clip_inputs(feat)
    probs = _prod_proba(f)
    label = max(probs, key=probs.get)
    used = {c: f[c] for c in _loaded["prod_meta"]["features"]}   # only the numeric model inputs
    return {"label": label, "probabilities": probs, "features_used": used}


SCENARIOS = [
    ("تنام ساعة زيادة", "sleep_hours", 1.0),
    ("تتمرن 20 دقيقة زيادة", "exercise_minutes", 20.0),
    ("تمشي 2,000 خطوة زيادة", "steps", 2000.0),
    ("تقلل الكافيين 100 ملجم", "caffeine_mg", -100.0),
    ("تقلل الشاشات ساعة", "screen_time_hours", -1.0),
    ("تنام بدري ساعة", "bedtime_num", -1.0),
]


def what_if(feat):
    """For each small change, how much does the chance of a High day move?"""
    _need("productivity")
    base_f = clip_inputs(feat)
    base_high = _prod_proba(base_f)["High"]
    out = []
    for text, key, delta in SCENARIOS:
        f = dict(base_f)
        f[key] = f[key] + delta
        if key == "sleep_hours":
            f[key] = min(f[key], 12.0)
        f = clip_inputs(f)
        new_high = _prod_proba(f)["High"]
        out.append({
            "change": text,
            "high_before": round(base_high, 3),
            "high_after": round(new_high, 3),
            "delta": round(new_high - base_high, 3),
        })
    out.sort(key=lambda x: x["delta"], reverse=True)
    return out


# ---------------------------------------------------------------- Model 1
def habit_feature_names():
    _need("habit_adherence")
    return list(_loaded["habit_features"])


def predict_habit_adherence(feat):
    _need("habit_adherence")
    features = _loaded["habit_features"]
    X = pd.DataFrame([[float(feat[c]) for c in features]], columns=features)
    return float(np.clip(_loaded["habit_model"].predict(X)[0], 0.0, 1.0))
