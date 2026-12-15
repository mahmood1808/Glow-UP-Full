"""Small shared helpers used by the core and by every module."""
import math
from pathlib import Path
from datetime import date, datetime

AR_MONTHS = ["يناير", "فبراير", "مارس", "أبريل", "مايو", "يونيو", "يوليو", "أغسطس", "سبتمبر",
             "أكتوبر", "نوفمبر", "ديسمبر"]
AR_DAYS = ["الاثنين", "الثلاثاء", "الأربعاء", "الخميس", "الجمعة", "السبت", "الأحد"]


def safe_next(target, default):
    """Only same-site relative paths are allowed as a redirect target."""
    if target and target.startswith("/") and not target.startswith("//") and "\\" not in target:
        return target
    return default


def to_float(value, low=None, high=None, label="القيمة"):
    """Parse a number from a form; raises ValueError with an Arabic message."""
    try:
        v = float(str(value).strip())
    except (TypeError, ValueError):
        raise ValueError(f"{label}: اكتب رقم صحيح")
    if not math.isfinite(v):
        raise ValueError(f"{label}: اكتب رقم صحيح")
    if (low is not None and v < low) or (high is not None and v > high):
        raise ValueError(f"{label} لازم يكون بين {low:g} و{high:g}")
    return v


def optional_float(value, low=None, high=None, label="القيمة"):
    if value is None or str(value).strip() == "":
        return None
    return to_float(value, low, high, label)


def fmt_num(value, digits=0):
    if value is None:
        return "—"
    try:
        value = float(value)
    except (TypeError, ValueError):
        return str(value)
    if digits == 0:
        return f"{round(value):,}"
    return f"{value:,.{digits}f}"


def date_ar(d, with_day=False):
    if isinstance(d, str):
        d = date.fromisoformat(d[:10])
    if isinstance(d, datetime):
        d = d.date()
    text = f"{d.day} {AR_MONTHS[d.month - 1]}"
    return f"{AR_DAYS[d.weekday()]} {text}" if with_day else text


def greeting(now=None):
    hour = (now or datetime.now()).hour
    if 5 <= hour < 12:
        return "صباح الخير"
    if 12 <= hour < 18:
        return "نهارك سعيد"
    return "مساء الخير"


def since_ar(timestamp):
    """'2025-01-01 10:00:00' -> 'من 5 دقايق' style relative time."""
    try:
        t = datetime.fromisoformat(str(timestamp))
    except ValueError:
        return ""
    seconds = (datetime.now() - t).total_seconds()
    if seconds < 60:
        return "دلوقتي"
    if seconds < 3600:
        n = int(seconds // 60)
        return f"من {n} دقيقة" if n > 10 else f"من {n} دقايق" if n > 2 else "من دقيقة"
    if seconds < 86400:
        n = int(seconds // 3600)
        return f"من {n} ساعة" if n > 10 else f"من {n} ساعات" if n > 2 else "من ساعة"
    n = int(seconds // 86400)
    if n == 1:
        return "امبارح"
    return f"من {n} يوم" if n > 10 else f"من {n} أيام"


def pct(part, whole):
    if not whole:
        return 0
    return max(0, min(100, round(100 * part / whole)))


# ---------------------------------------------------------------- section photos
PHOTO_DIR = Path(__file__).resolve().parent.parent / "static" / "images" / "dashboard"


def photo(key):
    """Photo for a section (nutrition / health / skincare / finance / lifestyle) or None.

    A photo the user drops in static/images/dashboard (hero-<key>.jpg / .png / .webp) wins over the bundled one;
    the bundled .webp files also ship a small -sm version used through srcset on phones."""
    for ext in ("jpg", "jpeg", "png", "webp"):
        f = PHOTO_DIR / f"hero-{key}.{ext}"
        if f.exists():
            from flask import url_for
            out = {"key": key, "src": url_for("static", filename=f"images/dashboard/{f.name}", v=int(f.stat().st_mtime))}
            small = PHOTO_DIR / f"hero-{key}-sm.webp"
            if ext == "webp" and small.exists():
                out["srcset"] = (url_for("static", filename=f"images/dashboard/{small.name}") + " 640w, "
                                 + out["src"] + " 1200w")
            return out
    return None
