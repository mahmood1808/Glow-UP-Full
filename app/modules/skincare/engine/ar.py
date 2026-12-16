"""Arabic labels for the UI.  Product names / brands always stay in English."""

SKIN_AR = {"Oily": "دهنية", "Dry": "جافة", "Combination": "مختلطة", "Normal": "عادية"}

CONCERN_AR = {
    "Acne": "حب الشباب",
    "Acne Scars": "آثار الحبوب",
    "Dark Spots / Hyperpigmentation": "البقع الداكنة والتصبغات",
    "Large Pores": "المسام الواسعة",
    "Blackheads": "الرؤوس السودا",
    "Whiteheads": "الرؤوس البيضا",
    "Uneven Skin Tone": "عدم تجانس لون البشرة",
    "Dryness / Dehydration": "الجفاف",
    "Redness": "الاحمرار",
    "Fine Lines / Wrinkles": "الخطوط الدقيقة والتجاعيد",
    "Dullness": "بهتان البشرة",
}

STEP_AR = {
    "cleanser": "غسول الوجه", "am_serum": "منتج إضافي بالصبح", "am_moist": "مرطّب النهار", "sunscreen": "واقي الشمس",
    "makeup_remover": "مزيل المكياج", "pm_serum": "منتج إضافي بالليل", "pm_moist": "مرطّب الليل",
}

CATEGORY_AR = {
    "Cleanser": "غسول", "Toner": "Toner", "Essence": "Essence", "Serum": "Serum", "Treatment": "كريم / منتج لمشكلة معيّنة",
    "Exfoliator": "مقشّر", "Moisturizer": "مرطّب", "Sunscreen": "واقي شمس", "Mask": "Mask",
    "Eye Care": "عناية بالعين", "Lip Care": "عناية بالشفاه", "Makeup Remover": "مزيل مكياج", "Unknown": "غير معروف",
}

TIER_AR = {"Low": "اقتصادي", "Medium": "متوسط", "High": "غالي"}
TIER_DESC = {"Low": "Mass market وماركات محلية", "Medium": "Pharmacy و K-beauty وماركات متوسطة", "High": "Luxury و Premium"}
CLASS_AR = {"luxury": "Luxury", "pharmacy_derm": "Pharmacy / Derm", "mass_market": "Mass market",
            "k_beauty": "K-beauty", "local_egyptian": "Local Egyptian", "mid_range": "Mid-range"}

MARKET_AR = {"Egypt": "مصر", "United States": "أمريكا", "South Korea": "كوريا الجنوبية", "France": "فرنسا",
             "United Kingdom": "بريطانيا", "Japan": "اليابان", "Germany": "ألمانيا", "Canada": "كندا"}

# keyed by the English label used in config.TAG_LABELS
TAG_AR = {
    "Acne Fighting": "بيحارب الحبوب", "Acne Trigger": "ممكن يسبّب حبوب", "Anti-Aging": "مضاد للتجاعيد",
    "Brightening": "بيفتّح", "Dark Spots": "بيقلّل البقع الداكنة", "Drying": "بيجفّف البشرة",
    "Eczema": "إكزيما", "Good For Oily Skin": "مناسب للبشرة الدهنية", "Hydrating": "مرطّب",
    "Irritating": "ممكن يسبّب تهيّج", "May Worsen Oily Skin": "ممكن يزوّد دهنية البشرة",
    "Redness Reducing": "بيقلّل الاحمرار", "Reduces Irritation": "بيهدّي التهيّج",
    "Reduces Large Pores": "بيقلّل المسام", "Rosacea": "روزاسيا", "Scar Healing": "بيحسّن شكل الآثار",
    "Skin Texture": "بيحسّن الملمس",
}

MONTHS_AR = ["يناير", "فبراير", "مارس", "أبريل", "مايو", "يونيو", "يوليو", "أغسطس", "سبتمبر", "أكتوبر",
             "نوفمبر", "ديسمبر"]
WEEKDAYS_AR = ["الاثنين", "الثلاثاء", "الأربعاء", "الخميس", "الجمعة", "السبت", "الأحد"]   # date.weekday()


def day_name(d):
    return WEEKDAYS_AR[d.weekday()]


def date_ar(d, with_year=False):
    s = f"{d.day} {MONTHS_AR[d.month - 1]}"
    return f"{s} {d.year}" if with_year else s

# one-line hint under each step (shown in the product picker)
STEP_HINT = {
    "am_serum": "أي منتج إضافي بتستخدميه الصبح: Serum أو كريم أو Essence أو غيره.",
    "pm_serum": "أي منتج إضافي بتستخدميه بالليل: Serum أو كريم لمشكلة معيّنة أو غيره.",
}
