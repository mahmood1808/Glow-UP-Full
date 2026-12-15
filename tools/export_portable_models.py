"""Export the trained models to plain JSON so the phone build needs no scikit-learn / xgboost / joblib.

    python tools/export_portable_models.py

Writes, next to the original files (originals are kept and still used on the PC):
  app/modules/lifestyle/models/habit_adherence_portable.json   Linear Regression: features, coef, intercept
  app/modules/lifestyle/models/productivity_portable.json      XGBoost trees (read from the pickled booster's
                                                               UBJSON, works without xgboost installed)
"""
import json
import pickle
import struct
import sys
from pathlib import Path

import joblib
import joblib.numpy_pickle as npk

ROOT = Path(__file__).resolve().parent.parent
LS = ROOT / "app" / "modules" / "lifestyle" / "models"


# ---------------------------------------------------------------- tiny UBJSON reader (what XGBoost writes)
class UBJ:
    def __init__(self, b):
        self.b, self.i = b, 0

    def byte(self):
        c = self.b[self.i:self.i + 1]
        self.i += 1
        return c

    def num(self, t):
        fmt = {b"i": ">b", b"U": ">B", b"I": ">h", b"l": ">i", b"L": ">q", b"d": ">f", b"D": ">d"}[t]
        n = struct.calcsize(fmt)
        v = struct.unpack(fmt, self.b[self.i:self.i + n])[0]
        self.i += n
        return v

    def length(self):
        return self.num(self.byte())

    def string(self):
        n = self.length()
        s = self.b[self.i:self.i + n].decode("utf-8")
        self.i += n
        return s

    def value(self, t=None):
        t = t or self.byte()
        if t in b"iUIlLdD":
            return self.num(t)
        if t == b"S":
            return self.string()
        if t == b"T":
            return True
        if t == b"F":
            return False
        if t == b"Z":
            return None
        if t == b"[":
            return self.array()
        if t == b"{":
            return self.obj()
        raise ValueError(f"unknown UBJSON type {t!r} at {self.i}")

    def _container_head(self):
        typ = cnt = None
        if self.b[self.i:self.i + 1] == b"$":
            self.i += 1
            typ = self.byte()
        if self.b[self.i:self.i + 1] == b"#":
            self.i += 1
            cnt = self.length()
        return typ, cnt

    def array(self):
        typ, cnt = self._container_head()
        out = []
        if cnt is not None:
            for _ in range(cnt):
                out.append(self.value(typ))
            return out
        while self.b[self.i:self.i + 1] != b"]":
            out.append(self.value())
        self.i += 1
        return out

    def obj(self):
        typ, cnt = self._container_head()
        out = {}
        if cnt is not None:
            for _ in range(cnt):
                k = self.string()
                out[k] = self.value(typ)
            return out
        while self.b[self.i:self.i + 1] != b"}":
            k = self.string()
            out[k] = self.value()
        self.i += 1
        return out


class _Stub:
    def __init__(self, *a, **k):
        pass

    def __setstate__(self, st):
        self.__dict__["_state"] = st


def load_without_xgboost(path):
    orig = npk.NumpyUnpickler.find_class

    def find_class(self, mod, name):
        if mod.startswith("xgboost"):
            return type(name, (_Stub,), {})
        return orig(self, mod, name)

    npk.NumpyUnpickler.find_class = find_class
    try:
        return joblib.load(path)
    finally:
        npk.NumpyUnpickler.find_class = orig


def export_xgboost():
    m = load_without_xgboost(LS / "productivity_model.pkl")
    raw = bytes(m._state["_Booster"]._state["handle"])
    doc = UBJ(raw).value()
    learner = doc["Model"]["learner"] if "Model" in doc else doc["learner"]
    cfg = doc.get("Config", {}).get("learner", {})
    params = learner["learner_model_param"]
    base = params["base_score"]
    base = [float(x) for x in base.strip("[]").split(",")] if isinstance(base, str) else [float(base)]
    gb = learner["gradient_booster"]["model"]
    trees = []
    for t in gb["trees"]:
        trees.append({"left": t["left_children"], "right": t["right_children"], "feat": t["split_indices"],
                      "cond": [round(float(v), 9) for v in t["split_conditions"]],
                      "dleft": [int(v) for v in t["default_left"]]})
    meta = joblib.load(LS / "productivity_meta.pkl")
    out = {"kind": "xgboost-softprob", "num_class": int(params["num_class"]), "base_score": base,
           "tree_info": gb["tree_info"], "trees": trees, "features": list(meta["features"]),
           "feature_names_in_model": learner.get("feature_names", []),
           "classes": {str(k): v for k, v in meta["classes"].items()},
           "objective": cfg.get("objective", {}).get("name", "multi:softprob")}
    (LS / "productivity_portable.json").write_text(json.dumps(out, separators=(",", ":")), encoding="utf-8")
    return out


def export_linear():
    model = joblib.load(LS / "habit_adherence_model.pkl")
    features = list(joblib.load(LS / "habit_adherence_features.pkl"))
    out = {"kind": "linear", "features": features, "coef": [float(c) for c in model.coef_],
           "intercept": float(model.intercept_)}
    (LS / "habit_adherence_portable.json").write_text(json.dumps(out, indent=1), encoding="utf-8")
    return out


if __name__ == "__main__":
    x = export_xgboost()
    lin = export_linear()
    print("xgboost:", len(x["trees"]), "trees,", x["num_class"], "classes, base", x["base_score"])
    print("linear:", lin["features"])
    sys.exit(0)
