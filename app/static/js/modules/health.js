"use strict";

/* ================= أدوات عامة ================= */
const app = document.getElementById("app");
// GlowUp: one platform account. The server keeps this module's state; localStorage is a per-user cache.
const UID = app.dataset.uid;
const BASE = app.dataset.base || "/health";
const SHARED = JSON.parse(app.dataset.shared || "{}");   // age / gender / height / weight from the GlowUp profile
const KEYS = {
  user: `gu${UID}_user`,
  profile: `gu${UID}_profile`,
  results: `gu${UID}_results`,
  home: `gu${UID}_home`,
  remDone: `gu${UID}_rem_done`,
  guHistory: `gu${UID}_history`
};
const PROFILE_KEYS = ["age", "gender", "height_cm", "weight_kg", "smoking", "cigs", "alcohol", "activity"];

function load(key, fallback) {
  try {
    const v = JSON.parse(localStorage.getItem(key));
    return v === null || v === undefined ? fallback : v;
  } catch (e) { return fallback; }
}
function persist(key, value) {
  try { localStorage.setItem(key, JSON.stringify(value)); return true; } catch (e) { return false; }
}

let syncTimer = null;
function syncUserToServer() {
  clearTimeout(syncTimer);
  syncTimer = setTimeout(pushState, 250);
}
function pushState() {
  fetch(BASE + "/api/state", {
    method: "PUT",
    headers: { "Content-Type": "application/json", "X-CSRF-Token": window.GlowUp ? GlowUp.csrf() : "" },
    body: JSON.stringify({
      profile: load(KEYS.profile, null),
      results: load(KEYS.results, {}),
      home: load(KEYS.home, {}),
      history: load(KEYS.guHistory, []),
      rem_done: load(KEYS.remDone, {})
    })
  }).then(r => { if (!r.ok) toast("مقدرناش نحفظ آخر تغيير. حدّث الصفحة."); })
    .catch(() => toast("مفيش اتصال بالسيرفر، التغيير محفوظ على الجهاز بس لحد ما يرجع."));
}

function esc(s) {
  const d = document.createElement("div");
  d.textContent = String(s);
  return d.innerHTML;
}
function fmtISO(d) {
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
}
function todayStr() { return fmtISO(new Date()); }
function parseDate(iso) { const [y, m, d] = iso.split("-").map(Number); return new Date(y, m - 1, d); }
function addDays(iso, n) { const d = parseDate(iso); d.setDate(d.getDate() + n); return fmtISO(d); }
function dayLabel(iso) { return parseDate(iso).toLocaleDateString("ar-EG", { weekday: "long", day: "numeric", month: "long" }); }
function shortDate(ts) { return new Date(ts).toLocaleDateString("ar-EG", { day: "numeric", month: "long" }); }

let toastTimer = null;
function toast(text) {
  const t = document.getElementById("toast");
  t.textContent = text;
  t.hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => { t.hidden = true; }, 3200);
}

async function api(url, payload) {
  try {
    const res = await fetch(BASE + url, { method: "POST", headers: { "Content-Type": "application/json", "X-CSRF-Token": window.GlowUp ? GlowUp.csrf() : "" }, body: JSON.stringify(payload) });
    let data = null;
    try { data = await res.json(); } catch (e) {}
    if (!res.ok) {
      return { ok: false, error: (data && data.error) || `السيرفر رجّع خطأ (${res.status}).` };
    }
    return { ok: true, data };
  } catch (e) {
    return { ok: false, error: "مقدرناش نوصل للسيرفر. اتأكد إنه شغّال وحاول تاني." };
  }
}

/* ================= الأيقونات (صور SVG) ================= */
const svg = (inner, extra = "") => `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" ${extra}>${inner}</svg>`;
const big = (inner) => `<svg viewBox="0 0 48 48" fill="none" stroke="currentColor" stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${inner}</svg>`;
const I = {
  diabetes: big(`<path d="M24 5 C24 5 10 20 10 29 a14 14 0 0 0 28 0 C38 20 24 5 24 5 Z"/><path d="M17 30 a7 7 0 0 0 7 7" stroke="#bfdbfe"/><path d="M19 24 h10 M24 19 v10" stroke="#93c5fd"/>`),
  heart: big(`<path d="M24 41 C10 31 5 24 5 17 a9 9 0 0 1 17-4 l2 3 l2-3 a9 9 0 0 1 17 4 c0 7-5 14-19 24 Z"/><path d="M10 24 h8 l3-6 l5 12 l3-6 h9" stroke="#bfdbfe"/>`),
  hypertension: big(`<path d="M6 32 a18 18 0 0 1 36 0"/><path d="M24 32 L33 19" stroke="#bfdbfe"/><circle cx="24" cy="32" r="2.6" fill="#60a5fa"/><path d="M9 40 h30" stroke="#93c5fd"/>`),
  flask: svg(`<path d="M9 3h6M10 3v6L5 19a2 2 0 0 0 2 3h10a2 2 0 0 0 2-3l-5-10V3"/><path d="M8 15h8"/>`, 'style="color:#60a5fa"'),
  user: svg(`<circle cx="12" cy="8" r="4"/><path d="M4 21a8 8 0 0 1 16 0"/>`, 'style="color:#60a5fa"'),
  calendar: svg(`<rect x="3" y="5" width="18" height="16" rx="3"/><path d="M8 3v4M16 3v4M3 10h18"/><path d="M9 15l2 2 4-4"/>`, 'style="color:#60a5fa"'),
  book: svg(`<path d="M4 5a2 2 0 0 1 2-2h13v15H6a2 2 0 0 0-2 2z"/><path d="M4 20a2 2 0 0 0 2 2h13v-4"/>`, 'style="color:#60a5fa"'),
  next: svg(`<path d="M15 6l-6 6 6 6"/>`),
  back: svg(`<path d="M9 6l6 6-6 6"/>`),
  check: svg(`<circle cx="12" cy="12" r="9"/><path d="M8 12.5l2.7 2.7L16 9.8"/>`),
  alert: svg(`<circle cx="12" cy="12" r="9"/><path d="M12 7.5v5M12 16.2h.01"/>`),
  warn: svg(`<path d="M12 4l9.5 16.5h-19z"/><path d="M12 10v4.5M12 17.5h.01"/>`),
  trash: svg(`<path d="M5 7h14M10 7V4h4v3M7 7l1 13h8l1-13M10 11v6M14 11v6"/>`)
};

/* ================= نصوص ثابتة ================= */
const LEVEL_WORD = { low: "منخفض", medium: "متوسط", high: "مرتفع" };
const LEVEL_ICON = { low: "check", medium: "alert", high: "warn" };
const LEVEL_NOTE = {
  low: "مفيش إشارة خطر عالية في البيانات دي. ده مش بيستبعد المرض لو عندك أعراض.",
  medium: "قريب من الحد اللي بننبّه عنده. خلّي بالك من عاداتك وتابع.",
  high: "أعلى من الحد اللي بننبّه عنده. الأفضل تعمل تحليل أو تكلّم دكتور."
};
const BP_INFO = {
  low_bp:      { level: "medium", word: "منخفض",           note: "ضغطك منخفض شوية. لو حاسس بدوخة أو هبوط ارتاح واشرب مية وسوائل، ولو استمر كلّم دكتور." },
  normal:      { level: "low",    word: "طبيعي",           note: "قراءتك في المدى الطبيعي." },
  elevated:    { level: "medium", word: "مرتفع قليلًا",    note: "أعلى شوية من الطبيعي. تابع قراءتك وعاداتك." },
  high_stage1: { level: "medium", word: "المرحلة الأولى",   note: "الضغط مرتفع. قيس تاني بعد ما ترتاح، ولو فضل كده كلّم دكتور." },
  high_stage2: { level: "high",   word: "المرحلة الثانية",  note: "الضغط مرتفع. قيس تاني بعد ما ترتاح، وكلّم دكتور قريب." },
  crisis:      { level: "high",   word: "أزمة ضغط",        note: "القراءة عالية جدًا. لو معاك ألم في الصدر أو ضيق نفس أو صداع شديد، اطلب مساعدة طبية فورًا." }
};
const MODEL_LABEL = {
  with_labs: "تقدير بتحاليل", no_labs: "تقدير من غير تحاليل",
  A_full: "بالضغط والكوليسترول والسكر", B_no_labs: "بقياس الضغط", C_basic: "من غير قياسات",
  H_A: "بالكوليسترول والسكر", H_B: "من بياناتك الأساسية"
};
const DISCLAIMER = "تقدير مبدئي للتوعية، مش تشخيص طبي. استشر دكتور.";

function levelChip(level, text) {
  return `<span class="lchip" data-level="${level}">${I[LEVEL_ICON[level]]}${text || LEVEL_WORD[level]}</span>`;
}

/* ================= الأمراض ================= */
const DISEASES = {
  diabetes: {
    name: "السكر", en: "Diabetes", desc: "اعرف احتمال إصابتك بالسكر", check: "glucose", guide: "glucose",
    tests: { title: "بتحاليل", badge: "أدق", text: "السكر التراكمي (HbA1c) + سكر الدم الصايم (Fasting Blood Glucose)" },
    notests: { title: "من غير تحاليل", text: "من بياناتك وعاداتك بس (تقدير أولي)" },
    home: { title: "فحص 3 أيام بالجهاز", text: "لو عندك جهاز سكر في البيت: قياس كل صباح وإنت صايم" }
  },
  heart: {
    name: "القلب", en: "Heart disease", desc: "اعرف احتمال مشاكل القلب والأوعية", check: "bp", guide: "bp",
    tests: { title: "بقياس الضغط", badge: "أدق", text: "ضغط الدم (Blood Pressure)، واختياريًا الكوليسترول (Cholesterol)" },
    notests: { title: "من غير قياسات", text: "من بياناتك وعاداتك بس (تقدير أولي)" },
    home: { title: "فحص 3 أيام بالجهاز", text: "لو عندك جهاز ضغط: قياس كل صباح وكل مساء" }
  },
  hypertension: {
    name: "الضغط", en: "Hypertension", desc: "اعرف حالة ضغطك أو خطر ارتفاعه", check: "bp", guide: "bp",
    tests: { title: "عندي قراءة ضغط", badge: "مباشر", text: "الرقم الكبير والصغير من جهاز الضغط (Blood Pressure)، وبتتصنّف مباشرة" },
    notests: { title: "من غير قراءة", text: "تقدير خطر الارتفاع من بياناتك وعاداتك" },
    home: { title: "فحص 3 أيام بالجهاز", text: "قياس كل صباح وكل مساء، وبنحسب المتوسط" }
  }
};
const ORDER = ["diabetes", "heart", "hypertension"];

/* ================= الإرشادات المكتوبة ================= */
const GUIDES = {
  bp: {
    title: "إزاي تقيس ضغطك في البيت", en: "Home blood pressure",
    sections: [
      { h: "اختار الجهاز", list: [
        "جهاز ديجيتال أوتوماتيك للدراع (الأفضل والأسهل لأغلب الناس): بيقيس لوحده وبيطلّع الرقمين.",
        "مقاس الكاف لازم يناسب دراعك. الكاف الأصغر أو الأكبر من اللازم بيدّي أرقام غلط. لو مش متأكد اسأل الصيدلي.",
        "جهاز الرسغ: أقل دقة. ما تعتمدش عليه إلا لو مش قادر تستخدم جهاز الدراع، وخلّي الرسغ في مستوى قلبك.",
        "الجهاز العادي (ميزان عقربي أو زئبقي + سماعة): محتاج تدريب، والأفضل حد متدرّب يقيس بيه. خطواته في آخر الصفحة."
      ] },
      { h: "قبل القياس بـ 30 دقيقة", list: [
        "بلاش قهوة أو شاي أو تدخين أو رياضة.",
        "اطلع الحمام لو محتاج، لأن المثانة الممتلئة بتزوّد الرقم.",
        "لو بتاخد دوا ضغط، متوقّفوش من نفسك. اسأل دكتورك الأول."
      ] },
      { h: "وضع الجسم", list: [
        "اقعد على كرسي ضهرك مسنود، ورجليك على الأرض ومش متشابكة.",
        "حط دراعك على ترابيزة والكاف في مستوى قلبك، والكاف على الجلد مش فوق الهدوم.",
        "ارتاح 5 دقايق من غير كلام أو موبايل، وبعدين ابدأ."
      ] },
      { h: "المواعيد المثالية", table: { head: ["الوقت", "إزاي"], rows: [
        ["الصبح", "خلال ساعة من الصحيان، بعد الحمام، قبل الفطار والقهوة والدوا (لو بتاخد)"],
        ["المساء", "قبل العشا"],
        ["كام قراءة", "قراءتين كل مرة، بينهم دقيقة، وسجّل الاتنين"],
        ["كام يوم", "3 أيام على الأقل، و7 أيام أدق"]
      ] } },
      { h: "لو هتقيس بجهاز عادي (عقربي + سماعة)", ol: [
        "ضع الكاف حوالي 2 إلى 3 سم فوق ثنية الكوع، وحط السماعة على شريان الدراع (جوه الكوع).",
        "انفخ الكاف لحد 30 درجة فوق النقطة اللي نبض الرسغ بيختفي عندها (أو حوالي 180).",
        "فرّغ الهوا ببطء، حوالي 2 إلى 3 درجات في الثانية.",
        "أول صوت نبض تسمعه هو الرقم الكبير، ولما الصوت يختفي هو الرقم الصغير."
      ] },
      { h: "اتصل بدكتور فورًا لو", list: [
        "القراءة أعلى من 180 على 120 ومعاك ألم في الصدر أو ضيق نفس أو صداع شديد أو ضعف أو تنميل في الوشّ أو الإيد: روح الطوارئ.",
        "القراءة أعلى من 180 على 120 من غير أعراض: استنى 5 دقايق وقيس تاني، ولو فضلت عالية كلّم دكتور النهارده."
      ] }
    ]
  },
  glucose: {
    title: "إزاي تقيس السكر الصايم في البيت", en: "Home fasting glucose",
    sections: [
      { h: "الجهاز", list: [
        "جهاز قياس سكر ديجيتال (جلوكوميتر) بشرايط وإبرة وخز.",
        "اتأكد إن الشرايط تبع نفس الجهاز، وتاريخ صلاحيتها مش منتهي، وإنك بتقفل علبتها بعد كل استعمال.",
        "الجهاز المنزلي ممكن يختلف عن المعمل بحوالي 15%، عشان كده النتيجة مؤشر مش تشخيص."
      ] },
      { h: "التحضير", list: [
        "صيام 8 ساعات على الأقل من غير أكل أو مشروبات فيها سعرات (مية بس).",
        "اغسل إيديك بصابون ومية دافية وانشفهم كويس. أي أثر سكر على الجلد بيطلّع رقم عالي غلط.",
        "الدوا والأمراض والتوتر ممكن يرفعوا السكر (زي الكورتيزون). لو بتاخد دوا قول لدكتورك."
      ] },
      { h: "القياس", ol: [
        "ركّب الشريط في الجهاز وخلّيه جاهز.",
        "اخز جنب طرف الإصبع (مش وسطه)، ومتعصرش الإصبع جامد.",
        "قرّب نقطة الدم من الشريط لحد ما الجهاز يسحبها.",
        "سجّل الرقم بالوحدة mg/dL."
      ] },
      { h: "المواعيد المثالية", table: { head: ["الوقت", "إزاي"], rows: [
        ["الصبح", "أول ما تصحى وقبل أي أكل أو مشروب فيه سعرات"],
        ["نفس الميعاد", "قيس تقريبًا في نفس الساعة كل يوم"],
        ["كام يوم", "3 صباحات على الأقل"]
      ] } },
      { h: "إزاي تقرا الأرقام", table: { head: ["سكر صايم", "المعنى"], rows: [
        ["أقل من 100", "طبيعي"],
        ["100 إلى 125", "نطاق ما قبل السكر"],
        ["126 أو أكتر", "نطاق السكر. لازم تأكيد بتحليل معمل"]
      ] } },
      { h: "كلّم دكتور لو", list: [
        "القراءة الصايمة أقل من 70 ومعاك رعشة أو عرق أو دوخة.",
        "القراءة 300 أو أكتر، أو معاك عطش شديد وتبوّل كتير وتعب. ولو معاك قيء أو تنفس سريع روح الطوارئ."
      ] }
    ]
  }
};

/* ================= خطوات الأسئلة (الويزارد) ================= */
const OPT = {
  gender: [{ v: "Female", t: "أنثى" }, { v: "Male", t: "ذكر" }],
  smoking: [{ v: "Never", t: "مبدخّنش" }, { v: "Former", t: "بطّلت" }, { v: "Current", t: "بدخّن" }],
  yesno: [{ v: "0", t: "لا" }, { v: "1", t: "آه" }],
  activity: [{ v: "none", t: "لأ" }, { v: "some", t: "شوية" }, { v: "enough", t: "كفاية" }],
  level: [{ v: "", t: "مش عارف" }, { v: "1", t: "طبيعي" }, { v: "2", t: "أعلى من الطبيعي" }, { v: "3", t: "أعلى بكتير" }],
  family: [{ v: "yes", t: "آه" }, { v: "no", t: "لأ" }, { v: "unknown", t: "مش عارف" }]
};
const F = {
  age: { type: "number", key: "age", label: "عمرك", short: "عمرك", unit: "سنة", min: 18, max: 90, step: 1, mode: "numeric" },
  gender: { type: "choice", key: "gender", label: "النوع", options: OPT.gender },
  height_cm: { type: "number", key: "height_cm", label: "طولك", short: "طولك", unit: "سم", min: 120, max: 220, step: 1, mode: "decimal" },
  weight_kg: { type: "number", key: "weight_kg", label: "وزنك", short: "وزنك", unit: "كجم", min: 30, max: 200, step: 0.1, mode: "decimal" },
  smoking: { type: "choice", key: "smoking", label: "التدخين", options: OPT.smoking },
  cigs: { type: "number", key: "cigs", label: "بتدخّن كام سيجارة في اليوم؟", short: "عدد السجاير", unit: "سيجارة", min: 1, max: 100, step: 1, mode: "numeric", optional: true,
          showIf: d => d.smoking === "Current",
          hint: "الرقم ده بيتسجّل للمتابعة بس. الموديلات بتحسب \"بتدخّن\" أو \"لأ\"، ومبتفرّقش بين 5 و20 سيجارة. لكن تقليل السجاير مفيد لقلبك دايمًا." },
  alcohol: { type: "choice", key: "alcohol", label: "بتشرب كحول؟", options: OPT.yesno },
  activity: { type: "choice", key: "activity", label: "بتمارس رياضة؟", options: OPT.activity,
              hint: "\"كفاية\" يعني حوالي 150 دقيقة في الأسبوع أو أكتر (مثلًا مشي سريع نص ساعة، 5 أيام). \"شوية\" يعني أقل من كده." },
  hba1c: { type: "number", key: "hba1c", label: "السكر التراكمي (HbA1c)", short: "السكر التراكمي", unit: "%", min: 3.5, max: 12, step: 0.1, mode: "decimal" },
  glucose: { type: "number", key: "glucose", label: "سكر الدم الصايم (FBS)", short: "سكر الدم", unit: "mg/dL", min: 50, max: 500, step: 1, mode: "numeric" },
  ap_hi: { type: "number", key: "ap_hi", label: "الرقم الكبير (الانقباضي)", short: "الرقم الكبير", unit: "mmHg", min: 70, max: 250, step: 1, mode: "numeric" },
  ap_lo: { type: "number", key: "ap_lo", label: "الرقم الصغير (الانبساطي)", short: "الرقم الصغير", unit: "mmHg", min: 40, max: 200, step: 1, mode: "numeric" },
  cholesterol: { type: "choice", key: "cholesterol", label: "الكوليسترول (الدهون)", options: OPT.level, allowEmpty: true },
  gluc: { type: "choice", key: "gluc", label: "مستوى السكر", options: OPT.level, allowEmpty: true },
  family_diabetes: { type: "choice", key: "family_diabetes", label: "حد من أهلك (أب أو أم أو أخ أو أخت) عنده سكر؟", short: "الإجابة", options: OPT.family },
  family_heart: { type: "choice", key: "family_heart", label: "حد من أهلك أصيب بمرض قلب (جلطة أو قسطرة أو عملية قلب)؟", short: "الإجابة", options: OPT.family }
};

const PROFILE_STEPS = [
  { id: "p1", scope: "profile", title: "عمرك ونوعك", sub: "بنسألك مرة واحدة بس، وبعدها بنحفظها في حسابك.", fields: [F.age, F.gender] },
  { id: "p2", scope: "profile", title: "طولك ووزنك", sub: "هنحسب منهم مؤشر كتلة الجسم (BMI) لوحدنا.", fields: [F.height_cm, F.weight_kg] },
  { id: "p3", scope: "profile", title: "التدخين", sub: "اختار الأقرب لحالتك.", fields: [F.smoking, F.cigs] },
  { id: "p4", scope: "profile", title: "عاداتك", sub: "آخر أسئلة عن بياناتك الأساسية.", fields: [F.alcohol, F.activity] }
];
const S_LABS = {
  id: "labs", scope: "disease", title: "تحاليل السكر", sub: "اكتب الرقمين من ورقة التحليل.", fields: [F.hba1c, F.glucose], guide: "glucose",
  help: `<details class="help"><summary>ايه ده؟</summary><p><strong>السكر التراكمي (HbA1c):</strong> تحليل بيقيس متوسط السكر في دمك آخر 2 لـ 3 شهور، ونتيجته نسبة زي 5.6 أو 6.8. بيتعمل بسحب عينة دم من غير صيام.<br><strong>سكر الدم الصايم (FBS):</strong> تحليل السكر العادي بعد صيام 8 ساعات، بالوحدة mg/dL، مثلًا 95.</p></details>`
};
const S_BP = {
  id: "bp", scope: "disease", title: "قياس ضغط الدم", sub: "الرقمين اللي على جهاز الضغط.", fields: [F.ap_hi, F.ap_lo], guide: "bp",
  help: `<details class="help"><summary>ايه ده؟</summary><p>الرقم الكبير (الانقباضي) بيبقى فوق على الجهاز، والصغير (الانبساطي) تحته. مثلًا "120 على 80". لو لسه ما قستش، اقرا الإرشادات تحت وقيس الأول.</p></details>`,
  check: o => (o.ap_hi <= o.ap_lo ? "الرقم الكبير لازم يكون أعلى من الصغير. راجع الرقمين." : "")
};
const S_LEVELS = {
  id: "levels", scope: "disease", title: "الكوليسترول والسكر", skippable: true,
  sub: "اختياري. لو دكتورك قالك نتيجة تحاليلك بالكلام، اختار الأقرب. لو مش عارف، تخطّى.", fields: [F.cholesterol, F.gluc]
};
const S_FAMILY_D = { id: "fam_d", scope: "disease", title: "تاريخ العيلة", sub: "ده بيعدّل النتيجة تعديل تقريبي.", fields: [F.family_diabetes] };
const S_FAMILY_H = { id: "fam_h", scope: "disease", title: "تاريخ العيلة", sub: "ده بيعدّل النتيجة تعديل تقريبي.", fields: [F.family_heart] };

const DISEASE_STEPS = {
  diabetes: { tests: [S_LABS, S_FAMILY_D], notests: [S_FAMILY_D] },
  heart: { tests: [S_BP, S_LEVELS, S_FAMILY_H], notests: [S_FAMILY_H] },
  hypertension: { tests: [S_BP], notests: [S_LEVELS] }
};

/* ================= حالة الويزارد ================= */
let wiz = null;

function startProfileEdit(mandatory = false) {
  wiz = { kind: "profile", mandatory, steps: PROFILE_STEPS, idx: 0, data: Object.assign({}, SHARED, load(KEYS.profile, {})) };
  go("#/w");
}
function startDisease(id, mode, prefill) {
  const profile = load(KEYS.profile, null);
  const steps = [].concat(profile ? [] : PROFILE_STEPS, DISEASE_STEPS[id][mode]);
  wiz = { kind: "disease", disease: id, mode, steps, idx: 0, data: Object.assign({}, SHARED, profile || {}, prefill || {}) };
  go("#/w");
}

function fieldHTML(f) {
  const v = wiz.data[f.key];
  const hidden = f.showIf && !f.showIf(wiz.data) ? " hidden" : "";
  const hint = f.hint ? `<span class="hint" style="flex-basis:100%">${f.hint}</span>` : "";
  if (f.type === "choice") {
    const cur = v === undefined ? (f.allowEmpty ? "" : null) : String(v);
    const opts = f.options.map(o => `<label><input type="radio" name="${f.key}" value="${o.v}"${cur !== null && cur === o.v ? " checked" : ""}><span>${o.t}</span></label>`).join("");
    return `<fieldset class="seg" data-field="${f.key}"${hidden}><legend>${f.label}</legend>${opts}${hint}</fieldset>`;
  }
  return `<div class="field" data-field="${f.key}"${hidden}>
    <label for="f_${f.key}">${f.label}</label>
    <div class="inputwrap"><input id="f_${f.key}" name="${f.key}" type="number" inputmode="${f.mode || "decimal"}" min="${f.min}" max="${f.max}" step="${f.step || "any"}" value="${v === undefined || v === null ? "" : v}"><span class="unit">${f.unit || ""}</span></div>
    ${f.hint ? `<span class="hint">${f.hint}</span>` : ""}</div>`;
}

function wizardView() {
  const step = wiz.steps[wiz.idx];
  const total = wiz.steps.length;
  const last = wiz.idx === total - 1;
  const hideBack = wiz.mandatory && wiz.idx === 0;
  return `
    <div class="top">
      ${hideBack ? "" : `<button class="iconbtn" data-act="wiz-back" aria-label="رجوع" type="button">${I.back}</button>`}
      <div class="stepno">الخطوة ${wiz.idx + 1} من ${total}</div>
    </div>
    <div class="progress" role="progressbar" aria-valuemin="1" aria-valuemax="${total}" aria-valuenow="${wiz.idx + 1}"><i style="width:${Math.round(((wiz.idx + 1) / total) * 100)}%"></i></div>
    <form class="step" data-form="wiz" novalidate>
      <h2>${step.title}</h2>
      ${step.sub ? `<p class="sub">${step.sub}</p>` : ""}
      ${step.fields.map(fieldHTML).join("")}
      ${step.help || ""}
      ${step.guide ? `<div class="linkrow"><span>مش عارف تقيس إزاي؟</span><a href="#/guide/${step.guide}">اقرا الإرشادات</a></div>` : ""}
      <p class="err" id="err" role="alert" hidden></p>
      <button class="btn" type="submit">${last ? (wiz.kind === "profile" ? "حفظ وبدء التطبيق" : "احسب النتيجة") : "التالي"} ${I.next}</button>
      ${step.skippable ? `<button class="btn ghost" type="button" data-act="wiz-skip">تخطّى</button>` : ""}
    </form>`;
}

function readStep(step, form) {
  const out = {};
  const errors = [];
  for (const f of step.fields) {
    if (f.showIf && !f.showIf(Object.assign({}, wiz.data, out))) continue;
    if (f.type === "choice") {
      const el = form.querySelector(`input[name="${f.key}"]:checked`);
      if (el) out[f.key] = el.value;
      else if (f.allowEmpty) out[f.key] = "";
      else errors.push(`اختار إجابة: ${f.short || f.label}`);
    } else {
      const raw = form.elements[f.key].value.trim();
      if (raw === "") {
        if (f.optional) out[f.key] = "";
        else errors.push(`اكتب ${f.short || f.label}.`);
        continue;
      }
      const n = Number(raw);
      if (!isFinite(n) || n < f.min || n > f.max) errors.push(`${f.short || f.label} لازم يكون بين ${f.min} و${f.max}.`);
      else out[f.key] = n;
    }
  }
  if (!errors.length && step.check) {
    const msg = step.check(Object.assign({}, wiz.data, out));
    if (msg) errors.push(msg);
  }
  return { out, errors };
}

function showErr(text) {
  const el = document.getElementById("err");
  if (!el) { toast(text); return; }
  el.textContent = text;
  el.hidden = false;
}

function syncConditional(form) {
  const step = wiz.steps[wiz.idx];
  const cur = Object.assign({}, wiz.data);
  step.fields.filter(f => f.type === "choice").forEach(f => {
    const el = form.querySelector(`input[name="${f.key}"]:checked`);
    if (el) cur[f.key] = el.value;
  });
  step.fields.filter(f => f.showIf).forEach(f => {
    const box = form.querySelector(`[data-field="${f.key}"]`);
    if (box) box.hidden = !f.showIf(cur);
  });
}

function saveProfile() {
  const p = {};
  PROFILE_KEYS.forEach(k => { if (wiz.data[k] !== undefined && wiz.data[k] !== "") p[k] = wiz.data[k]; });
  if (p.smoking !== "Current") delete p.cigs;
  persist(KEYS.profile, p);
  syncUserToServer();
}

function wizNext(form) {
  const step = wiz.steps[wiz.idx];
  const { out, errors } = readStep(step, form);
  if (errors.length) { showErr(errors[0]); return; }
  Object.assign(wiz.data, out);
  finishStep();
}
function wizSkip() {
  const step = wiz.steps[wiz.idx];
  step.fields.forEach(f => { wiz.data[f.key] = ""; });
  finishStep();
}
function wizBack() {
  if (wiz.idx > 0) { wiz.idx--; route(); return; }
  if (wiz.mandatory) return;
  const to = wiz.kind === "disease" ? `#/d/${wiz.disease}` : "#/";
  wiz = null;
  go(to);
}
function finishStep() {
  const step = wiz.steps[wiz.idx];
  const next = wiz.steps[wiz.idx + 1];
  if (step.scope === "profile" && (!next || next.scope !== "profile")) saveProfile();
  if (next) { wiz.idx++; route(); return; }
  if (wiz.kind === "profile") { wiz = null; toast("تم حفظ بياناتك في حسابك!"); go("#/"); return; }
  submitDisease();
}

/* ================= الحساب وحفظ النتيجة ================= */
function buildPayload(id, mode, d) {
  const num = k => (d[k] === undefined || d[k] === "" || d[k] === null ? null : Number(d[k]));
  const p = { age: Number(d.age), gender: d.gender, height_cm: Number(d.height_cm), weight_kg: Number(d.weight_kg), smoking: d.smoking };
  if (id !== "diabetes") { p.alcohol = Number(d.alcohol); p.active = d.activity === "enough" ? 1 : 0; }
  if (id === "diabetes") {
    if (mode === "tests") { p.hba1c = num("hba1c"); p.glucose = num("glucose"); }
    if (d.family_diabetes === "yes") p.family_diabetes = true;
  } else if (id === "heart") {
    if (mode === "tests") {
      p.ap_hi = num("ap_hi"); p.ap_lo = num("ap_lo");
      if (num("cholesterol") !== null) p.cholesterol = num("cholesterol");
      if (num("gluc") !== null) p.gluc = num("gluc");
    }
    if (d.family_heart === "yes") p.family_heart = true;
  } else {
    if (mode === "tests") { p.ap_hi = num("ap_hi"); p.ap_lo = num("ap_lo"); }
    else {
      if (num("cholesterol") !== null) p.cholesterol = num("cholesterol");
      if (num("gluc") !== null) p.gluc = num("gluc");
    }
  }
  return p;
}

async function submitDisease() {
  const { disease, mode } = wiz;
  const payload = buildPayload(disease, mode, wiz.data);
  show(`<div class="loading" role="status">بنحسب...</div>`);
  const r = await api(`/api/${disease}`, payload);
  if (!r.ok) {
    wiz.idx = wiz.steps.length - 1;
    route();
    showErr(r.error);
    return;
  }
  saveResult(disease, mode, r.data, payload);
  wiz = null;
  go(`#/r/${disease}`);
}

function saveResult(id, mode, resp, inputs = null) {
  const all = load(KEYS.results, {});
  const list = all[id] || [];
  list.push({ t: Date.now(), mode, resp, inputs });
  all[id] = list.slice(-30);
  persist(KEYS.results, all);
  syncUserToServer();
}
function lastResult(id) {
  const list = load(KEYS.results, {})[id];
  return list && list.length ? list[list.length - 1] : null;
}
const HOME_BP_LEVEL = { indicative_high: "high", borderline: "medium", normal: "low" };
const HOME_GLU_LEVEL = { diabetes_range: "high", prediabetes_range: "medium", normal: "low" };
function resultLevel(r) {
  if (r.source === "home_bp") return HOME_BP_LEVEL[r.verdict];
  if (r.source === "home_glucose") return HOME_GLU_LEVEL[r.verdict];
  if (r.method === "measured") return BP_INFO[r.category].level;
  return r.level;
}

/* ================= الشاشات ================= */
function profileSummary() {
  const p = load(KEYS.profile, null);
  if (!p) return "";
  return `${p.age} سنة، ${p.gender === "Male" ? "ذكر" : "أنثى"}، ${p.height_cm} سم، ${p.weight_kg} كجم`;
}

function homeView() {
  const user = load(KEYS.user, { full_name: "صديقي" });
  const cards = ORDER.map(id => {
    const d = DISEASES[id];
    const last = lastResult(id);
    const chip = last
      ? `<span style="display:block;margin-top:8px">${levelChip(resultLevel(last.resp))} <span class="d-en">${shortDate(last.t)}</span></span>`
      : `<span class="chip">لسه ما اتقدّرش</span>`;
    return `
      <a class="disease" href="#/d/${id}" aria-label="${d.name}: ${d.desc}">
        <span class="pic">${I[id]}</span>
        <span class="d-body">
          <span class="d-name">${d.name}</span> <span class="d-en">${d.en}</span>
          <span class="d-desc">${d.desc}</span>${chip}
        </span>
        <span class="go">${I.next}</span>
      </a>`;
  }).join("");
  const sum = profileSummary();
  const profileBox = sum
    ? `<div class="linkrow"><span>بياناتك: ${sum}</span><button class="linkbtn" data-act="edit-profile" type="button">تعديل</button></div>`
    : `<div class="linkrow"><span>لسه مسجلتش بياناتك الأساسية</span><button class="linkbtn" data-act="edit-profile" type="button">سجّلها دلوقتي</button></div>`;
  return `
    <h1>أهلاً يا ${esc(user.full_name)}</h1>
    <p class="sub">اختار اللي عايز تطمّن عليه، أو تابع رحلة الـ Glow Up الصحي.</p>
    <a class="gu-banner" href="#/glowup">
      <span>
        <span class="gu-banner-title"> رحلة الـ Glow Up الصحي</span>
        <span class="gu-banner-sub">مؤشر صحتك الحيوية، عمرك الصحي، التذكيرات، ومحاكي التحسن</span>
      </span>
      <span class="go">${I.next}</span>
    </a>
    ${profileBox}${cards}
    <p class="note">كل نتايجك وبياناتك محفوظة في حسابك على GlowUp. ده تقدير مبدئي للتوعية، مش تشخيص طبي، فاستشر دكتور دايمًا.</p>`;
}

function diseaseView(id) {
  const d = DISEASES[id];
  const mode = (key, icon, m, main) => `
    <button class="mode${main ? " main" : ""}" data-act="mode" data-disease="${id}" data-mode="${key}" type="button">
      <span class="mode-head">${I[icon]}<span>${m.title}</span>${m.badge ? `<span class="badge">${m.badge}</span>` : ""}</span>
      <p class="mode-text">${m.text}</p>
    </button>`;
  const sum = profileSummary();
  const profileBox = sum
    ? `<div class="linkrow"><span>هنستخدم بياناتك المحفوظة: ${sum}</span><button class="linkbtn" data-act="edit-profile" type="button">تعديل</button></div>`
    : "";
  const last = lastResult(id);
  const lastBox = last
    ? `<a class="linkrow" href="#/r/${id}"><span>آخر نتيجة ${levelChip(resultLevel(last.resp))}</span><span class="d-en">${shortDate(last.t)}</span></a>`
    : "";
  return `
    <div class="top">
      <a class="iconbtn" href="#/" aria-label="رجوع">${I.back}</a>
      <div><h2>${d.name}</h2><div class="en">${d.en}</div></div>
    </div>
    ${lastBox}${profileBox}
    <p class="lead">عندك تحاليل أو قياسات؟ اختار الطريقة اللي تناسبك:</p>
    ${mode("tests", "flask", d.tests, true)}
    ${mode("notests", "user", d.notests, false)}
    ${mode("home", "calendar", d.home, false)}
    <div class="linkrow"><span>${I.book.replace("<svg", '<svg width="20" height="20"')}</span><a href="#/guide/${d.guide}">إرشادات القياس في البيت</a></div>`;
}

/* ---------- النتيجة ---------- */
function position(p, thr) {
  const half = thr / 2;
  let pos;
  if (p < half) pos = (p / half) * 33.3;
  else if (p < thr) pos = 33.3 + ((p - half) / half) * 33.3;
  else pos = 66.6 + ((p - thr) / (1 - thr)) * 33.4;
  return Math.min(97, Math.max(3, pos));
}
function meterHTML(p, thr) {
  return `<div class="meter" aria-hidden="true"><span class="zone"></span><span class="zone"></span><span class="zone"></span><i class="dot" data-pos="${position(p, thr).toFixed(1)}"></i></div>
    <div class="ticks" aria-hidden="true"><span>منخفض</span><span>متوسط</span><span>مرتفع</span></div>`;
}

function modelResultHTML(id, r) {
  const pct = Math.round(r.probability * 100);
  const meta = [`مؤشر كتلة الجسم (BMI): ${r.bmi}`, MODEL_LABEL[r.model]];
  if (r.family_adjusted) meta.push("اتعدّلت بسبب التاريخ العائلي (تقدير تقريبي)");
  let html = `
    <section class="hero" data-level="${r.level}">
      <div class="hero-top"><span class="pct">${pct}%<small>احتمال تقديري</small></span>${levelChip(r.level)}</div>
      ${meterHTML(r.probability, r.threshold)}
      <p class="text">${LEVEL_NOTE[r.level]}</p>
      <p class="meta">${esc(meta.join(" · "))}</p>
    </section>`;
  let tip = null;
  if (id === "diabetes" && r.model === "no_labs") tip = ["النتيجة من غير تحاليل. أضف السكر التراكمي (HbA1c) وسكر الدم الصايم لنتيجة أدق.", "أضيف تحاليلي"];
  if (id === "heart" && r.model === "C_basic") tip = ["النتيجة من غير قياس الضغط. أضف قراءة الضغط لنتيجة أدق.", "أضيف قياس الضغط"];
  if (id === "hypertension") tip = ["ده تقدير من بياناتك، مش قياس. قيس ضغطك بجهاز لتصنيف مباشر.", "عندي قراءة ضغط"];
  if (tip) {
    html += `<div class="box"><strong>عشان نتيجتك تبقى أدق</strong>${esc(tip[0])}</div>
      <button class="btn small" data-act="start" data-disease="${id}" data-mode="tests" type="button">${tip[1]}</button>`;
  }
  return html;
}

function bpMeasuredHTML(r) {
  const info = BP_INFO[r.category];
  return `
    <section class="hero" data-level="${info.level}">
      <div class="hero-top"><span class="pct">${r.ap_hi}/${r.ap_lo}<small>mmHg</small></span>${levelChip(info.level, info.word)}</div>
      <p class="text">${info.note}</p>
      <p class="meta">تصنيف مباشر من قراءتك (من غير موديل). القراءة الواحدة مش كفاية للتشخيص.</p>
    </section>`;
}

const HOME_BP_TEXT = {
  indicative_high: ["مؤشر على ارتفاع الضغط", "متوسط قراءاتك في البيت 135/85 أو أعلى، وده مؤشر على ارتفاع الضغط. اعرض القراءات على دكتور عشان يأكّد ويقرّر."],
  borderline: ["قريب من الحد", "متوسطك قريب من الحد (بين 130/80 و135/85). كمّل القياس لحد 7 أيام، وراجع دكتور لو فضل كده."],
  normal: ["في المدى الطبيعي", "متوسطك أقل من 130/80، وده في المدى الطبيعي. كرّر القياس كل فترة."]
};
function homeBpResultHTML(r) {
  const level = HOME_BP_LEVEL[r.verdict];
  const t = HOME_BP_TEXT[r.verdict];
  const part = (label, s) => s ? `<div class="stat"><b>${s.sys}/${s.dia}</b><span>${label} (${s.n})</span></div>` : "";
  const rel = r.reliability === "strong"
    ? `عدد القراءات كفاية (${r.n} قراءة في ${r.days} أيام).`
    : `القراءات قليلة نسبيًا (${r.n} قراءة في ${r.days} أيام). الأفضل 12 قراءة على الأقل في 3 أيام.`;
  return `
    <section class="hero" data-level="${level}">
      <div class="hero-top"><span class="pct">${r.avg_sys}/${r.avg_dia}<small>المتوسط</small></span>${levelChip(level, t[0])}</div>
      <div class="stats">${part("الصبح", r.morning)}${part("المساء", r.evening)}<div class="stat"><b>${r.n}</b><span>قراءة</span></div></div>
      <p class="text">${t[1]}</p>
      <p class="meta">${rel} ده مؤشر مش تشخيص.</p>
    </section>
    ${r.urgent ? `<div class="box alert"><strong>تنبيه</strong>فيه قراءة أعلى من 180/120. لو معاك ألم في الصدر أو ضيق نفس أو صداع شديد روح الطوارئ فورًا، وإلا كلّم دكتور النهارده.</div>` : ""}`;
}

const HOME_GLU_TEXT = {
  diabetes_range: ["في نطاق السكر", "متوسط سكرك الصايم 126 أو أعلى، وده في نطاق السكر. أجهزة البيت مش للتشخيص، فاعمل تحليل سكر صايم في معمل وكلّم دكتور عشان يأكّد."],
  prediabetes_range: ["نطاق ما قبل السكر", "متوسطك بين 100 و125 (أو فيه قراءات مرتفعة). ده نطاق ما قبل السكر. اعمل تحليل معمل وراجع دكتور."],
  normal: ["طبيعي", "متوسط سكرك الصايم أقل من 100، وده طبيعي. كرّر القياس كل فترة، خصوصًا لو عندك تاريخ عائلي."]
};
function homeGlucoseResultHTML(r) {
  const level = HOME_GLU_LEVEL[r.verdict];
  const t = HOME_GLU_TEXT[r.verdict];
  let extra = "";
  if (r.very_high_flag) extra += `<div class="box alert"><strong>تنبيه</strong>فيه قراءة 300 أو أكتر. كلّم دكتور النهارده، وروح الطوارئ لو معاك عطش شديد أو قيء أو تنفس سريع.</div>`;
  if (r.low_flag) extra += `<div class="box warn"><strong>تنبيه</strong>فيه قراءة صايمة أقل من 70. كرّر القياس، ولو معاك رعشة أو عرق أو دوخة كلّم دكتور.</div>`;
  return `
    <section class="hero" data-level="${level}">
      <div class="hero-top"><span class="pct">${r.avg}<small>mg/dL المتوسط</small></span>${levelChip(level, t[0])}</div>
      <div class="stats"><div class="stat"><b>${r.min}</b><span>أقل قراءة</span></div><div class="stat"><b>${r.max}</b><span>أعلى قراءة</span></div><div class="stat"><b>${r.n}</b><span>قراءة</span></div></div>
      <p class="text">${t[1]}</p>
      <p class="meta">جهاز البيت ممكن يختلف عن المعمل بحوالي 15%. ده مؤشر مش تشخيص.</p>
    </section>${extra}`;
}

function resultView(id) {
  const d = DISEASES[id];
  const last = lastResult(id);
  if (!last) return diseaseView(id);
  const r = last.resp;
  let body;
  if (r.source === "home_bp") body = homeBpResultHTML(r);
  else if (r.source === "home_glucose") body = homeGlucoseResultHTML(r);
  else if (r.method === "measured") body = bpMeasuredHTML(r);
  else body = modelResultHTML(id, r);
  const warns = (r.warnings || []).length ? `<div class="box warn"><ul>${r.warnings.map(w => `<li>${esc(w)}</li>`).join("")}</ul></div>` : "";
  const fromHome = last.mode === "home";
  return `
    <div class="top">
      <a class="iconbtn" href="#/" aria-label="الرئيسية">${I.back}</a>
      <div><h2>نتيجة ${d.name}</h2><div class="en">${d.en} · ${shortDate(last.t)}</div></div>
    </div>
    ${body}${warns}
    ${fromHome ? "" : `<a class="btn ghost small" href="#/check/${d.check}">اعمل فحص 3 أيام في البيت</a>`}
    <button class="btn ghost small" data-act="${fromHome ? "mode" : "start"}" data-disease="${id}" data-mode="${fromHome ? "tests" : last.mode}" type="button">${fromHome ? "أضيف تحاليل أو قياسات" : "عدّل إجاباتك"}</button>
    <a class="btn ghost small" href="#/">الرئيسية</a>
    <p class="note">${DISCLAIMER}</p>`;
}

/* ---------- الإرشادات ---------- */
function guideView(kind) {
  const g = GUIDES[kind];
  const cards = g.sections.map(s => {
    let inner = `<h3>${s.h}</h3>`;
    if (s.list) inner += `<ul>${s.list.map(x => `<li>${x}</li>`).join("")}</ul>`;
    if (s.ol) inner += `<ol>${s.ol.map(x => `<li>${x}</li>`).join("")}</ol>`;
    if (s.table) {
      inner += `<table class="times"><thead><tr>${s.table.head.map(h => `<th>${h}</th>`).join("")}</tr></thead><tbody>${
        s.table.rows.map(r => `<tr>${r.map(c => `<td>${c}</td>`).join("")}</tr>`).join("")}</tbody></table>`;
    }
    return `<section class="gcard">${inner}</section>`;
  }).join("");
  return `
    <div class="top">
      <button class="iconbtn" data-act="guide-back" aria-label="رجوع" type="button">${I.back}</button>
      <div><h2>${g.title}</h2><div class="en">${g.en}</div></div>
    </div>
    <p class="lead">إرشادات عامة للتوعية. اتبع تعليمات جهازك، ولو عندك مرض أو بتاخد دوا اسأل دكتورك.</p>
    ${cards}
    <a class="btn" href="#/check/${kind}">ابدأ فحص 3 أيام</a>`;
}

/* ---------- فحص البيت ---------- */
const CHECK = {
  bp: { disease: "hypertension", title: "فحص الضغط 3 أيام", en: "Home blood pressure", min: 6, api: "/api/home/bp",
        intro: "قيس ضغطك مرتين كل صباح ومرتين كل مساء لمدة 3 أيام (12 قراءة). بنحسب المتوسط، وده أدق من قراءة واحدة.",
        slots: [{ id: "morning", label: "الصبح", need: 2 }, { id: "evening", label: "المساء", need: 2 }] },
  glucose: { disease: "diabetes", title: "فحص السكر الصايم 3 أيام", en: "Home fasting glucose", min: 3, api: "/api/home/glucose",
        intro: "قيس سكرك كل صباح وإنت صايم (8 ساعات من غير أكل) لمدة 3 صباحات. بنحسب المتوسط.",
        slots: [{ id: "fasting", label: "صايم", need: 1 }] }
};
const slotOf = (kind, r) => (kind === "bp" ? r.slot : "fasting");

function checkView(kind) {
  const c = CHECK[kind];
  const st = load(KEYS.home, {})[kind];
  const head = `
    <div class="top">
      <a class="iconbtn" href="#/" aria-label="الرئيسية">${I.back}</a>
      <div><h2>${c.title}</h2><div class="en">${c.en}</div></div>
    </div>`;
  const guideRow = `<div class="linkrow"><span>إرشادات القياس الصح</span><a href="#/guide/${kind}">اقرا الإرشادات</a></div>`;
  if (!st) {
    return `${head}<p class="lead">${c.intro}</p>${guideRow}
      <button class="btn" data-act="check-start" data-kind="${kind}" type="button">ابدأ الفحص من النهارده</button>
      <p class="note">${DISCLAIMER}</p>`;
  }
  const days = st.days || 3;
  const dates = Array.from({ length: days }, (_, i) => addDays(st.start, i));
  const dayCards = dates.map(date => {
    const slots = c.slots.map(s => {
      const n = st.readings.filter(r => r.date === date && slotOf(kind, r) === s.id).length;
      return `<span class="slot${n >= s.need ? " done" : ""}">${s.label} ${n}/${s.need}</span>`;
    }).join("");
    return `<div class="day"><b>${dayLabel(date)}</b><div class="slots">${slots}</div></div>`;
  }).join("");

  const today = todayStr();
  const defDate = dates.includes(today) ? today : dates[0];
  const defSlot = new Date().getHours() < 15 ? "morning" : "evening";
  const dateOpts = dates.map(d => `<option value="${d}"${d === defDate ? " selected" : ""}>${dayLabel(d)}</option>`).join("");
  const form = kind === "bp"
    ? `<form class="panel" data-form="reading" data-kind="bp" novalidate>
        <h3>سجّل قراءة</h3>
        <div class="field"><label for="r_date">اليوم</label><select id="r_date" name="date">${dateOpts}</select></div>
        <div class="field"><label for="r_slot">الوقت</label><select id="r_slot" name="slot"><option value="morning"${defSlot === "morning" ? " selected" : ""}>الصبح</option><option value="evening"${defSlot === "evening" ? " selected" : ""}>المساء</option></select></div>
        <div class="row2">
          <div class="field"><label for="r_sys">الكبير</label><div class="inputwrap"><input id="r_sys" name="sys" type="number" inputmode="numeric" min="70" max="250"><span class="unit">mmHg</span></div></div>
          <div class="field"><label for="r_dia">الصغير</label><div class="inputwrap"><input id="r_dia" name="dia" type="number" inputmode="numeric" min="40" max="200"><span class="unit">mmHg</span></div></div>
        </div>
        <p class="err" id="err" role="alert" hidden></p>
        <button class="btn small" type="submit">سجّل القراءة</button>
      </form>`
    : `<form class="panel" data-form="reading" data-kind="glucose" novalidate>
        <h3>سجّل قراءة</h3>
        <div class="field"><label for="r_date">اليوم</label><select id="r_date" name="date">${dateOpts}</select></div>
        <div class="field"><label for="r_val">سكر الدم الصايم</label><div class="inputwrap"><input id="r_val" name="value" type="number" inputmode="numeric" min="40" max="600"><span class="unit">mg/dL</span></div></div>
        <p class="err" id="err" role="alert" hidden></p>
        <button class="btn small" type="submit">سجّل القراءة</button>
      </form>`;

  const sorted = st.readings.slice().sort((a, b) => (a.date + (a.slot || "")).localeCompare(b.date + (b.slot || "")));
  const rows = sorted.map(r => {
    const label = kind === "bp" ? `${r.sys}/${r.dia}` : `${r.value} mg/dL`;
    const when = `${dayLabel(r.date)}${kind === "bp" ? " · " + (r.slot === "morning" ? "الصبح" : "المساء") : ""}`;
    return `<div class="reading"><span><b>${label}</b><br><span class="meta">${when}</span></span>
      <button class="del" data-act="del-reading" data-kind="${kind}" data-id="${r.id}" type="button" aria-label="مسح القراءة">${I.trash}</button></div>`;
  }).join("");
  const n = st.readings.length;
  const need = c.min - n;
  const list = n ? `<section class="panel"><h3>قراءاتك (${n})</h3>${rows}</section>` : "";
  const extend = days === 3 ? `<button class="btn ghost small" data-act="check-extend" data-kind="${kind}" type="button">مدّد الفحص لـ 7 أيام (أدق)</button>` : "";
  let result = "";
  if (st.result) {
    result = kind === "bp" ? homeBpResultHTML(st.result) : homeGlucoseResultHTML(st.result);
    if (kind === "bp") {
      result += `<button class="btn small" data-act="bp-to-heart" data-sys="${st.result.avg_sys}" data-dia="${st.result.avg_dia}" type="button">استخدم المتوسط في تقدير القلب</button>`;
    }
  }
  return `${head}<p class="lead">${c.intro}</p>${guideRow}
    <div class="days">${dayCards}</div>${extend}
    ${form}${list}
    <button class="btn" data-act="check-calc" data-kind="${kind}" type="button"${need > 0 ? " disabled" : ""}>${need > 0 ? `احسب النتيجة (محتاج ${need} قراءة كمان)` : "احسب النتيجة"}</button>
    ${result}
    <button class="btn ghost small" data-act="check-reset" data-kind="${kind}" type="button">ابدأ فحص جديد</button>
    <p class="note">${DISCLAIMER}</p>`;
}

function checkStart(kind) {
  const all = load(KEYS.home, {});
  all[kind] = { start: todayStr(), days: 3, readings: [], result: null };
  persist(KEYS.home, all);
  syncUserToServer();
  route({ keepScroll: true });
}
function checkExtend(kind) {
  const all = load(KEYS.home, {});
  if (all[kind]) { all[kind].days = 7; persist(KEYS.home, all); syncUserToServer(); }
  route({ keepScroll: true });
}
function checkReset(kind) {
  if (!confirm("تبدأ فحص جديد وتمسح القراءات الحالية؟")) return;
  const all = load(KEYS.home, {});
  delete all[kind];
  persist(KEYS.home, all);
  syncUserToServer();
  route({ keepScroll: true });
}
function addReading(form) {
  const kind = form.dataset.kind;
  const all = load(KEYS.home, {});
  const st = all[kind];
  if (!st) return;
  const id = String(Date.now()) + Math.floor(Math.random() * 1000);
  const date = form.elements.date.value;
  if (kind === "bp") {
    const sys = Number(form.elements.sys.value), dia = Number(form.elements.dia.value);
    if (!form.elements.sys.value || !form.elements.dia.value) { showErr("اكتب الرقمين (الكبير والصغير)."); return; }
    if (!(sys >= 70 && sys <= 250 && dia >= 40 && dia <= 200)) { showErr("الأرقام خارج المدى المنطقي. راجعها."); return; }
    if (sys <= dia) { showErr("الرقم الكبير لازم يكون أعلى من الصغير."); return; }
    st.readings.push({ id, date, slot: form.elements.slot.value, sys, dia });
  } else {
    const value = Number(form.elements.value.value);
    if (!form.elements.value.value) { showErr("اكتب رقم السكر."); return; }
    if (!(value >= 40 && value <= 600)) { showErr("الرقم خارج المدى المنطقي. راجعه."); return; }
    st.readings.push({ id, date, value });
  }
  st.result = null;
  persist(KEYS.home, all);
  syncUserToServer();
  route({ keepScroll: true });
}
function delReading(kind, id) {
  const all = load(KEYS.home, {});
  if (!all[kind]) return;
  all[kind].readings = all[kind].readings.filter(r => r.id !== id);
  all[kind].result = null;
  persist(KEYS.home, all);
  syncUserToServer();
  route({ keepScroll: true });
}
async function checkCalc(kind) {
  const c = CHECK[kind];
  const all = load(KEYS.home, {});
  const st = all[kind];
  if (!st) return;
  const readings = st.readings.map(r => (kind === "bp" ? { date: r.date, slot: r.slot, sys: r.sys, dia: r.dia } : { date: r.date, value: r.value }));
  const res = await api(c.api, { readings });
  if (!res.ok) { toast(res.error); return; }
  const resp = Object.assign({ source: kind === "bp" ? "home_bp" : "home_glucose" }, res.data);
  st.result = resp;
  persist(KEYS.home, all);
  saveResult(c.disease, "home", resp);
  route({ keepScroll: true });
}

/* ---------- شاشة رحلة الـ Glow Up والكوتش والإشعارات ---------- */
let guState = null;
let notifInterval = null;

function coachFeedback(score, realAge, healthAge) {
  const diff = healthAge - realAge;
  if (diff <= -3 && score >= 75) {
    return {
      tone: "good",
      color: "#22c55e",
      tier: "ممتاز ",
      title: `عاش! جسمك أصغر من سنك بـ ${Math.abs(diff)} سنين`,
      msg: "أنت ماشي على خطة Glow Up صح أوي ومؤشراتك ممتازة. حافظ على نفس الرياضة والالتزام ده عشان تفضل في القمة."
    };
  }
  if (diff <= 2 && score >= 60) {
    return {
      tone: "good",
      color: "#3b82f6",
      tier: "جيد ومستقر ",
      title: "وضعك متوازن وقريب من سنك الحقيقي",
      msg: "أنت في منطقة الأمان، بس بتكة بسيطة (زي المشي 30 دقيقة أو تقليل الوزن كام كيلو) هتعدّي للمستوى الممتاز وتصغّر عمرك الصحي."
    };
  }
  if (diff <= 7) {
    return {
      tone: "mid",
      color: "#f59e0b",
      tier: "يحتاج انتباه ",
      title: `خد بالك.. جسمك سبق سنك بـ ${diff} سنين!`,
      msg: `عمرك الحقيقي ${realAge} سنة بس مؤشرات صحتك زي واحد عنده ${healthAge} سنة. لسه بدري جداً وتقدر ترجع بسرعة لو التزمت بالمشي وتظبيط عاداتك من الأسبوع ده.`
    };
  }
  return {
    tone: "bad",
    color: "#ef4444",
    tier: "جرس إنذار ",
    title: `لازم تلحق نفسك! فرق ${diff} سنة عن عمرك الحقيقي`,
    msg: `أنت عندك ${realAge} سنة بس جسمك شايل حمل زي واحد عنده ${healthAge} سنة! ده جرس إنذار واضح: ابدأ غيّر روتينك من النهاردة، تابع ضغطك وسكرك بانتظام، وراجع دكتور عشان تطمّن.`
  };
}

function getMissingChecks() {
  const alerts = [];
  const now = Date.now();
  const weekMs = 7 * 24 * 60 * 60 * 1000;
  const lastBp = lastResult("hypertension");
  const lastGlu = lastResult("diabetes");

  if (!lastBp || (now - lastBp.t) > weekMs) {
    alerts.push({
      text: "بقالك فترة مقستش ضغطك! قياس سريع هيخلّي متابعتك أدق.",
      btn: "قيس الضغط",
      href: "#/d/hypertension"
    });
  }
  if (!lastGlu || (now - lastGlu.t) > weekMs) {
    alerts.push({
      text: "لسه مسجلتش فحص السكر الأسبوع ده. اطمّن على سكرك دلوقتي.",
      btn: "افحص السكر",
      href: "#/d/diabetes"
    });
  }
  return alerts;
}

function sendAppNotification(title, body) {
  if ("Notification" in window && Notification.permission === "granted") {
    try { new Notification(title, { body }); } catch (e) {}
  }
  toast(`${title}: ${body}`);
}

async function toggleNotifications() {
  if (!("Notification" in window)) {
    toast("المتصفح ده مش بيدعم الإشعارات، بس التنبيهات جوه التطبيق شغالة.");
    return;
  }
  const enabled = load("gu_notif_on", false);
  if (enabled) {
    persist("gu_notif_on", false);
    if (notifInterval) { clearInterval(notifInterval); notifInterval = null; }
    toast("تم إيقاف الإشعارات.");
    if (guState) show(renderGlowUp(), { keepScroll: true });
    return;
  }
  const perm = await Notification.requestPermission();
  if (perm !== "granted") {
    toast("لازم تسمح بالإشعارات من إعدادات المتصفح الأول.");
    return;
  }
  persist("gu_notif_on", true);
  startNotifLoop();
  sendAppNotification("Glow Up ", "تم تفعيل إشعارات المتابعة! هنفكرك بالرياضة وقياس الضغط والسكر.");
  if (guState) show(renderGlowUp(), { keepScroll: true });
}

function startNotifLoop() {
  if (notifInterval) clearInterval(notifInterval);
  if (!load("gu_notif_on", false)) return;
  const nudges = [
    ["وقت الحركة! ", "يلا قوم امشي 15 دقيقة دلوقتي عشان تزوّد مؤشر الـ Glow Up بتاعك."],
    ["اطمّن على ضغطك ", "لو لسه مقستش ضغطك النهاردة، خد دقيقتين وسجّل قراءتك."],
    ["اشرب مية واتحرك ", "كوباية مية ومشي 5 دقايق بيفرقوا جداً في نشاطك وصحة قلبك."],
    ["فحص السكر الصايم ", "لو عندك جهاز سكر في البيت، افتكر تقيس بكره الصبح وإنت صايم."]
  ];
  let idx = 0;
  // إشعار تلقائي كل 30 دقيقة طالما التطبيق مفتوح
  notifInterval = setInterval(() => {
    const [t, b] = nudges[idx % nudges.length];
    idx++;
    sendAppNotification(t, b);
  }, 30 * 60 * 1000);
}

function buildBaseProfile() {
  const p = load(KEYS.profile, null);
  if (!p) return null;
  const payload = {
    age: Number(p.age),
    gender: p.gender,
    height_cm: Number(p.height_cm),
    weight_kg: Number(p.weight_kg),
    smoking: p.smoking,
    alcohol: Number(p.alcohol || 0),
    active: p.activity === "enough" ? 1 : 0
  };

  // 1. سحب آخر تحاليل السكر (التراكمي + الصايم)
  const allRes = load(KEYS.results, {});
  const dList = (allRes.diabetes || []).slice().reverse();
  const lastD = dList.find(x => x.inputs && x.inputs.hba1c != null && x.inputs.glucose != null);
  if (lastD) {
    payload.hba1c = Number(lastD.inputs.hba1c);
    payload.glucose = Number(lastD.inputs.glucose);
  }

  // 2. سحب أحدث قراءة ضغط (سواء من فحص البيت أو من صفحة الضغط أو القلب)
  let bpBest = null;
  const homeBp = load(KEYS.home, {}).bp;
  if (homeBp && homeBp.result) {
    bpBest = { t: 0, ap_hi: homeBp.result.avg_sys, ap_lo: homeBp.result.avg_dia };
  }
  for (const key of ["hypertension", "heart"]) {
    const list = (allRes[key] || []).slice().reverse();
    const found = list.find(x => (x.inputs && x.inputs.ap_hi != null && x.inputs.ap_lo != null)
                              || (x.resp && x.resp.ap_hi != null && x.resp.ap_lo != null));
    if (found && (!bpBest || found.t > bpBest.t)) {
      const src = (found.inputs && found.inputs.ap_hi != null) ? found.inputs : found.resp;
      bpBest = { t: found.t, ap_hi: Number(src.ap_hi), ap_lo: Number(src.ap_lo) };
    }
  }
  if (bpBest) {
    payload.ap_hi = bpBest.ap_hi;
    payload.ap_lo = bpBest.ap_lo;
  }

  // 3. سحب الكوليسترول أو مستوى السكر لو متسجلين في القلب أو الضغط
  for (const key of ["heart", "hypertension"]) {
    const list = (allRes[key] || []).slice().reverse();
    const found = list.find(x => x.inputs && (x.inputs.cholesterol != null || x.inputs.gluc != null));
    if (found) {
      if (payload.cholesterol == null && found.inputs.cholesterol != null) payload.cholesterol = Number(found.inputs.cholesterol);
      if (payload.gluc == null && found.inputs.gluc != null) payload.gluc = Number(found.inputs.gluc);
    }
  }

  return payload;
}

async function openGlowUp(simOverrides = null) {
  const base = buildBaseProfile();
  if (!base) {
    toast("سجّل بياناتك الأساسية الأول عشان نحسب مؤشر الـ Glow Up.");
    startProfileEdit();
    return;
  }
  const queryPayload = Object.assign({}, base, simOverrides || {});
  show(`<div class="loading" role="status">بنحسب مؤشر الـ Glow Up...</div>`);
  const r = await api("/api/glowup", queryPayload);
  if (!r.ok) { toast(r.error); go("#/"); return; }

  if (!simOverrides) {
    const hist = load(KEYS.guHistory, []);
    const today = todayStr();
    const filtered = hist.filter(x => x.date !== today);
    filtered.push({ date: today, score: r.data.score, health_age: r.data.health_age });
    persist(KEYS.guHistory, filtered.slice(-14));
    syncUserToServer();
  }
  guState = { base, sim: queryPayload, data: r.data, isSim: Boolean(simOverrides) };
  show(renderGlowUp());
}

function renderGlowUp() {
  const { sim, data, isSim } = guState;
  const fb = coachFeedback(data.score, data.real_age, data.health_age);
  const circ = 2 * Math.PI * 62;
  const dashOffset = circ * (1 - data.score / 100);

  const missingHTML = getMissingChecks().map(a => `
    <div class="smart-alert">
      <p>⏰ ${esc(a.text)}</p>
      <a href="${a.href}">${a.btn}</a>
    </div>`).join("");

  const doneMap = load(KEYS.remDone, {});
  const today = todayStr();
  let doneCount = 0;
  const remsHTML = data.reminders.map(rem => {
    const isDone = doneMap[rem.id] === today;
    if (isDone) doneCount++;
    const usedLabs = [];
  if (sim.ap_hi != null && sim.ap_lo != null) usedLabs.push(`الضغط ${sim.ap_hi}/${sim.ap_lo}`);
  if (sim.hba1c != null && sim.glucose != null) usedLabs.push(`التراكمي ${sim.hba1c}% · الصايم ${sim.glucose}`);
  const labsNote = usedLabs.length
    ? `<p class="meta" style="margin-top:10px"> محسوب باستخدام آخر تحاليلك: ${usedLabs.join(" | ")}</p>`
    : `<p class="meta" style="margin-top:10px"> أضف قياس الضغط أو تحاليل السكر عشان المؤشر يبقى أدق.</p>`;
    return `
      <div class="rem-item">
        <button class="rem-chk${isDone ? " done" : ""}" data-act="toggle-rem" data-id="${rem.id}" type="button" aria-label="تحديد كمكتمل">${isDone ? "" : ""}</button>
        <div class="rem-body">
          <div class="rem-title">${esc(rem.title)} <span class="rem-freq">${esc(rem.freq)}</span></div>
          <p class="rem-desc">${esc(rem.desc)}</p>
        </div>
      </div>`;
  }).join("");
  const totalRems = data.reminders.length || 1;
  const pctDone = Math.round((doneCount / totalRems) * 100);

  const hist = load(KEYS.guHistory, []);
  const histHTML = hist.length > 0
    ? `<section class="panel">
        <h3>تطور مؤشر الـ Glow Up بتاعك</h3>
        <div class="hist-chart">
          ${hist.slice(-7).map(h => `
            <div class="hist-col">
              <span class="hist-val">${h.score}</span>
              <div class="hist-bar" style="height:${Math.max(12, h.score)}%"></div>
              <span class="hist-dt">${h.date.slice(5)}</span>
            </div>`).join("")}
        </div>
      </section>`
    : "";

  const notifOn = load("gu_notif_on", false);

  const usedLabs = [];
  if (sim.ap_hi != null && sim.ap_lo != null) usedLabs.push(`الضغط ${sim.ap_hi}/${sim.ap_lo}`);
  if (sim.hba1c != null && sim.glucose != null) usedLabs.push(`التراكمي ${sim.hba1c}% · الصايم ${sim.glucose}`);
  const labsNote = usedLabs.length
    ? `<p class="meta" style="margin-top:10px"> محسوب باستخدام آخر تحاليلك: ${usedLabs.join(" | ")}</p>`
    : `<p class="meta" style="margin-top:10px"> أضف قياس الضغط أو تحاليل السكر عشان المؤشر يبقى أدق.</p>`;

  return `
    <div class="top">
      <a class="iconbtn" href="#/" aria-label="الرئيسية">${I.back}</a>
      <div><h2>رحلة الـ Glow Up الصحي</h2><div class="en">الكوتش الصحي والمتابعة اليومية</div></div>
    </div>

    ${missingHTML}

    <section class="gu-hero-card">
      <div class="gu-ring-wrap">
        <svg class="gu-ring" viewBox="0 0 150 150">
          <circle class="gu-ring-bg" cx="75" cy="75" r="62"></circle>
          <circle class="gu-ring-fill" cx="75" cy="75" r="62"
            stroke="${fb.color}"
            stroke-dasharray="${circ.toFixed(1)}"
            stroke-dashoffset="${dashOffset.toFixed(1)}"></circle>
        </svg>
        <div class="gu-ring-center">
          <span class="gu-ring-num" style="color:${fb.color}">${data.score}</span>
          <span class="gu-ring-lbl">${isSim ? "محاكاة" : fb.tier}</span>
        </div>
      </div>

      <div class="age-compare">
        <div class="age-box"><b>${data.real_age} سنة</b><span>عمرك الحقيقي</span></div>
        <div class="age-vs">مقابل</div>
        <div class="age-box"><b style="color:${fb.color}">${data.health_age} سنة</b><span>عمرك الصحي</span></div>
      </div>

      <div class="coach-box" data-tone="${fb.tone}">
        <span class="coach-title">${esc(fb.title)}</span>
        <p class="coach-msg">${esc(fb.msg)}</p>
      </div>
      ${labsNote}
    </section>

    <section class="panel">
      <h3>خطة متابعتك اليومية</h3>
      <div class="prog-head">
        <span>إنجازك النهاردة: <b>${doneCount} من ${totalRems}</b></span>
        <span>${pctDone}%</span>
      </div>
      <div class="prog-track"><div class="prog-fill" style="width:${pctDone}%"></div></div>
      ${remsHTML}
    </section>

    <section class="panel">
      <h3>إشعارات التذكير الذكية </h3>
      <p class="hint">فعّل الإشعارات عشان نفكرك بقياس الضغط والسكر والمشي اليومي.</p>
      <div class="notif-row">
        <button class="btn small${notifOn ? " ghost" : ""}" data-act="toggle-notif" type="button">
          ${notifOn ? "إيقاف الإشعارات " : "تفعيل الإشعارات "}
        </button>
        <button class="btn ghost small" data-act="test-notif-move" type="button">جرّب إشعار الرياضة </button>
        <button class="btn ghost small" data-act="test-notif-bp" type="button">جرّب إشعار الضغط </button>
      </div>
    </section>

    <section class="panel">
      <h3>محاكي الـ Glow Up (جرّب لو حسّنت عاداتك)</h3>
      <p class="hint">حرّك الاختيارات وشوف مؤشر صحتك وعمرك الصحي هيتغيروا إزاي:</p>
      <div class="slider-row">
        <div class="slider-head"><span>الوزن المستهدف</span><b id="sim_w_lbl">${sim.weight_kg} كجم</b></div>
        <input type="range" id="sim_weight" min="45" max="160" step="1" value="${sim.weight_kg}" oninput="document.getElementById('sim_w_lbl').textContent=this.value+' كجم'">
      </div>
      <div class="field">
        <label for="sim_active">النشاط البدني (150 دقيقة أسبوعياً)</label>
        <select id="sim_active">
          <option value="1"${sim.active === 1 ? " selected" : ""}>نعم، منتظم في الرياضة</option>
          <option value="0"${sim.active === 0 ? " selected" : ""}>لا، نشاط قليل</option>
        </select>
      </div>
      <div class="field">
        <label for="sim_smoke">حالة التدخين</label>
        <select id="sim_smoke">
          <option value="Never"${sim.smoking === "Never" ? " selected" : ""}>غير مدخن</option>
          <option value="Former"${sim.smoking === "Former" ? " selected" : ""}>مُقلع عن التدخين</option>
          <option value="Current"${sim.smoking === "Current" ? " selected" : ""}>مدخن حالياً</option>
        </select>
      </div>
      <button class="btn small" data-act="run-sim" type="button">احسب تأثير التغيير</button>
      ${isSim ? `<button class="btn ghost small" data-act="reset-sim" type="button">رجّع بياناتي الأصلية</button>` : ""}
    </section>

    ${histHTML}
    <p class="note">${DISCLAIMER}</p>`;
}

/* ================= التوجيه والعرض ================= */
let lastHash = null;

function show(html, opts = {}) {
  app.innerHTML = html;
  if (!opts.keepScroll) {
    window.scrollTo(0, 0);
    app.focus({ preventScroll: true });
  }
  requestAnimationFrame(() => requestAnimationFrame(() => {
    app.querySelectorAll(".dot").forEach(dot => { dot.style.insetInlineStart = dot.dataset.pos + "%"; });
  }));
}

function go(h) {
  if (window.location.hash === h) route(); else window.location.hash = h;
}

function route(opts = {}) {
  const user = load(KEYS.user, null);
  if (!user) return show(`<div class="loading" role="status">بنجهز ملفك الصحي...</div>`, opts);

  const h = window.location.hash || "#/";
  lastHash = h;
  let m;
  if (h === "#/") return show(homeView(), opts);
  if (h === "#/glowup") { openGlowUp(); return; }
  if ((m = h.match(/^#\/d\/(\w+)$/)) && DISEASES[m[1]]) return show(diseaseView(m[1]), opts);
  if (h === "#/w") return wiz ? show(wizardView(), opts) : go("#/");
  if ((m = h.match(/^#\/r\/(\w+)$/)) && DISEASES[m[1]]) return show(resultView(m[1]), opts);
  if ((m = h.match(/^#\/check\/(bp|glucose)$/))) return show(checkView(m[1]), opts);
  if ((m = h.match(/^#\/guide\/(bp|glucose)$/))) return show(guideView(m[1]), opts);
  return show(homeView(), opts);
}

/* ================= الأحداث ================= */
app.addEventListener("click", (e) => {
  const el = e.target.closest("[data-act]");
  if (!el) return;
  const d = el.dataset;
  switch (d.act) {
    case "mode":
      if (d.mode === "home") go(`#/check/${DISEASES[d.disease].check}`);
      else startDisease(d.disease, d.mode);
      break;
    case "start": startDisease(d.disease, d.mode); break;
    case "wiz-back": wizBack(); break;
    case "wiz-skip": wizSkip(); break;
    case "edit-profile": startProfileEdit(); break;
    case "check-start": checkStart(d.kind); break;
    case "check-extend": checkExtend(d.kind); break;
    case "check-reset": checkReset(d.kind); break;
    case "check-calc": checkCalc(d.kind); break;
    case "del-reading": delReading(d.kind, d.id); break;
    case "bp-to-heart": startDisease("heart", "tests", { ap_hi: Number(d.sys), ap_lo: Number(d.dia) }); break;
    case "toggle-rem": {
      const done = load(KEYS.remDone, {});
      const today = todayStr();
      if (done[d.id] === today) delete done[d.id]; else done[d.id] = today;
      persist(KEYS.remDone, done);
      syncUserToServer();
      show(renderGlowUp(), { keepScroll: true });
      break;
    }
    case "run-sim": {
      const w = Number(document.getElementById("sim_weight").value);
      const act = Number(document.getElementById("sim_active").value);
      const smk = document.getElementById("sim_smoke").value;
      openGlowUp({ weight_kg: w, active: act, smoking: smk });
      break;
    }
    case "reset-sim":
      openGlowUp(null);
      break;
      case "toggle-notif":
      toggleNotifications();
      break;
    case "test-notif-move":
      sendAppNotification("يلا قوم اتحرك! ", "امشي 15 دقيقة دلوقتي عشان تزوّد مؤشر الـ Glow Up وتصغّر عمرك الصحي.");
      break;
    case "test-notif-bp":
      sendAppNotification("تذكير قياس الضغط والسكر ", "بقالك فترة مسجلتش قراءة جديدة — افتح Glow Up واطمّن على صحتك دلوقتي.");
      break;
    case "guide-back":
      if (window.history.length > 1) window.history.back(); else go("#/");
      break;
  }
});

app.addEventListener("submit", (e) => {
  const form = e.target.closest("form[data-form]");
  if (!form) return;
  e.preventDefault();
  if (form.dataset.form === "wiz") wizNext(form);
  else if (form.dataset.form === "reading") addReading(form);
});

app.addEventListener("change", (e) => {
  const form = e.target.closest('form[data-form="wiz"]');
  if (form) syncConditional(form);
});

window.addEventListener("hashchange", () => route());

// Boot: the server copy wins (another device may have newer data); the cache only fills a network gap.
async function boot() {
  route();
  try {
    const res = await fetch(BASE + "/api/state", { headers: { "Accept": "application/json" } });
    if (res.status === 401) { location.href = "/login?next=" + encodeURIComponent(location.pathname); return; }
    const u = await res.json();
    if (!res.ok) throw new Error(u.error || res.status);
    persist(KEYS.user, { full_name: u.full_name });
    persist(KEYS.profile, u.profile);
    persist(KEYS.results, u.results || {});
    persist(KEYS.home, u.home || {});
    persist(KEYS.guHistory, u.history || []);
    persist(KEYS.remDone, u.rem_done || {});
    if (!u.profile) { startProfileEdit(true); return; }
  } catch (e) {
    if (!load(KEYS.user, null)) { show(`<p class="err">مقدرناش نوصل للسيرفر. اتأكد إن GlowUp شغّال وحدّث الصفحة.</p>`); return; }
    toast("بنعرض آخر نسخة محفوظة على الجهاز.");
  }
  route();
}
boot();
startNotifLoop();