"""Run this BEFORE starting the app:   python check_models.py

It loads your 4 .pkl files from the models/ folder and makes one test prediction with each,
so any problem (missing file, missing xgboost, version mismatch) shows up here in plain words.
"""
import ml

ml.load_models()
st = ml.status()
print("Models folder:", st["models_dir"])
ok_all = True

# ---- Model 1
print("\nModel 1 (habit adherence):")
if not st["habit_adherence"]["ready"]:
    ok_all = False
    print("  [X] could NOT be loaded:")
    for e in st["habit_adherence"]["errors"]:
        print("     -", e)
else:
    feats = ml.habit_feature_names()
    print("  [OK] loaded. It expects %d features: %s" % (len(feats), feats))
    sample = {f: 0.5 for f in feats}
    sample.update({"prev_avg_sleep": 7.0, "prev_avg_steps": 5000, "prev_avg_exercise": 20,
                   "prev_avg_caffeine": 150, "prev_avg_mood": 6, "prev_avg_productivity": 6})
    try:
        print("  test prediction (should be between 0 and 1): %.3f" % ml.predict_habit_adherence(sample))
    except Exception as e:
        ok_all = False
        print("  [X] loaded but could not predict:", type(e).__name__, e)

# ---- Model 2
print("\nModel 2 (productivity class):")
if not st["productivity"]["ready"]:
    ok_all = False
    print("  [X] could NOT be loaded:")
    for e in st["productivity"]["errors"]:
        print("     -", e)
else:
    print("  [OK] loaded.")
    sample = {"sleep_hours": 7.5, "screen_time_hours": 5, "steps": 8000, "exercise_minutes": 30,
              "caffeine_mg": 100, "bedtime_num": 5.5}
    try:
        r = ml.predict_productivity(sample)
        print("  test prediction: %s  %s" % (r["label"], {k: round(v, 3) for k, v in r["probabilities"].items()}))
    except Exception as e:
        ok_all = False
        print("  [X] loaded but could not predict:", type(e).__name__, e)

print("\n" + ("All good. Now run:  python app.py" if ok_all else
      "Fix the problems above, then run this check again.\n"
      "Tip: install the same library versions you used in Colab (README, section 'Common problems')."))
