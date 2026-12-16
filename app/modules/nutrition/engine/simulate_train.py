"""داتا simulated + تدريب وتقييم موديلات توقع وزن الأسبوع الجاي.
التشغيل: python simulate_train.py  (محتاج fitness_calc.py جنبه)"""
import numpy as np, pandas as pd
from sklearn.linear_model import RidgeCV
from sklearn.ensemble import RandomForestRegressor, HistGradientBoostingRegressor
from sklearn.preprocessing import StandardScaler
from sklearn.pipeline import make_pipeline
from .fitness_calc import daily_burn, KCAL_PER_KG
from .features import window_features

N, DAYS = 200, 90


def simulate(seed):
    rng = np.random.default_rng(seed)
    rows = []
    for uid in range(N):
        sex = rng.choice(["male", "female"])
        male = sex == "male"
        age = int(rng.integers(18, 51))
        h = rng.normal(175 if male else 162, 6)
        w = rng.uniform(23, 34) * (h/100)**2
        factor = np.clip(rng.normal(1, 0.06), 0.9, 1.1)    # حرقه الحقيقي مقارنة بالمعادلة
        user = dict(weight=w, height_cm=h, age=age, sex=sex)
        base_intake = daily_burn(user, 7000) * factor + rng.normal(-300, 250)
        steps_avg, p_train = rng.uniform(3000, 11000), rng.uniform(0.1, 0.7)
        under = rng.uniform(0.85, 1.0)                     # بيسجل أقل من الحقيقي
        water = 0.0
        for d in range(DAYS):
            weekend = d % 7 in (5, 6)
            intake = max(900, base_intake + 250*weekend + rng.normal(0, 250))
            steps = max(500, rng.normal(steps_avg, 1800))
            ex = [("حديد عادي", float(rng.integers(20, 70)))] if rng.random() < p_train else []
            user["weight"] = w
            true_burn = daily_burn(user, steps, ex) * factor
            water = 0.5*water + rng.normal(0, 0.3)         # تذبذب مية وملح
            scale = w + water
            seen = scale if rng.random() < 0.85 else np.nan
            food = intake*under*rng.normal(1, 0.07) if rng.random() < 0.9 else np.nan
            logged_steps = steps * rng.normal(1, 0.05)
            app_burn = daily_burn({**user, "weight": scale}, logged_steps, ex)
            rows.append((uid, d, age, h, int(male), seen, food, app_burn, logged_steps,
                         sum(m for _, m in ex)))
            w += (intake - true_burn) / KCAL_PER_KG
    return pd.DataFrame(rows, columns="uid day age height male weight food burn steps minutes".split())


def make_samples(df):
    out = []
    for uid, g in df.groupby("uid"):
        g = g.reset_index(drop=True)
        for t in range(27, DAYS-7):
            past, nxt = g.iloc[t-27:t+1], g.iloc[t+1:t+8]
            w7, w14, w28 = past.iloc[-7:], past.iloc[-14:], past
            if min(w7.weight.count(), nxt.weight.count(), w7.food.count()) < 4:
                continue
            r = dict(uid=uid, t=t, **window_features(past, g.age[0], g.height[0], g.male[0]))
            r["target"] = nxt.weight.mean() - r["weight_now"]
            out.append(r)
    return pd.DataFrame(out)


def evaluate(seed):
    s = make_samples(simulate(seed))
    ids = np.random.default_rng(seed).permutation(N)
    # تدريب: 160 شخص وأهدافهم قبل يوم 63 | اختبار: 40 شخص جديد في فترة لاحقة
    train = s[s.uid.isin(ids[:160]) & (s.t + 7 <= 62)]
    test = s[s.uid.isin(ids[160:]) & (s.t >= 62)]
    X = [c for c in s.columns if c not in ("uid", "t", "target")]
    eq = lambda d: d.balance14 * 7 / KCAL_PER_KG
    # معادلة شخصية: الحرق الفعلي مستنتج من اتجاه وزن آخر 28 يوم
    personal = lambda d: (d.balance14 - (d.balance28 - d.slope28*KCAL_PER_KG)) * 7 / KCAL_PER_KG
    preds = {"الوزن ثابت": np.zeros(len(test)), "المعادلة": eq(test), "المعادلة الشخصية": personal(test)}
    models = {
        "Ridge": make_pipeline(StandardScaler(), RidgeCV(alphas=np.logspace(-2, 3, 20))),
        "Random Forest": RandomForestRegressor(300, min_samples_leaf=10, random_state=seed, n_jobs=-1),
        "Gradient Boosting": HistGradientBoostingRegressor(max_depth=3, learning_rate=0.03,
                                                            max_iter=300, random_state=seed),
    }
    for name, m in models.items():   # الموديل بيتعلم خطأ المعادلة
        m.fit(train[X], train.target - eq(train))
        preds[name] = eq(test) + m.predict(test[X])
    res = []
    for name, p in preds.items():
        err = np.asarray(p) - test.target.to_numpy()
        res.append(dict(seed=seed, model=name, MAE=np.abs(err).mean(),
                        RMSE=np.sqrt((err**2).mean()), within_03=(np.abs(err) <= 0.3).mean()*100))
    return res, len(train), len(test)


if __name__ == "__main__":
    allres = []
    for seed in range(5):
        r, a, b = evaluate(seed)
        allres += r
        print(f"seed {seed}: train={a} test={b}")
    res = pd.DataFrame(allres)
    summary = res.groupby("model")[["MAE", "RMSE", "within_03"]].mean().sort_values("MAE")
    print(summary.round(3).to_string())
    print(res.pivot(index="seed", columns="model", values="MAE").round(3).T.to_string())
    res.to_csv("evaluation.csv", index=False, encoding="utf-8-sig")
    simulate(0).to_csv("simulated_data.csv", index=False)
