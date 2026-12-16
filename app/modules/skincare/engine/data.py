"""Load the cleaned CSV (built by tools/build_dataset.py) and rebuild `glowup_df`, `X`, `all_feature_columns`.

Nothing is deleted.  Extra audit columns are ADDED:
  product_category_original, category_review, data_completeness
"""
import ast
import pandas as pd

from .config import GROUP_COL, CATEGORY_OVERRIDES, CATEGORY_REVIEW


def load_glowup(csv_path: str):
    df = pd.read_csv(csv_path)

    # detected_ingredients was saved as the string form of a dict
    df["detected_ingredients"] = df["detected_ingredients"].apply(
        lambda s: ast.literal_eval(s) if isinstance(s, str) else {}
    )

    # --- same missing-value handling as the notebook ---------------------
    for col in ["country", "type", "product_category", "tags"]:
        df[col] = df[col].fillna("Unknown")
    df["ingredients_available"] = (df["ingredients"].notna() & (df["ingredients"].fillna("").str.strip() != "")).astype(int)
    df["ingredients"] = df["ingredients"].fillna("")

    # --- ingredient-group binary features (9) ----------------------------
    for group, col in GROUP_COL.items():
        df[col] = df["detected_ingredients"].apply(lambda d, g=group: int(bool(d.get(g))))

    # --- audited category fixes (certain ones only) ----------------------
    df["product_category_original"] = df["product_category"]
    for (brand, name), cat in CATEGORY_OVERRIDES.items():
        m = (df["brand"] == brand) & (df["name"] == name) & (df["product_category"] == "Unknown")
        df.loc[m, "product_category"] = cat
    review_keys = set(CATEGORY_REVIEW)
    df["category_review"] = [(b, n) in review_keys for b, n in zip(df["brand"], df["name"])]

    # --- one-hot categories (13) -----------------------------------------
    cat = pd.get_dummies(df["product_category"], prefix="category", dtype=int)
    df = pd.concat([df, cat], axis=1)

    tag_features = [c for c in df.columns if c.startswith("tag_")]
    ingredient_binary_features = list(GROUP_COL.values())
    act_features = [c for c in df.columns if c.startswith("act_")]          # one-hot active ingredients
    category_columns = list(cat.columns)
    all_feature_columns = tag_features + ingredient_binary_features + act_features + category_columns

    # --- transparent data completeness: 0 / 0.5 / 1 ----------------------
    # (tags present?) + (ingredient list present?)  -- /2.
    # "no active detected" is NOT counted as missing data.
    if "ingredients_verified" in df.columns:        # estimated (non-verified) ingredient info is not a real list
        df["ingredients_available"] = df["ingredients_available"] * df["ingredients_verified"]
    df["data_completeness"] = (df["has_tags"] + df["ingredients_available"]) / 2

    X = df[all_feature_columns].copy()
    return df, X, all_feature_columns, tag_features, ingredient_binary_features, act_features
