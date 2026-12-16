from dataclasses import dataclass, field
from typing import List, Optional

from .config import CONCERN_RULES, SKIN_TYPE_RULES

SKIN_TYPES = list(SKIN_TYPE_RULES)          # Oily, Dry, Combination, Normal
CONCERNS = list(CONCERN_RULES)


@dataclass
class UserProfile:
    skin_type: str
    sensitive: bool = False
    concerns: List[str] = field(default_factory=list)
    markets: Optional[List[str]] = None       # e.g. ["Egypt", "France"]; None = any
    include_unknown_market: bool = True       # 1173 products have no country
    fragrance_free: bool = False              # needs a verified ingredient list without fragrance/parfum
    budgets: Optional[List[str]] = None       # subset of ["Low", "Medium", "High"]; None = any (estimated by brand)

    def __post_init__(self):
        if self.skin_type not in SKIN_TYPES:
            raise ValueError(f"skin_type must be one of {SKIN_TYPES}")
        if self.budgets is not None and any(b not in ("Low", "Medium", "High") for b in self.budgets):
            raise ValueError("budgets must be a subset of Low / Medium / High")
        bad = [c for c in self.concerns if c not in CONCERN_RULES]
        if bad:
            raise ValueError(f"Unknown concerns {bad}. Valid: {CONCERNS}")

    def label(self) -> str:
        s = f"{self.skin_type}{' + Sensitive' if self.sensitive else ''}"
        return s + (" | " + ", ".join(self.concerns) if self.concerns else "")
