"""
"When will I notice a difference?" -- a transparent, rule-based estimate.

IMPORTANT: this is NOT learned from the dataset (the dataset has no outcome data).
The week ranges below are general ASSUMPTIONS about how long consistent use commonly takes
before a change is noticeable.  Edit them freely; cite a source for them in your report.
Results vary a lot between people; this is not a diagnosis or a promise.
"""
import math
from datetime import timedelta

from .ar import CONCERN_AR, date_ar

# concern -> (min weeks, max weeks) of CONSISTENT use before a change is typically noticeable
CONCERN_WEEKS = {
    "Dryness / Dehydration": (1, 2),
    "Redness": (2, 4),
    "Dullness": (2, 4),
    "Large Pores": (4, 8),
    "Blackheads": (4, 8),
    "Whiteheads": (4, 8),
    "Acne": (4, 12),
    "Uneven Skin Tone": (8, 12),
    "Dark Spots / Hyperpigmentation": (8, 12),
    "Fine Lines / Wrinkles": (12, 24),
    "Acne Scars": (12, 24),
}
RECENT_DAYS = 14          # consistency rate is measured over the last 14 days


def _rate(checkins, start, today):
    first = max(start, today - timedelta(days=RECENT_DAYS - 1))
    days = (today - first).days + 1
    done = sum((checkins.get(first + timedelta(d), {}).get("am", 0) +
                checkins.get(first + timedelta(d), {}).get("pm", 0)) / 2 for d in range(days))
    return done / days


def effective_days(checkins, start, today):
    """Share of the routine done each day (0..1, average of morning and night), summed over the days."""
    return sum((checkins.get(start + timedelta(d), {}).get("am", 0) +
                checkins.get(start + timedelta(d), {}).get("pm", 0)) / 2
               for d in range((today - start).days + 1))


def predict(concerns, targeted, checkins, start, today):
    """
    concerns : the user's selected concerns
    targeted : concerns that at least one product in the routine targets
    checkins : {date: {am: 0..1, pm: 0..1}}  (share of the routine done)
    returns a list of dicts (one per concern) with Arabic messages.
    """
    eff = effective_days(checkins, start, today)
    rate = _rate(checkins, start, today)
    fmt = lambda d: date_ar(d, with_year=d.year != today.year)
    out = []
    for c in concerns:
        lo, hi = CONCERN_WEEKS.get(c, (4, 12))
        row = dict(concern=c, name=CONCERN_AR.get(c, c), min_weeks=lo, max_weeks=hi, rate=round(rate * 100),
                   targeted=c in targeted, progress_pct=min(100, round(100 * eff / (lo * 7))))
        need_lo, need_hi = lo * 7, hi * 7
        if not row["targeted"]:
            row.update(state="untargeted", message="مفيش منتج في روتينك مخصّص للمشكلة دي، فمش هنقدر نتوقّع.")
        elif eff >= need_hi:
            row.update(state="past", message=f"عدّيتي المدة المعتادة ({hi} أسابيع التزام). لو لسه مفيش تحسّن، الأفضل تستشيري دكتور جلدية.")
        elif eff >= need_lo:
            row.update(state="window", message=f"إنتي دلوقتي في المدة المعتادة ({lo}–{hi} أسابيع التزام)، وممكن تبتدي تلاحظي فرق.")
        elif rate <= 0:
            row.update(state="stalled", message="سجّلي روتينك كام يوم عشان نقدر نتوقّع.")
        else:
            d_lo = math.ceil((need_lo - eff) / rate)
            d_hi = math.ceil((need_hi - eff) / rate)
            row.update(state="progress",
                       message=f"بمعدّل التزامك الحالي (<bdi>{row['rate']}%</bdi>) ممكن تلاحظي فرق تقريباً من "
                               f"{fmt(today + timedelta(days=d_lo))} لحد {fmt(today + timedelta(days=d_hi))}.")
        out.append(row)
    return out
