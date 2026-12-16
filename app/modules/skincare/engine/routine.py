"""
Morning / night routine builder + "do I keep my own product?" check.

Uses the existing Recommender (rules + tags + ingredient groups).  No new model.
"""
import urllib.parse

import numpy as np

from .ar import CATEGORY_AR, CLASS_AR, STEP_AR, TAG_AR, TIER_AR

# key, label, dataset category, when it is used, allowed product types (None = any)
STEPS = [
    dict(key="cleanser", label="Cleanser", category="Cleanser", when=("AM", "PM"), types=None),
    # "extra product" steps (keys kept from older versions): recommended = a Serum, but she can enter ANY product here
    # (a cream, an essence, ...), so nothing she already uses is left without a slot.
    dict(key="am_serum", label="Extra product (day)", category="Serum", when=("AM",), types=None, any_category=True),
    dict(key="am_moist", label="Moisturizer (day)", category="Moisturizer", when=("AM",),
         types=("Day Moisturizer", "General Moisturizer", "Emulsion")),
    dict(key="sunscreen", label="Sunscreen", category="Sunscreen", when=("AM",), types=None),
    dict(key="makeup_remover", label="Makeup remover", category="Makeup Remover", when=("PM",), types=None,
         optional=True),
    dict(key="pm_serum", label="Extra product (night)", category="Serum", when=("PM",), types=None, any_category=True),
    dict(key="pm_moist", label="Moisturizer (night)", category="Moisturizer", when=("PM",),
         types=("Night Moisturizer", "General Moisturizer", "Emulsion")),
]
STEP_BY_KEY = {s["key"]: s for s in STEPS}
ORDER = {
    "AM": ["cleanser", "am_serum", "am_moist", "sunscreen"],
    "PM": ["makeup_remover", "cleanser", "pm_serum", "pm_moist"],
}
N_ALTERNATIVES = 2


def slot_category(step):
    """Category a product must have to fit the step (None = any product fits, e.g. the 'extra product' steps)."""
    return None if step.get("any_category") else step["category"]


def pic_url(brand, name):
    """Link that opens an image search for the product, so she can SEE it and be sure it's the right one."""
    q = urllib.parse.quote_plus(f"{' '.join(str(brand).split())} {' '.join(str(name).split())} skincare")
    return "https://www.bing.com/images/search?q=" + q


# --------------------------------------------------------------------------- catalog
class Catalog:
    """Search the dataset by product name (for the 'products I already use' boxes)."""

    def __init__(self, rec):
        self.rec = rec
        df = rec.df
        self.labels = (df["brand"].astype(str) + " — " + df["name"].astype(str)).tolist()
        self._lower = np.array([" ".join(l.lower().split()) for l in self.labels])
        self._by_label = {}
        for i, l in enumerate(self._lower):
            self._by_label.setdefault(l, []).append(i)
        self._cat = df["product_category"].to_numpy()

    def search(self, q, category=None, limit=12):
        mask = np.ones(len(self.labels), dtype=bool)
        if category:
            mask &= self._cat == category
        for tok in q.lower().split():
            mask &= np.char.find(self._lower, tok) >= 0
        out, seen = [], set()
        for i in np.where(mask)[0]:
            if self.labels[i] not in seen:
                seen.add(self.labels[i])
                out.append(self.labels[i])
            if len(out) == limit:
                break
        return out

    def _card(self, i, category=None):
        d = self.rec.df
        tier = str(d.at[i, "budget_tier"]) if "budget_tier" in d.columns else ""
        cat = str(d.at[i, "product_category"])
        return dict(label=self.labels[i], brand=str(d.at[i, "brand"]).strip(), name=" ".join(str(d.at[i, "name"]).split()),
                    cat=cat, category=CATEGORY_AR.get(cat, cat),
                    pic=pic_url(d.at[i, "brand"], d.at[i, "name"]), country=str(d.at[i, "country"]),
                    otherCategory=bool(category) and cat != category,
                    tier=TIER_AR.get(tier, ""), tierKey=tier, cls=CLASS_AR.get(str(d.at[i, "brand_class"]), ""))

    def search_cards(self, q, category=None, limit=8):
        """Best matches for free-text search: dicts with everything needed to show a small card."""
        toks = q.lower().split()
        if not toks:
            return []
        mask = np.ones(len(self.labels), dtype=bool)     # any category / any price tier: she may already own anything
        for tok in toks:
            mask &= np.char.find(self._lower, tok) >= 0
        idx = np.where(mask)[0]
        qn = " ".join(toks)
        idx = sorted(idx, key=lambda i: (bool(category) and self._cat[i] != category, not self._lower[i].startswith(qn),
                                         int(self._lower[i].find(toks[0])), len(self.labels[i])))
        out, seen = [], set()
        for i in idx:
            if self.labels[i] in seen:
                continue
            seen.add(self.labels[i])
            out.append(self._card(i, category))
            if len(out) == limit:
                break
        return out

    # ---- brand-first picking: choose the brand, then one of its products
    def brands(self, category=None, q="", limit=40):    # limit=None -> all brands
        """Brands (with product counts) that have products in `category`; matching `q`; most products first."""
        d = self.rec.df
        m = (self._cat == category) if category else np.ones(len(d), dtype=bool)
        ser = d.loc[m, "brand"].astype(str).str.strip()
        counts = ser.value_counts()
        ql = " ".join(q.lower().split())
        rows = [(b, int(n)) for b, n in counts.items() if b and b.lower() != "nan" and (not ql or ql in b.lower())]
        rows.sort(key=lambda t: (not t[0].lower().startswith(ql), -t[1], t[0].lower()))
        return [dict(brand=b, count=n) for b, n in (rows if limit is None else rows[:limit])]

    def products_of(self, brand, category=None, q="", all_categories=False, limit=60):
        d = self.rec.df
        m = np.array((d["brand"].astype(str).str.strip().str.lower() == brand.strip().lower()).to_numpy(), dtype=bool)
        if category and not all_categories:
            m = m & (self._cat == category)
        for tok in q.lower().split():
            m = m & (np.char.find(self._lower, tok) >= 0)
        idx = sorted(np.where(m)[0], key=lambda i: (bool(category) and self._cat[i] != category,
                                                    str(d.at[i, "name"]).lower()))
        out, seen = [], set()
        for i in idx:
            if self.labels[i] in seen:
                continue
            seen.add(self.labels[i])
            out.append(self._card(i, category))
            if len(out) == limit:
                break
        return out

    def resolve(self, text, category):
        """Typed text -> dataset row index (prefers the right category) or None."""
        key = " ".join((text or "").lower().split())
        idx = self._by_label.get(key)
        if not idx:
            return None
        same = [i for i in idx if self._cat[i] == category]
        return int((same or idx)[0])


# --------------------------------------------------------------------------- helpers
def describe(rec, profile, i, w=None, fl=None):
    """Plain dict describing row i for this profile (JSON friendly)."""
    w = rec.profile_vector(profile) if w is None else w
    fl = rec.flags(profile) if fl is None else fl
    flagged = any(m[i] for m in fl.values())
    why, benefits, warn, actives = rec._explain(i, profile)
    d = rec.df
    return dict(
        row_id=int(i), brand=str(d.at[i, "brand"]).strip(), name=" ".join(str(d.at[i, "name"]).split()),
        category=str(d.at[i, "product_category"]), type=str(d.at[i, "type"]),
        country=str(d.at[i, "country"]),
        budget_tier=str(d.at[i, "budget_tier"]) if "budget_tier" in d.columns else "",
        brand_class=str(d.at[i, "brand_class"]) if "brand_class" in d.columns else "",
        actives=actives, benefits=benefits, warn=warn,
        why="; ".join(why) if why else "No matching evidence in the data",
        suitability=rec.status_of(i, profile, w, flagged),
        score=round(float(rec.score(profile, "rule", np.array([i]))[0]), 2),
    )


def assess_owned(rec, profile, i, slot_category, fl):
    """-> (verdict, reasons_ar).  verdict: keep | replace | unverified"""
    d = rec.df
    cat = d.at[i, "product_category"]
    if slot_category and cat != slot_category:
        return "replace", [f"المنتج ده مصنّف {CATEGORY_AR.get(cat, cat)} في الداتا، والخطوة دي بتاعة {CATEGORY_AR.get(slot_category, slot_category)}، فهنرشّحلك منتج للخطوة دي"]
    if bool(d.at[i, "category_review"]):
        return "unverified", ["تصنيفه تحت المراجعة في الداتا"]
    reasons = []
    for key, m in fl.items():
        if m[i]:
            neg_en = key.rsplit(": ", 1)[1].split(" without ")[0]
            reasons.append(f"عليه علامة «{TAG_AR.get(neg_en, neg_en)}» ومفيش علامة تعادلها")
    if profile.fragrance_free and rec._fragrance[i]:
        reasons.append("فيه عطر (fragrance) وانتي مختارة منتجات من غير عطر")
    if reasons:
        return "replace", reasons
    if not rec._has_tags[i]:
        return "unverified", ["مفيش بيانات (tags) عنه في المصدر، فمقدرناش نتأكد"]
    if profile.fragrance_free and not rec._has_ing[i]:
        return "unverified", ["مفيش قايمة مكوّنات ليه، فمقدرناش نتأكد إنه من غير عطر"]
    if rec.score(profile, "rule", np.array([i]))[0] < 0:
        return "replace", ["علاماته السلبية لبشرتك أكتر من الإيجابية"]
    return "keep", []


def check_owned(rec, profile, owned_text, catalog):
    """Verdict for each product the user typed. status: suitable | unsuitable | unverified | notfound"""
    fl, out = rec.flags(profile), []
    for step in STEPS:
        typed = (owned_text.get(step["key"]) or "").strip()
        if not typed:
            continue
        row = dict(step_key=step["key"], label=STEP_AR[step["key"]], text=typed, brand="", name=typed, cat=step["category"],
                   status="notfound", reasons=["المنتج ده مش موجود في الداتا، فمقدرناش نحكم عليه"])
        i = catalog.resolve(typed, step["category"])
        if i is not None:
            verdict, reasons = assess_owned(rec, profile, i, slot_category(step), fl)
            row.update(brand=str(rec.df.at[i, "brand"]).strip(), cat=str(rec.df.at[i, "product_category"]), name=" ".join(str(rec.df.at[i, "name"]).split()),
                       status={"keep": "suitable", "replace": "unsuitable", "unverified": "unverified"}[verdict],
                       reasons=reasons)
            if slot_category(step) and rec.df.at[i, "product_category"] != step["category"]:
                row["status"] = "othercat"
        if i is not None and profile.budgets:
            tier = str(rec.df.at[i, "budget_tier"]) if "budget_tier" in rec.df.columns else ""
            if tier and tier not in profile.budgets:
                row["note"] = (f"فئته السعرية ({TIER_AR.get(tier, tier)}) برّه الميزانية اللي اخترتيها، "
                               "بس ده منتج عندك فعلاً فمفيش مشكلة. الميزانية بتأثر على الترشيحات الجديدة بس.")
        out.append(row)
    return out


def _ranked(rec, profile, step, cache, w):
    cat = step["category"]
    if cat not in cache:
        out = rec.recommend(profile, cat, top_n=80)
        cache[cat] = [int(x) for x in out["row_id"]] if len(out) else []
    ids = cache[cat]
    if step["types"]:
        ids = [i for i in ids if rec.df.at[i, "type"] in step["types"]] or ids
    ids = [i for i in ids if rec._has_tags[i]] or ids
    # Design decision: products that carry a tag you want to AVOID (e.g. "Acne Trigger" for acne-prone
    # skin) are shown after clean products, even if their positive tags give them a higher score.
    has_neg = lambda i: bool(((w < 0) & (rec.F[i] == 1)).any())
    return sorted(ids, key=has_neg)            # stable: keeps the score order inside each group


def _wide(rec, profile, step, w, limit=600):
    """Wider ranking (best score first) used only when the top results all clash with strong actives."""
    idx = rec.candidates(profile, step["category"])
    if step["types"]:
        idx = np.array([i for i in idx if rec.df.at[i, "type"] in step["types"]] or idx, dtype=int)
    idx = np.array([i for i in idx if rec._has_tags[i]] or idx, dtype=int)
    if len(idx) == 0:
        return []
    sc = rec.score(profile, "rule", idx)
    neg = ((rec.F[idx] * (w < 0)).sum(axis=1) > 0)
    order = np.lexsort((-sc, neg))[:limit]
    return [int(idx[k]) for k in order]


# --------------------------------------------------------------------------- strong-active conflicts
_RETINOIDS = ("retinol", "retinal", "adapalene")
_ACIDS = ("glycolic_acid", "lactic_acid", "mandelic_acid", "salicylic_acid")
RINSE_OFF = ("cleanser", "makeup_remover")           # rinsed off, so they don't count for conflicts


def strong_kinds(rec, i):
    """Which strong actives a product has: retinoid / acid (AHA-BHA) / bpo (benzoyl peroxide)."""
    df = rec.df
    has = lambda keys: any(("act_" + k) in df.columns and df.at[i, "act_" + k] == 1 for k in keys)
    return {k for k, keys in (("retinoid", _RETINOIDS), ("acid", _ACIDS), ("bpo", ("benzoyl_peroxide",))) if has(keys)}


def _conflicts(kinds, used, period):
    if "retinoid" in kinds and period == "AM":
        return True                                   # retinoids belong in the night routine
    if "acid" in kinds and "acid" in used:
        return True                                   # one exfoliating acid per routine
    if "retinoid" in kinds and used & {"acid", "bpo"}:
        return True
    if kinds & {"acid", "bpo"} and "retinoid" in used:
        return True
    return False


# --------------------------------------------------------------------------- main
def build_routine(rec, profile, owned_text=None, wears_makeup=True, catalog=None):
    """
    returns {"AM": [item...], "PM": [item...]}
      item = dict(step_key, label, source, replaced_text, product, alternatives)
      source: yours_keep | yours_unverified | yours_not_found | replaced | recommended | none
    """
    owned_text = owned_text or {}
    catalog = catalog or Catalog(rec)
    w, fl, cache = rec.profile_vector(profile), rec.flags(profile), {}
    items, used, taken = {}, {"AM": set(), "PM": set()}, set()
    for step in STEPS:
        if step.get("optional") and not wears_makeup:
            continue
        ranked = _ranked(rec, profile, step, cache, w)
        typed = (owned_text.get(step["key"]) or "").strip()
        item = dict(step_key=step["key"], label=STEP_AR[step["key"]], source="recommended", replaced_text="",
                    product=None, alternatives=[])
        owned_i = None
        if typed:
            owned_i = catalog.resolve(typed, step["category"])
            if owned_i is None:
                item.update(source="yours_not_found",
                            product=dict(brand="", name=typed, category=step["category"], country="",
                                         actives=[], benefits=[], warn=[], suitability="", score=None, row_id=None))
            else:
                verdict, _ = assess_owned(rec, profile, owned_i, slot_category(step), fl)
                if verdict == "replace":
                    item.update(source="replaced", replaced_text=typed)
                else:
                    item.update(source="yours_keep" if verdict == "keep" else "yours_unverified",
                                product=describe(rec, profile, owned_i, w, fl))
        pool = [i for i in ranked if i != owned_i]
        per = step["when"][0]
        if item["product"] is None and pool and step["key"] not in RINSE_OFF:
            # pick the best-ranked product that doesn't clash with strong actives already in this routine
            clash = lambda i: _conflicts(strong_kinds(rec, i), used[per], per)
            ok = next((i for i in pool if not clash(i)), None)
            if ok is None:                                  # every top-ranked product clashes -> look further down the ranking
                ok = next((i for i in _wide(rec, profile, step, w) if not clash(i)), pool[0])
            pool = [ok] + [i for i in pool if i != ok]
        if item["product"] is None and step["key"] == "pm_serum":      # a different serum than the morning one, if possible
            pool = [i for i in pool if i not in taken] or pool
        if item["product"] is None:
            if pool:
                item["product"] = describe(rec, profile, pool[0], w, fl)
                pool = pool[1:]
            else:
                item["source"] = "none"
        item["alternatives"] = [describe(rec, profile, i, w, fl) for i in pool[:N_ALTERNATIVES]]
        rid = item["product"]["row_id"] if item["product"] else None
        if rid is not None and step["key"] not in RINSE_OFF:
            used[per] |= strong_kinds(rec, rid)
        if rid is not None:
            taken.add(rid)
        item["have"] = default_have(item)
        items[step["key"]] = item
    return {when: [items[k] for k in ORDER[when] if k in items] for when in ("AM", "PM")}


def default_have(item):
    """Does the user have this product?  Her own products: yes.  New recommendations: not until she confirms."""
    return bool(item.get("product")) and item.get("source") in ("yours_keep", "yours_unverified", "yours_not_found")


def owned_flag(item):
    return bool(item.get("product")) and bool(item["have"] if "have" in item else default_have(item))


def steps_for(routine, period):
    """Steps the user can actually do: a product is chosen AND she confirmed she has it.
    These are what she ticks off each day and what the completion percentage is measured on."""
    return [it for it in routine[period] if owned_flag(it)]


def targeted_concerns(routine):
    """Concerns that at least one chosen product is tagged/formulated for."""
    out = set()
    for when in routine.values():
        for it in when:
            if owned_flag(it) and it["source"] != "yours_not_found":
                out.update(it["product"]["benefits"])
    return out


# --------------------------------------------------------------------------- ingredient-conflict warnings
def routine_warnings(rec, routine):
    """Arabic warnings about strong actives (in leave-on products) that shouldn't be stacked."""
    out = []
    for per, title in (("AM", "الصبح"), ("PM", "الليل")):
        found = {"retinoid": [], "acid": [], "bpo": []}
        for it in routine.get(per, []):
            pr = it.get("product")
            i = pr.get("row_id") if pr else None
            if i is None or it["step_key"] in RINSE_OFF:
                continue
            for k in strong_kinds(rec, i):
                found[k].append(pr["name"])
        uniq = lambda xs: ", ".join(dict.fromkeys(xs))
        other = [n for n in found["acid"] + found["bpo"] if n not in found["retinoid"]]   # a single product with both is its maker's design
        if found["retinoid"] and other:
            out.append(f"روتين {title}: فيه Retinoid ({uniq(found['retinoid'])}) مع AHA/BHA أو Benzoyl Peroxide "
                       f"({uniq(other)}). استخدامهم مع بعض ممكن يهيّج البشرة، فالأفضل تفصليهم على ليالي مختلفة.")
        elif len(set(found["acid"])) >= 2:
            out.append(f"روتين {title}: فيه أكتر من منتج بحمض AHA/BHA ({uniq(found['acid'])}). كتر الأحماض ممكن يجفّف ويهيّج، فاستخدمي واحد بس في المرة.")
        if per == "AM" and found["retinoid"]:
            out.append(f"Retinol ({uniq(found['retinoid'])}) في روتين الصبح: بيخلّي البشرة أكتر حساسية للشمس، فالأفضل تستخدميه بالليل.")
    return out
