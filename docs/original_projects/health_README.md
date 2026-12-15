# Glow Up – Health Risk Models

مكتبة وAPI صغير بيقدّر خطر **السكر** و**القلب** و**الضغط** من بيانات بسيطة.
الموديلات (Logistic Regression) مكتوبة **من الصفر بـ NumPy**، وبتتحمّل من ملفات محفوظة في `models/`.

> **تقدير مبدئي للتوعية، مش تشخيص طبي. استشر دكتور.**

## هيكل المشروع
```
glow-up-app/
├── models/             # الأوزان والإعدادات المحفوظة
├── health_models.py    # predict_diabetes / predict_heart / predict_hypertension / assess_all
├── app.py              # Flask API
├── test_models.py      # اختبار الدوال
├── try_api.py          # تجربة الـ API
└── requirements.txt
```

## التشغيل
```
pip install -r requirements.txt
python app.py            # يشغّل السيرفر على http://127.0.0.1:5000
python try_api.py        # في Terminal تاني: يجرّب POST /assess
```
> لو عندك أكتر من Python، استخدم اللي فيه المكتبات (مثلًا Anaconda) بمساره الكامل.

## الـ API
`GET /` ← `{"status": "ok"}`

`POST /assess` (JSON):

| الحقل | مطلوب | القيم |
|---|---|---|
| age, height_cm, weight_kg | ✅ | أرقام |
| gender | ✅ | `Female` / `Male` |
| smoking | ✅ | `Never` / `Former` / `Current` |
| alcohol, active | ✅ | 0 أو 1 |
| ap_hi, ap_lo | اختياري | ضغط الدم (لو موجود النتيجة أدق) |
| hba1c, glucose | اختياري | تحاليل السكر |
| cholesterol, gluc | اختياري | 1 أو 2 أو 3 |
| family_diabetes, family_heart | اختياري | true / false |

الرد: BMI، وللسكر والقلب (احتمال + مستوى + النسخة المستخدمة)، والضغط (تصنيف مباشر لو فيه قياس، وإلا تقدير من الموديل)، وتحذيرات لو المدخلات خارج مدى التدريب.

## الموديلات (نتايج الاختبار)
| المرض | الداتا | الموديل المستخدم | النتيجة |
|---|---|---|---|
| السكر | Mendeley "Multi-Class Chronic Disease Data Warehouse" (صفوف السكر، 77,991 بعد التنضيف) | Logistic، عتبة 0.3 بتحاليل و0.1 من غيرها | Precision 0.701، Recall 0.705، F1 0.703 |
| القلب | Kaggle "Cardiovascular Disease dataset" (68,548 بعد التنضيف) | Logistic (3 نسخ حسب المتاح)، عتبة 0.4 | AUC 0.776، Accuracy 0.693، Recall 0.797 |
| الضغط | نفس داتا القلب، Label = 140/90 أو أعلى (من غير ضغط الدم كمدخل) | Logistic، عتبة 0.306 | AUC 0.696، PR-AUC 0.525، Recall 0.703 |

جُرّبت أيضًا KNN وDecision Tree وSVM، وأعطت أداءً مكافئًا، فاخترنا Logistic لأنه بيدّي احتمالات وملفه صغير.

## القيود (Limitations)
- الأداء محدود بنوع الأعمدة المتاحة (الدقة حوالي 70% للقلب والضغط)، وزيادة الداتا لا تحسّنه.
- في السكر: الـ Labels مرتبطة بحدود تحاليل HbA1c و glucose.
- التاريخ العائلي (×2 للسكر، ×1.5 للقلب على الـ odds) تعديل تقريبي من أبحاث منشورة، مش من الموديل.
- بيانات التدريب لم تُراجَع إكلينيكيًا ولا تمثّل مجموعة سكانية محددة.
- تصنيف الضغط بالقياس: قراءة واحدة لا تكفي للتشخيص.