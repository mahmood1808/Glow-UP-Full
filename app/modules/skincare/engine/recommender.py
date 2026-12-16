"""
Hybrid recommender:
  1. Rule-based hard filters (category, flags, market, fragrance)
  2. Content-based scoring on tags + ingredient groups (rule-weighted dot product,
     or cosine / KNN for comparison)
  3. Item-item KNN (`similar_products`) for alternatives

NO supervised model: the dataset has no reliable suitability labels, so a
classifier would only learn the tagger's own rules.
"""
from dataclasses import dataclass
from typing import List, Optional

import numpy as np
import pandas as pd
try:
    from sklearn.neighbors import NearestNeighbors
except ImportError:                 # phone build: same brute-force cosine search in numpy
    class NearestNeighbors:
        def __init__(self, n_neighbors=5, metric="cosine", algorithm="brute"):
            self.k = n_neighbors

        def fit(self, F):
            F = np.asarray(F, dtype=float)
            norms = np.linalg.norm(F, axis=1)
            self._F, self._n = F, np.where(norms == 0, 1.0, norms)
            return self

        def kneighbors(self, q):
            q = np.asarray(q, dtype=float).reshape(-1)
            qn = np.linalg.norm(q) or 1.0
            dist = 1.0 - (self._F @ q) / (self._n * qn)
            ind = np.argsort(dist, kind="stable")[:self.k]
            return dist[ind].reshape(1, -1), ind.reshape(1, -1)

from .config import (TAG_LABELS, GROUP_COL, CONCERN_RULES, SKIN_TYPE_RULES, SENSITIVE_RULE,
                     CONCERN_FLAGS, RECOMMENDABLE_CATEGORIES, DISCLAIMER)
from .profile import UserProfile

COMPLETENESS_LABEL = {1.0: "High (tags + ingredients)", 0.5: "Partial", 0.0: "None (tags and ingredients missing)"}


class Recommender:
    def __init__(self, glowup_df: pd.DataFrame, tag_features: List[str], group_cols: Optional[List[str]] = None,
                 act_cols: Optional[List[str]] = None):
        self.df = glowup_df.reset_index(drop=True)
        self.tags = list(tag_features)
        self.groups = list(group_cols or GROUP_COL.values())
        self.acts = list(act_cols or [])
        self.feat_cols = self.tags + self.groups + self.acts
        self.col_idx = {c: i for i, c in enumerate(self.feat_cols)}
        self.F = self.df[self.feat_cols].to_numpy(dtype=float)
        self.group_of_col = {v: k for k, v in GROUP_COL.items()}
        self._has_tags = self.df["has_tags"].to_numpy() == 1
        self._ing = self.df["ingredients"].fillna("")
        self._fragrance = self._ing.str.contains(r"fragrance|parfum", case=False, regex=True).to_numpy()
        self._has_ing = (self._ing.str.strip() != "").to_numpy()      # no ingredient list -> can't verify "fragrance-free"
        if "ingredients_verified" in self.df.columns:                  # estimated lists don't count as verified
            self._has_ing = self._has_ing & (self.df["ingredients_verified"].to_numpy() == 1)

    # ------------------------------------------------------------------ rules
    @staticmethod
    def _rules(profile: UserProfile):
        rules = [(f"Skin type: {profile.skin_type}", SKIN_TYPE_RULES[profile.skin_type], None)]
        if profile.sensitive:
            rules.append(("Sensitive skin", SENSITIVE_RULE, None))
        for c in profile.concerns:
            rules.append((c, CONCERN_RULES[c], CONCERN_FLAGS.get(c)))
        return rules

    def profile_vector(self, profile: UserProfile) -> np.ndarray:
        """Signed weights over feat_cols: + wanted, - to avoid."""
        w = np.zeros(len(self.feat_cols))
        for _, r, _f in self._rules(profile):
            for t, x in r["pos_tags"].items():
                w[self.col_idx[t]] += x
            for t, x in r["neg_tags"].items():
                w[self.col_idx[t]] -= x
            for g, x in r["groups"].items():
                w[self.col_idx[GROUP_COL[g]]] += x
            for a, x in r.get("actives", {}).items():                # per-ingredient weights (act_* columns)
                if "act_" + a in self.col_idx:
                    w[self.col_idx["act_" + a]] += x
        return w

    def flags(self, profile: UserProfile):
        """dict[label] -> boolean mask. Flag = negative tag present AND offsetting
        positive tag absent AND tags known. Mixed signals are NOT flagged."""
        out = {}
        for label, r, extra in self._rules(profile):
            for pair in (r.get("flag_if"), extra):
                if pair:
                    neg, pos = pair
                    m = (self.F[:, self.col_idx[neg]] == 1) & (self.F[:, self.col_idx[pos]] == 0) & self._has_tags
                    key = f"{label}: {TAG_LABELS[neg]} without {TAG_LABELS[pos]}"
                    out[key] = out.get(key, False) | m
        return out

    # ---------------------------------------------------------------- scoring
    def score(self, profile: UserProfile, method: str = "rule", idx: Optional[np.ndarray] = None) -> np.ndarray:
        idx = np.arange(len(self.df)) if idx is None else idx
        w, F = self.profile_vector(profile), self.F[idx]
        if method == "rule":                        # weighted dot product
            return F @ w
        norms = np.linalg.norm(F, axis=1) * np.linalg.norm(w)
        cos = np.divide(F @ w, norms, out=np.zeros(len(idx)), where=norms > 0)
        if method == "cosine":
            return cos
        if method == "knn":                         # same ranking as cosine, via NearestNeighbors
            nn = NearestNeighbors(n_neighbors=len(idx), metric="cosine", algorithm="brute").fit(F)
            dist, ind = nn.kneighbors(w.reshape(1, -1))
            s = np.zeros(len(idx)); s[ind[0]] = 1 - dist[0]
            return s
        raise ValueError("method must be rule | cosine | knn")

    # -------------------------------------------------------------- candidates
    def candidates(self, profile: UserProfile, category: str, strict: bool = True) -> np.ndarray:
        d = self.df
        m = (d["product_category"] == category).to_numpy() & ~d["category_review"].to_numpy()
        if profile.markets:
            ok = d["country"].isin(profile.markets).to_numpy()
            if profile.include_unknown_market:
                ok = ok | (d["country"] == "Unknown").to_numpy()   # (not in-place: pandas arrays can be read-only)
            m &= ok
        if getattr(profile, "budgets", None) and "budget_tier" in d.columns:
            m &= d["budget_tier"].isin(profile.budgets).to_numpy()
        if profile.fragrance_free:
            m &= ~self._fragrance & self._has_ing
        if strict:
            for fm in self.flags(profile).values():
                m &= ~fm
        return np.where(m)[0]

    def status_of(self, i: int, profile: UserProfile, w: np.ndarray, flagged: bool) -> str:
        if not self._has_tags[i]:
            return "Unknown (no tags in source)"
        row = self.F[i]
        pos = int(((w > 0) & (row == 1)).sum())
        neg = int(((w < 0) & (row == 1)).sum())
        if flagged:
            return "Flagged by source tags"
        if pos and neg:
            return "Mixed signals"
        if pos:
            return "Supported by tags/ingredients"
        return "Neutral (no relevant signal)" if not neg else "Weak / negative signals"

    # --------------------------------------------------------------- explain
    def _explain(self, i: int, profile: UserProfile):
        row, d = self.df.iloc[i], self.df.iloc[i]["detected_ingredients"]
        why, benefits, relevant_groups = [], [], []
        for label, r, _ in reversed(self._rules(profile)):   # concerns first, then sensitivity/type
            tags = [TAG_LABELS[t] for t in r["pos_tags"] if row[t] == 1]
            groups = [g for g in r["groups"] if d.get(g)]
            acts_hit = [a for a, x in r.get("actives", {}).items()
                        if x > 0 and "act_" + a in row.index and row["act_" + a] == 1]
            relevant_groups += [g for g in groups if g not in relevant_groups]
            acts = sorted({a for g in groups for a in d[g]})[:2]
            if tags or groups or acts_hit:
                bit = f"{label}"
                detail = []
                if tags: detail.append("tags: " + ", ".join(tags))
                if acts: detail.append("actives: " + ", ".join(acts))
                if acts_hit: detail.append("ingredients: " + ", ".join(a.replace("_", " ") for a in acts_hit[:3]))
                why.append(f"{bit} ({'; '.join(detail)})")
            if label not in ("Sensitive skin",) and not label.startswith("Skin type") and (tags or acts or acts_hit):
                benefits.append(label)
        why.reverse()
        warn = [TAG_LABELS[t] for t, wt in zip(self.feat_cols, self.profile_vector(profile))
                if wt < 0 and t in TAG_LABELS and row[t] == 1]
        # main actives: those in groups tied to the user's goals; else non-Hydration groups
        shown = [f"{a} ({g})" for g in (relevant_groups or [g for g in d if g != "Hydration"]) for a in d.get(g, [])][:4]
        return why, benefits, warn, shown

    # ------------------------------------------------------------- recommend
    def recommend(self, profile: UserProfile, category: str, top_n: int = 10,
                  scoring: str = "rule", strict: bool = True) -> pd.DataFrame:
        if category not in RECOMMENDABLE_CATEGORIES:
            raise ValueError(f"category must be one of {RECOMMENDABLE_CATEGORIES}")
        idx = self.candidates(profile, category, strict)
        if len(idx) == 0:
            return pd.DataFrame()
        s = self.score(profile, scoring, idx)
        comp = self.df["data_completeness"].to_numpy()[idx]
        # deterministic: score, then completeness, then name
        order = np.lexsort((self.df["name"].to_numpy()[idx], -comp, -np.round(s, 10)))
        w = self.profile_vector(profile)
        fl = self.flags(profile)
        rows, seen = [], set()
        for k in order:
            i = idx[k]
            key = (self.df.at[i, "brand"], self.df.at[i, "name"])
            if key in seen:
                continue
            seen.add(key)
            flagged = any(m[i] for m in fl.values())
            why, benefits, warn, actives = self._explain(i, profile)
            status = self.status_of(i, profile, w, flagged)
            rows.append(dict(
                row_id=i, name=key[1], brand=key[0], category=category,
                country=self.df.at[i, "country"],
                main_actives=", ".join(actives) if actives else "none of the tracked actives detected",
                benefit=("Source tags/ingredients point to: " + ", ".join(benefits)) if benefits
                        else "No tag or tracked active links it to your concerns",
                why=("; ".join(why) if why else "No matching evidence in the data")
                    + (f". Also tagged: {', '.join(warn)}" if warn else ""),
                suitability=status,
                data_completeness=COMPLETENESS_LABEL[float(self.df.at[i, "data_completeness"])],
                score=round(float(s[k]), 3),
            ))
            if len(rows) == top_n:
                break
        out = pd.DataFrame(rows)
        out.attrs["n_candidates"] = int(len(idx))
        out.attrs["disclaimer"] = DISCLAIMER
        return out

    # ----------------------------------------------------- item-item KNN
    def similar_products(self, brand: str, name: str, k: int = 5, profile: Optional[UserProfile] = None) -> pd.DataFrame:
        """Alternatives most similar (cosine over tags + ingredient groups) within the same
        category.  If a profile is given, products flagged for that profile are dropped."""
        src = self.df[(self.df["brand"] == brand) & (self.df["name"] == name)]
        if src.empty:
            raise KeyError("product not found")
        i0 = src.index[0]
        cat = self.df.at[i0, "product_category"]
        pool = np.where((self.df["product_category"] == cat).to_numpy() & ~self.df["category_review"].to_numpy()
                        & self._has_tags)[0]
        if profile is not None:
            for fm in self.flags(profile).values():
                pool = pool[~fm[pool]]
        pool = pool[~((self.df.loc[pool, "brand"] == brand) & (self.df.loc[pool, "name"] == name)).to_numpy()]
        nn = NearestNeighbors(n_neighbors=min(k, len(pool)), metric="cosine", algorithm="brute").fit(self.F[pool])
        dist, ind = nn.kneighbors(self.F[i0].reshape(1, -1))
        res = self.df.iloc[pool[ind[0]]][["brand", "name", "product_category", "country"]].copy()
        res["similarity"] = (1 - dist[0]).round(3)
        return res.reset_index(drop=True)
