"""
Build the GLOWUP dataset (glowup_clean.csv) from the three source files.

    python tools/build_dataset.py

Sources (data_sources/):
  skinsort_clean.csv                       14175 real products (real ingredient lists + source tags)
  egyptian_skincare_products_505.csv       your Egyptian market sheet (Arabic columns)
  glow_up_skincare_master_dataset_v2.csv   the Gemini-compiled master: its extra Egyptian rows and its extra non-Egyptian rows
                                           (not in skinsort) are added as ESTIMATES (ingredients_verified = 0);
                                           its own tiers / generated ingredient lists are NOT trusted

What this script does
  1. cleans names/brands/countries and removes duplicates
  2. Egyptian products: category, type, tags and actives are INFERRED by transparent rules (ESTIMATES)
  3. one-hot (0/1) columns for ~60 active ingredients  ->  act_*          (from real ingredient lists)
  4. detected_ingredients (group -> actives) rebuilt from the same vocabulary
  5. skin-type multi-hot columns                         ->  skin_*
  6. budget tier (Low / Medium / High) + brand_class, by BRAND POSITIONING  (there are no real prices)
  7. ingredients_verified = 1 only when a real ingredient list exists
Every Egyptian row has data_source = "egypt_market" and ingredients_verified = 0.
"""
import os
import re

import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(ROOT, "data_sources")
SKINSORT = os.path.join(SRC, "skinsort_clean.csv")
EGYPT = os.path.join(SRC, "egyptian_skincare_products_505.csv")
MASTER = os.path.join(SRC, "glow_up_skincare_master_dataset_v2.csv")
OUT = os.path.join(ROOT, "glowup_clean.csv")

# =============================================================================== 1. ACTIVE-INGREDIENT VOCABULARY
# key -> (group or None, regex searched in the lower-cased ingredient list / product name)
ACTIVES = {
    # Hydration
    "glycerin": ("Hydration", r"\bglycerin\b"),
    "hyaluronic_acid": ("Hydration", r"hyaluron"),
    "urea": ("Hydration", r"\burea\b"),
    "betaine": ("Hydration", r"\bbetaine\b(?! salicylate)"),
    "trehalose": ("Hydration", r"\btrehalose\b"),
    "sorbitol": ("Hydration", r"\bsorbitol\b"),
    # Exfoliation
    "glycolic_acid": ("Exfoliation", r"glycolic"),
    "lactic_acid": ("Exfoliation", r"\blactic acid"),
    "mandelic_acid": ("Exfoliation", r"mandelic"),
    "malic_acid": ("Exfoliation", r"\bmalic acid"),
    "pha_gluconolactone": ("Exfoliation", r"gluconolactone|lactobionic"),
    # Brightening
    "niacinamide": ("Brightening", r"niacinamide"),
    "vitamin_c": ("Brightening", r"ascorbic acid|ascorbyl|ascorbate|vitamin ?c\b"),
    "alpha_arbutin": ("Brightening", r"arbutin"),
    "kojic_acid": ("Brightening", r"kojic"),
    "tranexamic_acid": ("Brightening", r"tranexamic"),
    "licorice": ("Brightening", r"glycyrrhiz|licorice"),
    # Acne care
    "salicylic_acid": ("Acne Care", r"salicylic acid|\bbha\b"),
    "betaine_salicylate": ("Acne Care", r"betaine salicylate"),
    "azelaic_acid": ("Acne Care", r"azelaic"),
    "benzoyl_peroxide": ("Acne Care", r"benzoyl peroxide"),
    "sulfur": ("Acne Care", r"\bsulf?ur\b|\bsulphur\b"),
    "zinc_pca": ("Acne Care", r"zinc pca"),
    "tea_tree": ("Acne Care", r"melaleuca|tea tree"),
    "adapalene": ("Acne Care", r"adapalene"),
    # Anti-aging
    "retinol": ("Anti-Aging", r"\bretinol\b"),
    "retinal": ("Anti-Aging", r"\bretinal\b|retinaldehyde"),
    "retinyl_palmitate": ("Anti-Aging", r"retinyl"),
    "bakuchiol": ("Anti-Aging", r"bakuchiol"),
    "peptides": ("Anti-Aging", r"peptide|palmitoyl|argireline|matrixyl"),
    "collagen": ("Anti-Aging", r"collagen"),
    "adenosine": ("Anti-Aging", r"\badenosine\b"),
    # Soothing
    "panthenol": ("Soothing", r"panthenol|vitamin b5|\bb5\b"),
    "allantoin": ("Soothing", r"allantoin"),
    "bisabolol": ("Soothing", r"bisabolol"),
    "centella": ("Soothing", r"centella|madecassoside|asiaticoside|\bcica\b"),
    "aloe": ("Soothing", r"\baloe"),
    "oat": ("Soothing", r"avena sativa|oat kernel|colloidal oatmeal|\boat\b|\boats\b"),
    "chamomile": ("Soothing", r"chamomil"),
    # Skin barrier
    "ceramides": ("Skin Barrier Support", r"ceramide"),
    "cholesterol": ("Skin Barrier Support", r"cholesterol"),
    "phytosphingosine": ("Skin Barrier Support", r"phytosphingosine"),
    # Oils & emollients
    "squalane": ("Oils & Emollients", r"squalane|squalene"),
    "jojoba": ("Oils & Emollients", r"simmondsia|jojoba"),
    "shea_butter": ("Oils & Emollients", r"butyrospermum|shea butter"),
    # Antioxidants
    "vitamin_e": ("Antioxidants", r"tocopher"),
    "ubiquinone": ("Antioxidants", r"ubiquinone|coenzyme q10"),
    "green_tea": ("Antioxidants", r"camellia sinensis|green tea"),
    "resveratrol": ("Antioxidants", r"resveratrol"),
    "ferulic_acid": ("Antioxidants", r"ferulic"),
    # Sun protection
    "zinc_oxide": ("Sun Protection", r"zinc oxide"),
    "titanium_dioxide": ("Sun Protection", r"titanium dioxide"),
    "chemical_uv_filters": ("Sun Protection", r"avobenzone|octocrylene|homosalate|octisalate|oxybenzone|methoxycinnamate|octinoxate|"
                                              r"tinosorb|bemotrizinol|bis-ethylhexyloxyphenol|uvinul|diethylamino hydroxybenzoyl|"
                                              r"ensulizole|ecamsule|ethylhexyl triazone|drometrizole"),
    # no group: used only by rules / warnings
    "fragrance": (None, r"fragrance|parfum"),
    "fragrance_allergens": (None, r"limonene|linalool|citronellol|geraniol|eugenol|citral|coumarin|benzyl salicylate|"
                                  r"hexyl cinnamal|hydroxycitronellal|farnesol|cinnamal"),
    "alcohol_denat": (None, r"alcohol denat|sd alcohol|denatured alcohol|\bethanol\b"),
    "pore_clogging_risk": (None, r"cocos nucifera|coconut oil|isopropyl myristate|isopropyl palmitate|myristyl myristate|"
                                 r"theobroma cacao|cocoa butter|triticum vulgare germ oil|wheat germ oil|lanolin"),
    "clay_charcoal": (None, r"kaolin|bentonite|\bclay\b|montmorillonite|charcoal|activated carbon"),
}
ACT_RX = {k: re.compile(rx, re.I) for k, (_, rx) in ACTIVES.items()}
ACT_COLS = ["act_" + k for k in ACTIVES]
GROUP_ORDER = ["Hydration", "Brightening", "Acne Care", "Exfoliation", "Soothing", "Anti-Aging",
               "Skin Barrier Support", "Antioxidants", "Oils & Emollients", "Sun Protection"]


def find_actives(text):
    return [k for k, rx in ACT_RX.items() if rx.search(text or "")]


def detected_dict(keys):
    d = {}
    for k in keys:
        g = ACTIVES[k][0]
        if g:
            d.setdefault(g, []).append(k.replace("_", " "))
    return {g: d[g] for g in GROUP_ORDER if g in d}


# =============================================================================== 2. BRAND -> BUDGET TIER
# Rubric (typical price of ONE product): Low < ~15 USD / mass-market, drugstore, local, budget K-beauty
#                                        Medium ~ 15-45 USD / pharmacy-derm, premium K-beauty, mid-prestige
#                                        High   > ~45 USD or luxury / prestige / clinical-luxury positioning
# This is an ESTIMATE from brand positioning, NOT real prices.  Unlisted brands default to Medium (basis = "default").
def _s(txt):
    return {x.strip().lower() for x in txt.split("|") if x.strip()}


HIGH = _s("""Biologique Recherche|Shiseido|Eminence Organics|Dermalogica|SkinCeuticals|Murad|Estée Lauder|Lancôme|Clarins|La Mer|Tatcha|Dior|Chanel|
La Prairie|Drunk Elephant|Sulwhasoo|Elemis|Dr. Dennis Gross Skincare|Obagi|Babor|Sunday Riley|StriVectin|Dr. Barbara Sturm|Perricone MD|AMOREPACIFIC|
Sk-II|Fresh|Kate Somerville|ZO Skin Health|GLAMGLOW|Allies of Skin|Charlotte Tilbury|SkinBetter Science|PCA Skin|Rodan + Fields|Filorga|Nuface|Rodial|
Aesop|SkinMedica|Alastin|Algenist|skyn ICELAND|Goldfaden MD|Then I Met You|Colorescience|Beautycounter|Grown Alchemist|HoliFrog|Aveda|Guerlain|Sisley|
Helena Rubinstein|Natura Bissé|Augustinus Bader|Clé de Peau Beauté|Omorovicza|Chantecaille|111Skin|Tata Harper|Eve Lom|Erno Laszlo|Jurlique|Whoo|
The History of Whoo|Rationale""")
MEDIUM = _s("""La Roche-Posay|Avène|Vichy|Bioderma|Eucerin|SVR|Uriage|ISDIN|Sesderma|Paula's Choice|The Body Shop|Clinique|Kiehl's|Laneige|Neogen|Peter Thomas Roth|
LUSH|Origins|Dr. Jart+|Dr.Ceuracle|Derma E|boscia|First Aid Beauty|Tula Skincare|KORRES|Supergoop!|ma:nyo|Caudalie|Versed|REN Clean Skincare|Honest Beauty|
Farmacy|Juice Beauty|Philosophy|Olehenriksen|Medik8|EltaMD, Inc|Pixi Beauty|Dear, Klairs|Bliss|Mario Badescu|Elizabeth Arden|Mary Kay|Weleda|L'Occitane|Nuxe|
Apivita Natural Cosmetics|BIOTHERM|Jack Black|Fenty Beauty|Glossier|Summer Fridays|Youth To The People|Kylie Skin|Belif|MediCube|IT Cosmetics|Tarte|Sallve|Niod|
Alpha-H|Iope|Celimax|DHC|Dr.G|Haruharu Wonder|Goodal|Proactiv|Whamisa|Aromatica|Lumene|Sukin|Andalou Naturals|Truly|Sun Bum|Beauty Pie|I'm from|RoC|
Ultrasun|Renee Rouleau Skin Care|Biossance|Herbivore|Cocokind|Abib|Glow Recipe|Typology|Peach & Lily|Anua|Beauty of Joseon|SKIN1004|Torriden|Numbuzin|Round Lab|
Mixsoon|Some By Mi|innisfree|COSRX|PURITO|Pyunkang Yul|Naturium|Dr. Brandt Skincare|Institut Esthederm|Heliocare|Galderma|Dermatica|Dermocracy|Cosmedix|Exuviance|
Skin Inc|Dermaceutic Laboratoire|Dr. Jetske Ultee""")
LOW = _s("""Neutrogena|Missha|The Saem|TONYMOLY|Garnier|Pacifica|Mizon|Nivea|L'Oreal|Cetaphil|Olay|ishonest|A'Pieu|CeraVe|The Face Shop|Victoria Beauty|
Revolution Beauty|No7|The Creme Shop|e.l.f. cosmetics|Burt's Bees|The Ordinary|Aveeno|The INKEY List|Benton|Hada Labo|Balea|Etude House|Etude|Holika Holika|Simple Skincare|
Doa Kozmetik|Mediheal|Sephora Collection|Skinfood|Nature Republic|Biore|Coxir|heimish|Rohto Mentholatum|Kose Cosmeport|Farm Stay|Tia’m|Cos De BAHA|Mary & May|VZK|
Village 11 Factory|Good Molecules|Peach Slices|Boots|Eva Naturals|Idealove|Yves Rocher|Frudia|Secret Key|JUMISO|Plum Goodness|Hanskin|May Coop|Clean & Clear|
Thank You Farmer|Ziaja|Minimalist|Hero Cosmetics|Yes To|iUNIK|It's Skin|bondi sands|Elizavecca|Beplain|The Skin House|Shea Moisture|Himalaya|G9 Skin|Beauty Bay|
HEMA|Nacific|Dot & Key Skincare|Simple Organic|Skintific|PUCA – PURE & CARE|SCINIC|Botanics|Banila Co|Vaseline|Catrice|By WishTrend|Ottie|Provence Beauty|Somethinc|
Skin Gym|St. Ives|Thayers|AHC Beauty|Pond's|Ulta|APRILSKIN|Starface|Soap & Glory|Vanicream|mCaffeine|BYOMA|Avoskin|BRTC|Muji|Palmer's|Freeman|QV|Petitfee & Koelf|
ILLIYOON|Trader Joe's|Clearasil|Differin|Superdrug|HYGGEE|Hawaiian Tropic|up&up|SNP|ISANA|Sweet Chef|Marcelle|Dr. PAWPAW|SebaMed|Dermacol|Luv it!|Tree Hut|
Physician's Formula|Skin79|Essence|Mixa|LEADERS|VT Cosmetics|Dove|Rael|One Thing|Esfolio|Bubble|Bring Green|Hylamide|Indeed Labs|REVOX B77|Fourth Ray Beauty|Q + A|
Advanced Clinicals""")
PHARMACY = _s("""La Roche-Posay|Avène|Vichy|Bioderma|Eucerin|CeraVe|Cetaphil|SVR|Uriage|ISDIN|Sesderma|EltaMD, Inc|Galderma|Institut Esthederm|Heliocare|Sebamed|
Nuxe|Aveeno|Glytone|Dermatica|Dermocracy|Dr. Brandt Skincare""")
EGYPT_MEDIUM_RX = re.compile(r"^derm|laborator|clinic|aesthetic|telofill|kolagra|helmaderm", re.I)


def classify_brand(brand, country):
    """-> (budget_tier, brand_class, basis)"""
    b = " ".join(str(brand).lower().split())
    if country == "Egypt":
        return ("Medium" if EGYPT_MEDIUM_RX.search(b) else "Low"), "local_egyptian", "egypt_rule"
    if b in HIGH:
        tier, basis = "High", "brand_list"
    elif b in MEDIUM:
        tier, basis = "Medium", "brand_list"
    elif b in LOW:
        tier, basis = "Low", "brand_list"
    else:
        tier, basis = "Medium", "default"
    if tier == "High":
        cls = "luxury"
    elif b in PHARMACY:
        cls = "pharmacy_derm"
    elif country == "South Korea":
        cls = "k_beauty"
    elif tier == "Low":
        cls = "mass_market"
    else:
        cls = "mid_range"
    return tier, cls, basis


# =============================================================================== 3. EGYPTIAN ROWS (rules)
TYPE_FOR_CAT = {"Cleanser": "Face Cleanser", "Sunscreen": "Sunscreen", "Serum": "Serum", "Toner": "Toner",
                "Makeup Remover": "Makeup Remover", "Treatment": "Facial Treatment", "Exfoliator": "Exfoliator",
                "Lip Care": "Lip Moisturizer", "Mask": "Wet Mask"}
R = lambda p: re.compile(p, re.I)
BODY = R(r"\bbody\b|\bhand\b|\bfoot\b|جسم|يدين")
AFTER_SUN = R(r"after-?sun|بعد الشمس|سبراي مهدئ")
MICELLAR = R(r"micellar|ميسيلار|مزيل مكياج|makeup remover")
TREAT_NAME = R(r"whiten|lighten|pigment|\bspot\b|anti-acne|acne gel|blemish|corrector|azelaic|suspension")
TREAT_NOTES = R(r"علاج|للحبوب|تفتيح|تصبغات|مصحح")
EYE_MASK = R(r"patch|mask")
SCRUB_PEEL = R(r"scrub|peel|glyco|\baha\b|exfoli|سكراب|مقشر|تقشير")
MASKISH = R(r"mask|clay|ماسك|طمي")


def category_and_type(cat_en, name, notes):
    t = f"{name} {notes}"
    if cat_en == "Cleanser":
        return ("Makeup Remover", "Makeup Remover") if MICELLAR.search(t) else ("Cleanser", "Face Cleanser")
    if cat_en == "Sun Care":
        if AFTER_SUN.search(t) and not re.search(r"spf", name, re.I):
            return "Unknown", ""
        return "Sunscreen", "Sunscreen"
    if cat_en == "Moisturizer & Treatment":
        if BODY.search(t):
            return "Unknown", ""
        treat = bool(TREAT_NAME.search(name) or TREAT_NOTES.search(notes))
        if "مرطب" in notes and "علاج" not in notes:
            treat = False
        if treat:
            return "Treatment", "Facial Treatment"
        typ = "Night Moisturizer" if re.search(r"night|ليلي", t, re.I) else \
              "Day Moisturizer" if re.search(r"\bday\b|نهاري", t, re.I) else "General Moisturizer"
        return "Moisturizer", typ
    if cat_en == "Serum":
        return "Serum", "Serum"
    if cat_en == "Eye Care":
        return "Eye Care", "Eye Mask" if EYE_MASK.search(name) else "Eye Moisturizer"
    if cat_en == "Exfoliator & Mask":
        if SCRUB_PEEL.search(t):
            return "Exfoliator", "Exfoliator"
        return ("Mask", "Wet Mask") if MASKISH.search(t) else ("Exfoliator", "Exfoliator")
    if cat_en == "Toner & Mist":
        return "Toner", "Toner"
    if cat_en == "Lip Care":
        return "Lip Care", "Lip Moisturizer"
    if cat_en == "Skincare":
        return "Treatment", "Facial Treatment"
    return "Unknown", ""


def pseudo_cat_en(name, master_cat):
    """For Egyptian rows that exist only in the master file (no Arabic category): decide from the NAME first."""
    n = name
    if MICELLAR.search(n) or re.search(r"cleans|wash|foam|face scrub wash", n, re.I) and not re.search(r"scrub", n, re.I):
        return "Cleanser"
    if re.search(r"\bspf\b|sunscreen|sunblock|sun cream|sun block", n, re.I):
        return "Sun Care"
    if re.search(r"after-?sun", n, re.I):
        return "Sun Care"
    if re.search(r"serum|ampoule|drops", n, re.I):
        return "Serum"
    if re.search(r"\d\s*%", n) and not re.search(r"cream|moistur|lotion|gel|spf|sun|cleans|wash|mask|toner|exfoli|peel|suspension", n, re.I):
        return "Serum"                                    # "Hyaluronic Acid 2% + B5" style actives are serums
    if re.search(r"\beye\b", n, re.I):
        return "Eye Care"
    if re.search(r"\blip\b", n, re.I):
        return "Lip Care"
    if re.search(r"toner|mist|rose ?water", n, re.I):
        return "Toner & Mist"
    if re.search(r"scrub|peel|exfoli|mask|clay", n, re.I):
        return "Exfoliator & Mask"
    return {"Cleanser": "Cleanser", "Serum": "Serum", "Sunscreen": "Sun Care", "Toner": "Toner & Mist",
            "Eye Care": "Eye Care", "Lip Care": "Lip Care", "Mask": "Exfoliator & Mask",
            "Exfoliator": "Exfoliator & Mask"}.get(master_cat, "Moisturizer & Treatment")


KEYWORD_TAGS = {
    "tag_acne_fighting": r"acne|blemish|salicylic|\bbha\b|\bclear|anti-acne|tea tree|sebum|benzoyl|azelaic|spot control|حبوب|شباب",
    "tag_anti-aging": r"collagen|peptide|retinol|retinal|wrinkle|anti-?aging|ageal|firming|lifting|telofill|bakuchiol|تجاعيد|كولاجين",
    "tag_brightening": r"whiten|lighten|bright|glow|vitamin ?c|vit c|niacinamide|kojic|arbutin|licorice|tranexamic|pigment|dark spot|"
                       r"luminous|radian|ascorb|acti-white|b-white|melatex|melatime|تفتيح|نضارة|تصبغ",
    "tag_dark_spots": r"pigment|melasma|dark spot|kojic|arbutin|tranexamic|corrector|whiten|lighten|melatex|تصبغ|تفتيح|مصحح بقع",
    "tag_drying": r"salicylic|\bbha\b|\baha\b|glycolic|glyco|benzoyl|sulfur|clay|charcoal|peel|scrub|sebum|oil-control|mattif|matte|طمي|فحم|سكراب|تقشير|مقشر",
    "tag_hydrating": r"hydr|moistur|hyaluron|ceramide|squalane|urea|barrier|nourish|repair|aloe|panthenol|\bb5\b|ترطيب|مرطب|ترميم",
    "tag_irritating": r"retinol|retinal|glycolic|glyco|\baha\b|peel|scrub|benzoyl|مقشر|تقشير|سكراب",
    "tag_redness_reducing": r"redness|cica|centella|calm|soothing|rosacea|chamomile|azulene|احمرار|مهدئ",
    "tag_reduces_irritation": r"cica|centella|calm|soothing|sensitive|panthenol|\bb5\b|allantoin|bisabolol|aloe|oat|chamomile|ceramide|barrier|لطيف|مهدئ|حساس",
    "tag_reduces_large_pores": r"pore|niacinamide|salicylic|\bbha\b|sebum|blackhead|مسام|الرؤوس السوداء",
    "tag_scar_healing": r"scar|cica|centella|onion|ندب|آثار",
    "tag_skin_texture": r"peel|exfoliat|\baha\b|glycolic|glyco|retinol|smooth|scrub|texture|resurfac|lactic|مقشر|تقشير|سكراب",
}
OIL_NAME = r"oil-control|mattif|oil-free|oil-defense|matte|sebum"
RICH_NOTES = r"غني|مكثف"
LABELS = {"tag_acne_fighting": "Acne Fighting", "tag_acne_trigger": "Acne Trigger", "tag_anti-aging": "Anti-Aging",
          "tag_brightening": "Brightening", "tag_dark_spots": "Dark Spots", "tag_drying": "Drying",
          "tag_eczema": "Eczema", "tag_good_for_oily_skin": "Good For Oily Skin", "tag_hydrating": "Hydrating",
          "tag_irritating": "Irritating", "tag_may_worsen_oily_skin": "May Worsen Oily Skin",
          "tag_redness_reducing": "Redness Reducing", "tag_reduces_irritation": "Reduces Irritation",
          "tag_reduces_large_pores": "Reduces Large Pores", "tag_rosacea": "Rosacea",
          "tag_scar_healing": "Scar Healing", "tag_skin_texture": "Skin Texture"}


def skin_flags_from_arabic(skin):
    return dict(oily="دهنية" in skin, dry="جافة" in skin, combination=bool(re.search("مختلطة|كل الأنواع", skin)),
                normal=bool(re.search("عادية|كل الأنواع", skin)), sensitive="حساس" in skin, acne_prone="حبوب" in skin)


def skin_flags_from_english(s):
    s = str(s or "")
    return dict(oily="Oily" in s, dry="Dry" in s, combination="Combination" in s, normal="Normal" in s,
                sensitive="Sensitive" in s, acne_prone="Acne" in s)


def infer_tags(name, notes, skin_text, flags, category):
    text = f"{name} {notes} {skin_text}"
    tags = dict.fromkeys(LABELS, 0)
    for tag, pat in KEYWORD_TAGS.items():
        if re.search(pat, text, re.I):
            tags[tag] = 1
    if flags["sensitive"]:
        tags["tag_reduces_irritation"] = 1
    if flags["acne_prone"] and category not in ("Eye Care", "Lip Care"):
        tags["tag_acne_fighting"] = 1
    if flags["oily"] or re.search(OIL_NAME, name, re.I):
        tags["tag_good_for_oily_skin"] = 1
    if (flags["dry"] and not flags["oily"] and not flags["combination"] and not flags["normal"]) or re.search(RICH_NOTES, notes):
        tags["tag_may_worsen_oily_skin"] = 1
    return tags


def clean_brand(b):
    return " ".join(re.split(r"\s*\(", str(b))[0].split())


def skin_label(flags):
    names = [("Oily", "oily"), ("Acne-Prone", "acne_prone"), ("Dry", "dry"), ("Sensitive", "sensitive"),
             ("Combination", "combination"), ("Normal", "normal")]
    return ", ".join(n for n, k in names if flags[k])


def egypt_row(brand, name, category, typ, skin_text, flags, notes, extra_text):
    tags = infer_tags(name, notes, skin_text, flags, category)
    keys = find_actives(f"{name} {notes} {extra_text}")
    keys = [k for k in keys if k not in ("glycerin", "fragrance", "fragrance_allergens", "alcohol_denat", "pore_clogging_risk")]
    has = int(any(tags.values()))
    return dict(brand=brand, name=name, type=typ, country="Egypt", ingredients="",
                tags=",".join(LABELS[k] for k, v in tags.items() if v) if has else None, has_tags=has, **tags,
                product_category=category, detected_ingredients=repr(detected_dict(keys)),
                data_source="egypt_market", ingredients_verified=0, suitable_skin_types=skin_label(flags),
                **{"act_" + k: int(k in keys) for k in ACTIVES},
                **{"skin_" + k: int(v) for k, v in flags.items()})


FILLER = re.compile(r"^(water|aqua|glycerin)$", re.I)


def master_extra_actives(master, brand_lower, name):
    """Gemini-generated lists are 'Water,Glycerin,<active>...'. Keep only the <active> part (estimated)."""
    r = master[(master["name"].str.lower() == name.lower())]
    if r.empty:
        return ""
    return ", ".join(t.strip() for t in str(r.iloc[0]["ingredients"]).split(",") if t.strip() and not FILLER.match(t.strip()))


def build_egypt(master):
    eg = pd.read_csv(EGYPT)
    eg.columns = ["id", "brand_raw", "name", "cat_raw", "skin", "notes"]
    eg["notes"] = eg["notes"].fillna("")
    rows, seen = [], set()
    for _, r in eg.iterrows():
        cat_en = (re.search(r"\((.*)\)", r.cat_raw) or [None, ""])[1]
        name = " ".join(r["name"].split())
        category, typ = category_and_type(cat_en, name, r.notes)
        flags = skin_flags_from_arabic(r.skin)
        rows.append(egypt_row(clean_brand(r.brand_raw), name, category, typ, r.skin, flags, r.notes,
                              master_extra_actives(master, "", name)))
        seen.add(name.lower())
    # extra Egyptian rows that exist only in the master file (the 2 E-Parkville rows are already in the real data)
    me = master[(master["country"] == "Egypt") & (master["brand"] != "E-Parkville")]
    for _, r in me.iterrows():
        name = " ".join(str(r["name"]).split())
        if name.lower() in seen:
            continue
        category, typ = category_and_type(pseudo_cat_en(name, r["product_category"]), name, "")
        flags = skin_flags_from_english(r["suitable_skin_types"])
        rows.append(egypt_row(" ".join(str(r["brand"]).split()), name, category, typ, str(r["suitable_skin_types"]),
                              flags, "", master_extra_actives(master, "", name)))
        seen.add(name.lower())
    return pd.DataFrame(rows)


# =============================================================================== 4. REAL (SKINSORT) ROWS
def build_real(master):
    d = pd.read_csv(SKINSORT)
    d["brand"] = d["brand"].astype(str).map(lambda s: " ".join(s.split()))
    d["name"] = d["name"].astype(str).map(lambda s: " ".join(s.split()))
    d["country"] = d["country"].fillna("Unknown").replace({"England": "United Kingdom"})
    d["ingredients"] = d["ingredients"].fillna("")
    keys = d["ingredients"].map(lambda s: find_actives(s.lower()))
    for k in ACTIVES:
        d["act_" + k] = keys.map(lambda ks, k=k: int(k in ks))
    d["detected_ingredients"] = keys.map(lambda ks: repr(detected_dict(ks)))
    d["ingredients_verified"] = (d["ingredients"].str.count(",") >= 4).astype(int)     # >= 5 items = a real list
    # skin types: taken from the master file (derived from the source tags there), split into 0/1 columns
    m = master.drop_duplicates(["brand", "name"]).set_index(["brand", "name"])["suitable_skin_types"]
    d["suitable_skin_types"] = [m.get((b, n), "") for b, n in zip(d["brand"], d["name"])]
    d["suitable_skin_types"] = d["suitable_skin_types"].fillna("")
    fl = d["suitable_skin_types"].map(skin_flags_from_english)
    for k in ("oily", "dry", "combination", "normal", "sensitive", "acne_prone"):
        d["skin_" + k] = fl.map(lambda f, k=k: int(f[k]))
    d["data_source"] = "skinsort"
    return d


def build_master_added(master, real):
    """Non-Egyptian products that exist only in the master file.  Their tags/ingredients come from the
    Gemini-compiled file and can't be checked, so they are kept but marked ingredients_verified = 0."""
    have = set(zip(real["brand"].str.lower(), real["name"].str.lower()))
    m = master[(master["country"] != "Egypt")].copy()
    m["brand"] = m["brand"].astype(str).map(lambda x: " ".join(x.split()))
    m["name"] = m["name"].astype(str).map(lambda x: " ".join(x.split()))
    m = m[[(b.lower(), n.lower()) not in have for b, n in zip(m["brand"], m["name"])]].drop_duplicates(["brand", "name"])
    m["ingredients"] = m["ingredients"].fillna("")
    keys = m["ingredients"].map(lambda t: find_actives(t.lower()))
    for k in ACTIVES:
        m["act_" + k] = keys.map(lambda ks, k=k: int(k in ks))
    m["detected_ingredients"] = keys.map(lambda ks: repr(detected_dict(ks)))
    m["ingredients_verified"] = 0
    m["suitable_skin_types"] = m["suitable_skin_types"].fillna("")
    fl = m["suitable_skin_types"].map(skin_flags_from_english)
    for k in ("oily", "dry", "combination", "normal", "sensitive", "acne_prone"):
        m["skin_" + k] = fl.map(lambda f, k=k: int(f[k]))
    m["data_source"] = "master_added"
    return m


# =============================================================================== 5. MAIN
if __name__ == "__main__":
    master = pd.read_csv(MASTER)
    master["name"] = master["name"].astype(str)
    real = build_real(master)
    egy = build_egypt(master)
    # the real data already has 2 Egyptian rows (E-Parkville) -> keep them (real ingredient lists)
    egy = egy[~((egy["brand"].str.lower() + "|" + egy["name"].str.lower()).isin(
        set(real["brand"].str.lower() + "|" + real["name"].str.lower())))]
    added = build_master_added(master, real)
    out = pd.concat([real, added[real.columns], egy[real.columns]], ignore_index=True)

    out = out.drop_duplicates(["brand", "name", "product_category"]).reset_index(drop=True)
    cls = [classify_brand(b, c) for b, c in zip(out["brand"], out["country"])]
    out["budget_tier"] = [c[0] for c in cls]
    out["brand_class"] = [c[1] for c in cls]
    out["budget_basis"] = [c[2] for c in cls]
    out["has_tags"] = out["tags"].notna().astype(int)
    out.to_csv(OUT, index=False)

    print(f"rows: {len(out)}  (real {len(real)} + master-added {len(added)} + Egyptian added {len(egy)})   columns: {out.shape[1]}")
    print("\nEgyptian categories:\n", egy.product_category.value_counts().to_string())
    print("\nbudget_tier:\n", out.budget_tier.value_counts().to_string())
    print("\nbrand_class:\n", out.brand_class.value_counts().to_string())
    print("\nbudget basis:\n", out.budget_basis.value_counts().to_string())
    print("\nactive coverage (share of verified rows):")
    v = out[out.ingredients_verified == 1]
    print((v[ACT_COLS].mean().round(3) * 100).sort_values(ascending=False).head(70).to_string())
