"""
Short skin-type quiz (for users who don't know their skin type).

A simple points system based on the usual dermatology-style self-check questions (how the skin feels after
washing, shine, pores, flaking, how makeup/sunscreen behaves).  It is a rough self-assessment, NOT a diagnosis.
Each option adds points to one or more types; the highest total wins (ties go to the answer of question 1).
Sensitivity is scored separately from 3 questions.
"""
TYPES = ("Oily", "Dry", "Combination", "Normal")

# (question text, [(option text, {type: points})])
SKIN_QUESTIONS = [
    ("بعد ما تغسلي وشّك وتسيبيه من غير أي منتج لمدة ساعة، بتحسّي بإيه؟", [
        ("مشدود وناشف", {"Dry": 2}),
        ("مرتاح، لا دهني ولا ناشف", {"Normal": 2}),
        ("دهني في الجبهة والأنف بس", {"Combination": 2}),
        ("دهني في الوش كله", {"Oily": 2})]),
    ("في نص اليوم، اللمعان في وشّك بيبقى عامل إزاي؟", [
        ("مفيش لمعان خالص، وساعات بحس إنه باهت أو ناشف", {"Dry": 1, "Normal": 1}),
        ("لمعان خفيف أو معدوم", {"Normal": 2}),
        ("لمعان في الجبهة والأنف بس", {"Combination": 2}),
        ("لمعان في الوش كله", {"Oily": 2})]),
    ("المسام عندك شكلها عامل إزاي؟", [
        ("صغيرة ومش باينة تقريباً", {"Dry": 1, "Normal": 1}),
        ("باينة شوية في الأنف والخدود", {"Combination": 2}),
        ("واسعة وباينة في الوش كله", {"Oily": 2}),
        ("عادية ومش مضايقاني", {"Normal": 2})]),
    ("بتلاقي قشور أو خشونة أو شد في جلدك؟", [
        ("كتير، خصوصاً بعد الغسيل", {"Dry": 2}),
        ("أحياناً في أماكن معيّنة بس", {"Combination": 1, "Dry": 1}),
        ("نادراً", {"Normal": 1, "Oily": 1}),
        ("أبداً", {"Oily": 1, "Normal": 1})]),
    ("المكياج أو واقي الشمس بيبقى عامل إزاي على وشّك آخر اليوم؟", [
        ("بيتجمّع في خطوط ويبان ناشف أو مقشّر", {"Dry": 2}),
        ("بيفضل زي ما هو تقريباً", {"Normal": 2}),
        ("بيلمّع أو يتمسح في الجبهة والأنف بس", {"Combination": 2}),
        ("بيسيح ويبقى دهني في الوش كله", {"Oily": 2})]),
]

SENS_QUESTIONS = [
    ("لما بتجرّبي منتج جديد، بيحصل لك حرقان أو لسعة أو احمرار؟", None),
    ("وشّك بيحمرّ بسهولة من الحرّ أو الشمس أو الأكل الحار؟", None),
    ("بتتهيّج بشرتك من العطور أو الصابون أو بعض المنتجات؟", None),
]
SENS_OPTIONS = [("أبداً", 0), ("أحياناً", 1), ("كتير", 2)]
SENS_THRESHOLD = 3

EXPLAIN = {
    "Oily": "بشرتك غالباً دهنية: غدد زيتية نشيطة، فالأفضل منتجات خفيفة (Gel / Water-based) ومن غير زيوت تقيلة.",
    "Dry": "بشرتك غالباً جافة: محتاجة ترطيب وتغذية، فالأفضل منتجات مرطّبة ولطيفة من غير مواد بتجفّف.",
    "Combination": "بشرتك غالباً مختلطة: دهنية في منطقة T (الجبهة والأنف) وعادية أو جافة في باقي الوش.",
    "Normal": "بشرتك غالباً عادية: متوازنة، والمهم تحافظي على الترطيب والحماية من الشمس.",
}


def score(answers, sens_answers):
    """answers: list of option index per skin question; sens_answers: list of 0/1/2 per sensitivity question.
    -> dict(skin_type, sensitive, points)"""
    pts = {t: 0 for t in TYPES}
    for (_, opts), a in zip(SKIN_QUESTIONS, answers):
        for t, v in opts[a][1].items():
            pts[t] += v
    top = max(pts.values())
    winners = [t for t in TYPES if pts[t] == top]
    if len(winners) > 1:                                  # tie -> follow the first question
        first = SKIN_QUESTIONS[0][1][answers[0]][1]
        winners = [t for t in winners if t in first] or winners
    return dict(skin_type=winners[0], sensitive=sum(sens_answers) >= SENS_THRESHOLD, points=pts)
