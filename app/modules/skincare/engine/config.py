"""
Central, documented configuration for GLOWUP.

Everything here is a *design decision*, not something learned from data.
The dataset has NO explicit "suitable for dry / sensitive / combination skin"
columns, so the mapping below is a transparent rule set built on the only
signals that do exist: 17 source tags + 9 ingredient groups.
"""

# ----------------------------------------------------------------------------
# Tag polarity.  Only tags whose meaning is unambiguous are used for scoring.
# ----------------------------------------------------------------------------
TAG_LABELS = {
    "tag_acne_fighting": "Acne Fighting",
    "tag_acne_trigger": "Acne Trigger",
    "tag_anti-aging": "Anti-Aging",
    "tag_brightening": "Brightening",
    "tag_dark_spots": "Dark Spots",
    "tag_drying": "Drying",
    "tag_eczema": "Eczema",
    "tag_good_for_oily_skin": "Good For Oily Skin",
    "tag_hydrating": "Hydrating",
    "tag_irritating": "Irritating",
    "tag_may_worsen_oily_skin": "May Worsen Oily Skin",
    "tag_redness_reducing": "Redness Reducing",
    "tag_reduces_irritation": "Reduces Irritation",
    "tag_reduces_large_pores": "Reduces Large Pores",
    "tag_rosacea": "Rosacea",
    "tag_scar_healing": "Scar Healing",
    "tag_skin_texture": "Skin Texture",
}

# Polarity of `tag_eczema` / `tag_rosacea` is NOT documented in the dataset.
# They correlate positively with Irritating/Drying and negatively with
# Reduces Irritation, which suggests "may trigger", but sunscreens carry them
# at 52-61 %, so this cannot be confirmed.  => NOT used in scoring/filtering.
UNVERIFIED_POLARITY_TAGS = ["tag_eczema", "tag_rosacea"]

# ----------------------------------------------------------------------------
# Ingredient groups (columns produced in the notebook).
# ----------------------------------------------------------------------------
GROUP_COL = {
    "Hydration": "ingredient_hydration",
    "Brightening": "ingredient_brightening",
    "Acne Care": "ingredient_acne_care",
    "Exfoliation": "ingredient_exfoliation",
    "Soothing": "ingredient_soothing",
    "Anti-Aging": "ingredient_anti_aging",
    "Skin Barrier Support": "ingredient_skin_barrier_support",
    "Antioxidants": "ingredient_antioxidants",
    "Oils & Emollients": "ingredient_oils_and_emollients",
    "Sun Protection": "ingredient_sun_protection",
}

# ----------------------------------------------------------------------------
# Skin concerns -> evidence in the data.
#   pos_tags / neg_tags : {tag column: weight}
#   groups              : {ingredient group: weight}  (weaker than tags)
#   evidence            : how well the DATA supports this concern
# ----------------------------------------------------------------------------
CONCERN_RULES = {
    "Acne": dict(
        pos_tags={"tag_acne_fighting": 1.0},
        neg_tags={"tag_acne_trigger": 1.0},
        groups={"Acne Care": 0.5},
        evidence="Strong (dedicated positive + negative tag, actives detected)",
    ),
    "Acne Scars": dict(
        pos_tags={"tag_scar_healing": 1.0, "tag_skin_texture": 0.5},
        neg_tags={},
        groups={},
        evidence="Moderate (one dedicated tag, no active group)",
    ),
    "Blackheads": dict(
        pos_tags={"tag_reduces_large_pores": 1.0, "tag_skin_texture": 0.5, "tag_acne_fighting": 0.25},
        neg_tags={},
        groups={"Exfoliation": 0.25},
        # per-ingredient (act_*) weights; negative = avoid
        actives={"salicylic_acid": 1.0, "betaine_salicylate": 0.5, "glycolic_acid": 0.5, "retinol": 0.5,
                 "niacinamide": 0.5, "clay_charcoal": 0.5, "pore_clogging_risk": -0.5},
        evidence="Moderate (no dedicated tag: uses 'Reduces Large Pores' + salicylic acid / AHA / retinoid / clay in the ingredients)",
    ),
    "Whiteheads": dict(
        pos_tags={"tag_acne_fighting": 0.5, "tag_skin_texture": 0.5},
        neg_tags={"tag_acne_trigger": 0.5},
        groups={},
        actives={"salicylic_acid": 1.0, "azelaic_acid": 0.75, "retinol": 0.5, "lactic_acid": 0.5, "glycolic_acid": 0.5,
                 "benzoyl_peroxide": 0.25, "pore_clogging_risk": -0.75},
        evidence="Weak-moderate (no dedicated tag: relies on acne tags + comedone-fighting ingredients; pore-clogging ingredients are penalised)",
    ),
    "Dark Spots / Hyperpigmentation": dict(
        pos_tags={"tag_dark_spots": 1.0, "tag_brightening": 0.5},
        neg_tags={},
        groups={"Brightening": 0.5},
        evidence="Strong (dedicated tag + brightening actives)",
    ),
    "Large Pores": dict(
        pos_tags={"tag_reduces_large_pores": 1.0},
        neg_tags={},
        groups={},
        evidence="Moderate (single tag)",
    ),
    "Uneven Skin Tone": dict(
        pos_tags={"tag_brightening": 1.0, "tag_dark_spots": 0.5, "tag_skin_texture": 0.5},
        neg_tags={},
        groups={"Brightening": 0.5},
        evidence="Weak (no dedicated tag; 'Brightening' is on 67 % of products)",
    ),
    "Dryness / Dehydration": dict(
        pos_tags={"tag_hydrating": 1.0},
        neg_tags={"tag_drying": 1.0},
        groups={"Hydration": 0.25, "Skin Barrier Support": 0.5, "Oils & Emollients": 0.25},
        evidence="Weak (only 14 % of products carry 'Hydrating'; glycerin is in 75 %)",
    ),
    "Redness": dict(
        pos_tags={"tag_redness_reducing": 1.0, "tag_reduces_irritation": 0.5},
        neg_tags={"tag_irritating": 0.5},
        groups={"Soothing": 0.5},
        evidence="Moderate (dedicated tag + soothing actives; tags often contradict)",
    ),
    "Fine Lines / Wrinkles": dict(
        pos_tags={"tag_anti-aging": 1.0},
        neg_tags={},
        groups={"Anti-Aging": 0.5},
        evidence="Moderate (tag on 53 % of products; retinoids detected in few)",
    ),
    "Dullness": dict(
        pos_tags={"tag_brightening": 1.0, "tag_skin_texture": 0.5},
        neg_tags={},
        groups={"Exfoliation": 0.5, "Brightening": 0.25},
        evidence="Weak (no dedicated tag)",
    ),
}

# ----------------------------------------------------------------------------
# Skin type / sensitivity.  There is NO dry / combination / normal / sensitive
# tag in the dataset.  Only Oily has a dedicated pair of tags.
# `flag_if` = hard flag when the negative tag is present AND the offsetting
# positive tag is absent (mixed signals are NOT flagged).
# ----------------------------------------------------------------------------
SKIN_TYPE_RULES = {
    "Oily": dict(
        pos_tags={"tag_good_for_oily_skin": 0.5}, neg_tags={"tag_may_worsen_oily_skin": 0.75},
        groups={}, flag_if=("tag_may_worsen_oily_skin", "tag_good_for_oily_skin"),
        evidence="Direct (dedicated tags)",
    ),
    "Dry": dict(
        pos_tags={"tag_hydrating": 0.5}, neg_tags={"tag_drying": 0.75},
        groups={"Oils & Emollients": 0.25, "Skin Barrier Support": 0.25},
        flag_if=("tag_drying", "tag_hydrating"),
        evidence="Indirect (inferred from Drying/Hydrating tags - no dry-skin tag exists)",
    ),
    "Combination": dict(
        pos_tags={}, neg_tags={"tag_drying": 0.25, "tag_may_worsen_oily_skin": 0.25},
        groups={}, flag_if=None,
        evidence="Indirect (mild penalties only - no combination-skin tag exists)",
    ),
    "Normal": dict(
        pos_tags={}, neg_tags={}, groups={}, flag_if=None,
        evidence="No constraint (no normal-skin tag exists)",
    ),
}
SENSITIVE_RULE = dict(
    pos_tags={"tag_reduces_irritation": 0.75}, neg_tags={"tag_irritating": 1.0},
    groups={"Soothing": 0.25}, flag_if=("tag_irritating", "tag_reduces_irritation"),
    evidence="Indirect (Irritating / Reduces Irritation tags only - no 'sensitive-safe' tag)",
)
# A product that matches a concern's negative tag with no offsetting positive
# tag is flagged too (e.g. Acne Trigger without Acne Fighting).
CONCERN_FLAGS = {
    "Acne": ("tag_acne_trigger", "tag_acne_fighting"),
    "Dryness / Dehydration": ("tag_drying", "tag_hydrating"),
}

# Only these 12 product categories are recommendable (Unknown is not).
RECOMMENDABLE_CATEGORIES = [
    "Cleanser", "Toner", "Essence", "Serum", "Treatment", "Exfoliator",
    "Moisturizer", "Sunscreen", "Mask", "Eye Care", "Lip Care", "Makeup Remover",
]

# ----------------------------------------------------------------------------
# Data-quality decisions made in Phase 1.
# ----------------------------------------------------------------------------
# Only corrections that are certain: the Unknown row is byte-identical to its
# sibling "Serum" row apart from the missing `type`.
CATEGORY_OVERRIDES = {
    ("Standard Skin and Beauty", "Niacinamide Serum"): "Serum",
}
# Same brand+name but conflicting category and no certain answer -> excluded
# from recommendations until reviewed by a human. Rows are NOT deleted.
CATEGORY_REVIEW = [
    ("Babor", "Phyto Moss Cream"),
    ("Benton", "Goodbye Redness Centella Gel"),
    ("CeraVe", "Ultra-Light Moisturizing Lotion SPF 30"),
    ("Revolution Beauty", "Multi Acid Peeling Solution"),
    ("The Plant Base", "Waterfall Moist Balanced Hyaluronic Acid 100"),
]

DISCLAIMER = (
    "Suggestions are based on tags and ingredient groups supplied by the product "
    "source. They are not a diagnosis or medical advice and do not prove a product "
    "works or is safe for you. Missing tags mean 'not specified', not 'unsuitable'. "
    "See a dermatologist for persistent skin problems."
)
