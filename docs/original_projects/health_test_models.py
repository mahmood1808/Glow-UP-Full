from health_models import (predict_diabetes, predict_heart,
                           predict_hypertension, classify_blood_pressure)

print(predict_diabetes(22, "Female", 21.0, "Never", 4.8, 90))
print(predict_diabetes(45, "Male", 31.0, "Former", 6.0, 140))
print(predict_diabetes(62, "Male", 35.0, "Current", 7.5, 220))
print(predict_diabetes(62, "Male", 35.0, "Current"))

print(predict_heart(35, "Female", 22, 0, 0, 1, ap_hi=110, ap_lo=70))
print(predict_heart(62, "Male", 33, 1, 0, 0, ap_hi=160, ap_lo=100))
print(predict_heart(62, "Male", 33, 1, 0, 0))
print(predict_heart(62, "Male", 33, 1, 0, 0, ap_hi=160, ap_lo=100, cholesterol=3, gluc=2))

print(predict_hypertension(30, "Female", 21, 0, 0, 1, cholesterol=1, gluc=1))
print(predict_hypertension(62, "Male", 34, 1, 1, 0, cholesterol=3, gluc=2))
print(predict_hypertension(62, "Male", 34, 1, 1, 0))

for bp in [(110, 70), (125, 78), (135, 85), (150, 95), (190, 125)]:
    print(bp, classify_blood_pressure(*bp))