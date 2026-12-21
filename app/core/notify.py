"""Smart notifications for the phone app.

The Android app asks every ~15 minutes "anything to say now?" (glowup_mobile.tick). This module answers from
the user's real data: it only speaks when something is actually missing or worth celebrating, in the right
time window, once per day per topic, never during quiet hours, with a gap between two notifications and a
daily maximum. Every rule is tied to an enabled section.

A rule returns a dict: key (unique per day), cat (settings category / Android channel), title, body, url,
actions ([{"id", "label"}]), prio (higher first), urgent (ignores the gap: celebrations, bedtime).
"""
import json
from datetime import date, datetime, timedelta

from flask import url_for

from . import models
from .database import get_db

CUP_ML = 250

CATEGORIES = {   # key: (label, description) shown in the settings page; also the Android channel ids
    "plan": ("خطة اليوم", "رسالة الصبح بأهم حاجات يومك"),
    "water": ("المية", "لو متأخر عن معدّل الشرب في اليوم"),
    "food": ("الأكل", "تسجيل الوجبات وقفل اليوم"),
    "steps": ("الخطوات", "لو فاضلك كتير بالليل، ولما توصل هدفك"),
    "workout": ("التمرين", "في أيام تمرينك لو لسه ما اتمرنتش"),
    "weight": ("الوزن", "لو بقالك كام يوم ما وزنتش"),
    "skin": ("روتين البشرة", "روتين الصبح وروتين الليل"),
    "sleep": ("النوم", "تذكير قبل ميعاد نومك"),
    "checkin": ("تسجيل اليوم", "تسجيل يومك في قسم العادات"),
    "tasks": ("المهام", "مهام النهارده والمتأخرة"),
    "money": ("الفلوس", "الالتزامات اللي ميعادها قرب والميزانية"),
    "health": ("الصحة", "تذكير بفحص مؤشراتك كل فترة"),
}

DEFAULTS = {"on": True, "cats": {k: True for k in CATEGORIES}, "quiet_from": "23:00", "quiet_to": "08:00",
            "max_per_day": 6, "gap_minutes": 90}


# ---------------------------------------------------------------- settings
def settings(uid):
    data = models.preferences(uid)["data"].get("notify") or {}
    out = {**DEFAULTS, **{k: v for k, v in data.items() if k in DEFAULTS}}
    out["cats"] = {**DEFAULTS["cats"], **(data.get("cats") or {})}
    return out


def save_settings(uid, form):
    def hhmm(v, default):
        try:
            h, m = [int(x) for x in str(v).split(":")[:2]]
            return f"{h % 24:02d}:{m % 60:02d}"
        except (ValueError, TypeError):
            return default
    s = {"on": form.get("on") == "1",
         "cats": {k: form.get(f"cat_{k}") == "1" for k in CATEGORIES},
         "quiet_from": hhmm(form.get("quiet_from"), DEFAULTS["quiet_from"]),
         "quiet_to": hhmm(form.get("quiet_to"), DEFAULTS["quiet_to"]),
         "max_per_day": max(1, min(15, int(form.get("max_per_day") or 6))),
         "gap_minutes": max(30, min(240, int(form.get("gap_minutes") or 90)))}
    models.set_preference(uid, notify=s)
    return s


def _minutes(hm):
    h, m = [int(x) for x in hm.split(":")]
    return h * 60 + m


def in_quiet(s, now):
    a, b, t = _minutes(s["quiet_from"]), _minutes(s["quiet_to"]), now.hour * 60 + now.minute
    return (a <= t or t < b) if a > b else (a <= t < b)


def _between(now, start, end):
    t = now.hour + now.minute / 60
    return start <= t < end


# ---------------------------------------------------------------- facts about today
class Day:
    def __init__(self, uid, now):
        self.uid, self.now, self.con = uid, now, get_db()
        self.d = now.date().isoformat()
        self.enabled = models.enabled_modules(uid)
        self.user = self.con.execute("SELECT display_name FROM users WHERE id=?", (uid,)).fetchone()

    def one(self, sql, *a):
        r = self.con.execute(sql, a).fetchone()
        return r[0] if r else None

    def has(self, key):
        return key in self.enabled

    # nutrition
    def nf(self):
        if not self.has("nutrition"):
            return None
        u = self.con.execute("SELECT * FROM nf_users WHERE id=?", (self.uid,)).fetchone()
        return u if u and u["kcal_target"] else None

    def water_cups(self):
        """(drank, goal) in cups from the section that owns water (Nutrition if used, else Lifestyle)."""
        u = self.nf()
        if u:
            ml = self.one("SELECT COALESCE(SUM(ml),0) FROM nf_water_log WHERE user_id=? AND date=?", self.uid, self.d)
            return round(ml / CUP_ML), max(1, round((u["water_target"] or 2000) / CUP_ML))
        if self.has("lifestyle"):
            row = self.con.execute("SELECT water_cups FROM ls_daily_trackers WHERE user_id=? AND log_date=?",
                                   (self.uid, self.d)).fetchone()
            return (row["water_cups"] if row else 0), 8
        return None

    def steps(self):
        """(steps today or None, goal)."""
        u = self.nf()
        if u:
            s = self.one("SELECT steps FROM nf_days WHERE user_id=? AND date=?", self.uid, self.d)
            return s, u["steps_target"] or 7000
        if self.has("lifestyle"):
            s = self.one("SELECT steps FROM ls_daily_metrics WHERE user_id=? AND log_date=?", self.uid, self.d)
            if s is None:
                s = _phone_steps_today(self.d)
            return s, 7500
        return None, None


def _phone_steps_today(day):
    from flask import current_app
    from pathlib import Path
    try:
        raw = json.loads(Path(current_app.config["STEPS_FILE"]).read_text(encoding="utf-8"))
        v = raw.get(day)
        return int(v) if isinstance(v, int) else None
    except (OSError, ValueError, KeyError):
        return None


# ---------------------------------------------------------------- rules
def _rule(key, cat, title, body, url, prio=5, actions=None, urgent=False):
    return {"key": key, "cat": cat, "title": title, "body": body, "url": url, "prio": prio,
            "actions": actions or [], "urgent": urgent}


def rules(day):
    now, out = day.now, []
    name = (day.user["display_name"] if day.user else "").split(" ")[0]

    # morning plan
    if _between(now, 8, 10):
        bits = []
        w = day.water_cups()
        if w:
            bits.append(f"{w[1]} كوبايات مية")
        st, goal = day.steps()
        if goal:
            bits.append(f"{goal:,} خطوة")
        if day.has("skincare"):
            bits.append("روتين البشرة")
        if day.has("lifestyle"):
            n = day.one("SELECT COUNT(*) FROM ls_tasks WHERE user_id=? AND status='pending' AND due_date<=?", day.uid, day.d)
            if n:
                bits.append(f"{n} مهام")
        if bits:
            out.append(_rule("morning", "plan", f"صباح الخير{'، ' + name if name else ''}",
                             "خطة النهارده: " + "، ".join(bits) + ".", url_for("dashboard.home"), prio=3))

    # water: behind the day's pace (09:00 to 21:00), one reminder per 2-hour slot
    w = day.water_cups()
    if w and 10 <= now.hour < 21:
        drank, goal = w
        pace = max(0.0, min(1.0, (now.hour + now.minute / 60 - 9) / 12))
        expected = int(goal * pace)
        if drank < goal and drank <= expected - 1:
            slot = now.hour - now.hour % 2
            out.append(_rule(f"water-{slot}", "water", "وقت كوباية مية",
                             f"شربت {drank} من {goal} كوبايات. المفروض توصل {expected} دلوقتي.",
                             url_for("dashboard.home"), prio=6,
                             actions=[{"id": "water_add", "label": "شربت كوباية"}]))

    # food (Nutrition)
    u = day.nf()
    if u:
        foods = day.one("SELECT COUNT(*) FROM nf_foods_log WHERE user_id=? AND date=?", day.uid, day.d) or 0
        done = day.one("SELECT food_done FROM nf_days WHERE user_id=? AND date=?", day.uid, day.d)
        if _between(now, 13.5, 15.5) and not foods:
            out.append(_rule("food-noon", "food", "أكلت إيه النهارده؟",
                             "سجّل فطارك وغداك دلوقتي وانت فاكر، عشان نحسب سعراتك صح.",
                             url_for("nutrition.food_page"), prio=6))
        if _between(now, 20.5, 22.5) and not done:
            if foods:
                kcal = round(day.one("SELECT COALESCE(SUM(kcal),0) FROM nf_foods_log WHERE user_id=? AND date=?", day.uid, day.d))
                body = f"سجلت {kcal} سعر. لو ده كل أكلك النهارده علّم «سجلت كل أكلي»."
            else:
                body = "لسه ما سجلتش أي أكل النهارده. دقيقة واحدة وتخلص."
            out.append(_rule("food-close", "food", "قفل يومك في الأكل", body, url_for("nutrition.today"), prio=5))
        # workout on planned days
        if u["workout_days"] and _between(now, 16.5, 18.5):
            today_n = day.one("SELECT COUNT(*) FROM nf_exercise_log WHERE user_id=? AND date=?", day.uid, day.d)
            week = day.one("SELECT COUNT(DISTINCT date) FROM nf_exercise_log WHERE user_id=? AND date>? AND date<=?",
                           day.uid, (now.date() - timedelta(7)).isoformat(), day.d) or 0
            if not today_n and week < u["workout_days"]:
                out.append(_rule("workout", "workout", "فاضل تمرين الأسبوع ده",
                                 f"اتمرنت {week} من {u['workout_days']} أيام. حتى 20 دقيقة النهارده بتفرق.",
                                 url_for("nutrition.workout_page"), prio=4))
        # weight
        if _between(now, 7.5, 10):
            last = day.one("SELECT MAX(date) FROM nf_days WHERE user_id=? AND weight IS NOT NULL AND date<=?", day.uid, day.d)
            gap = (now.date() - date.fromisoformat(last)).days if last else None
            if gap is None or gap >= 3:
                out.append(_rule("weight", "weight", "وزن الصبح",
                                 "اوزن نفسك قبل الفطار وسجّله، القراية دي بتظبط توقع وزنك."
                                 if gap is None else f"بقالك {gap} أيام ما وزنتش. اوزن قبل الفطار وسجّل.",
                                 url_for("nutrition.today"), prio=3))

    # steps (Nutrition or Lifestyle)
    st, goal = day.steps()
    if goal and st is not None:
        if st >= goal and 8 <= now.hour < 23:
            out.append(_rule("steps-goal", "steps", "وصلت هدف الخطوات",
                             f"{st:,} خطوة النهارده. برافو عليك!", url_for("dashboard.home"), prio=7, urgent=True))
        elif _between(now, 17.5, 19.5) and st < goal * 0.5:
            out.append(_rule("steps-evening", "steps", "خطواتك قليلة النهارده",
                             f"{st:,} من {goal:,}. مشوار 20 دقيقة يقربك حوالي 2,000 خطوة.",
                             url_for("dashboard.home"), prio=4))
        elif _between(now, 20, 22) and 0 < goal - st <= 3000:
            out.append(_rule("steps-near", "steps", "قربت توصل هدفك",
                             f"فاضلك {goal - st:,} خطوة بس.", url_for("dashboard.home"), prio=5))

    # skin care routine
    if day.has("skincare"):
        r = day.con.execute("SELECT routine FROM sk_routines2 WHERE user_id=?", (day.uid,)).fetchone()
        if r:
            for period, start, end, title in (("am", 9, 12, "روتين البشرة الصبح"), ("pm", 21.5, 23.5, "روتين البشرة بالليل")):
                if not _between(now, start, end):
                    continue
                total = _skin_steps(r["routine"], period)
                row = day.con.execute("SELECT steps FROM sk_steps_done WHERE user_id=? AND day=? AND period=?",
                                      (day.uid, day.d, period)).fetchone()
                done = len(json.loads(row["steps"])) if row else 0
                if total and done < total:
                    out.append(_rule(f"skin-{period}", "skin", title,
                                     f"عملت {done} من {total} خطوات." if done else f"{total} خطوات، دقايق وتخلص.",
                                     url_for("skincare.home"), prio=5))

    # lifestyle: bedtime, check-in, tasks
    if day.has("lifestyle"):
        prof = day.con.execute("SELECT chronotype FROM ls_lifestyle_profiles WHERE id=?", (day.uid,)).fetchone()
        bed = {"morning": 22.0, "neither": 22.75, "evening": 23.5}.get(prof["chronotype"] if prof else None, 23.0)
        wind = bed - 0.5
        if _between(now, wind, wind + 0.75):
            out.append(_rule("sleep", "sleep", "قرب ميعاد نومك",
                             "سيب الموبايل وجهّز نفسك. لو هتنام دلوقتي افتح التطبيق ودوس «هنام دلوقتي».",
                             url_for("lifestyle.home") + "#sleep", prio=6, urgent=True))
        logged = day.one("SELECT 1 FROM ls_daily_metrics WHERE user_id=? AND log_date=?", day.uid, day.d)
        if _between(now, 21, 23) and not logged:
            out.append(_rule("checkin", "checkin", "سجّل يومك",
                             "نومك ومزاجك وإنتاجيتك النهارده، عشان عاداتك وتوقعاتك تتحسب.",
                             url_for("lifestyle.home") + "#sleep", prio=4))
        if _between(now, 9, 11):
            due = day.one("SELECT COUNT(*) FROM ls_tasks WHERE user_id=? AND status='pending' AND due_date=?", day.uid, day.d) or 0
            late = day.one("SELECT COUNT(*) FROM ls_tasks WHERE user_id=? AND status='pending' AND due_date<?", day.uid, day.d) or 0
            if due or late:
                parts = ([f"{due} مهام النهارده"] if due else []) + ([f"{late} متأخرة"] if late else [])
                out.append(_rule("tasks", "tasks", "مهامك", "عندك " + " و".join(parts) + ".",
                                 url_for("lifestyle.home") + "#tasks", prio=5))

    # money
    if day.has("finance"):
        if _between(now, 10, 13):
            rows = day.con.execute("SELECT description, category, amount, due_date FROM fn_obligations WHERE user_id=? AND paid=0 "
                                   "AND due_date BETWEEN ? AND ? ORDER BY due_date",
                                   (day.uid, day.d, (now.date() + timedelta(2)).isoformat())).fetchall()
            if rows:
                first = rows[0]
                label = first["description"] or first["category"]
                when = "النهارده" if first["due_date"] == day.d else "خلال يومين"
                more = f" و{len(rows) - 1} غيره" if len(rows) > 1 else ""
                out.append(_rule("bills", "money", "التزام ميعاده قرب",
                                 f"{label}: {round(first['amount']):,} ج.م {when}{more}.",
                                 url_for("finance.home") + "#obligations", prio=6))
        if _between(now, 19, 21):
            srow = day.con.execute("SELECT monthly_budget FROM fn_settings WHERE user_id=?", (day.uid,)).fetchone()
            month = day.d[:7]
            if srow and srow["monthly_budget"]:
                spent = day.one("SELECT COALESCE(SUM(amount),0) FROM fn_transactions WHERE user_id=? AND txn_type='Expense' "
                                "AND strftime('%Y-%m', txn_date)=?", day.uid, month) or 0
                ratio = spent / srow["monthly_budget"]
                if ratio >= 0.9:
                    level = "100" if ratio >= 1 else "90"
                    out.append(_rule(f"budget-{month}-{level}", "money",
                                     "عديت ميزانية الشهر" if level == "100" else "قربت تخلص ميزانية الشهر",
                                     f"صرفت {round(spent):,} من {round(srow['monthly_budget']):,} ج.م.",
                                     url_for("finance.home"), prio=6, urgent=True))

    # health: a gentle check-up prompt (weekly if never done, monthly after)
    if day.has("health") and now.weekday() == 5 and _between(now, 11, 13):
        st = day.con.execute("SELECT history FROM hl_state WHERE user_id=?", (day.uid,)).fetchone()
        hist = json.loads(st["history"] or "[]") if st and st["history"] else []
        dates = [h.get("date") for h in hist if isinstance(h, dict) and h.get("date")]
        stale = not dates or (now.date() - date.fromisoformat(max(dates)[:10])).days >= 30
        if stale:
            out.append(_rule(f"health-{now.isocalendar()[1]}", "health", "اطمن على مؤشراتك",
                             "دقيقتين وتعرف تقدير خطر السكر والقلب والضغط من بياناتك." if not dates
                             else "بقالك شهر ما حدّثتش مؤشراتك الصحية.", url_for("health.home"), prio=2))
    return out


def _skin_steps(routine_json, period):
    try:
        from ..modules.skincare.services import _clean
        from ..modules.skincare.engine.routine import steps_for
        return len(steps_for(_clean(json.loads(routine_json) if isinstance(routine_json, str) else routine_json),
                             period.upper()))
    except Exception:  # noqa: BLE001 - a routine we cannot read means no reminder
        return 0


# ---------------------------------------------------------------- what to send now
def select(uid, now, s, sent, limit=1):
    """The rules to send at `now`, given the keys already sent today ({key: iso time}). No database writes."""
    if len(sent) >= s["max_per_day"]:
        return []
    last = max(sent.values()) if sent else None
    gap_ok = not last or (now - datetime.fromisoformat(last)) >= timedelta(minutes=s["gap_minutes"])
    picked = []
    for r in sorted(rules(Day(uid, now)), key=lambda r: -r["prio"]):
        if r["key"] in sent or not s["cats"].get(r["cat"], True):
            continue
        if in_quiet(s, now) and not (r["urgent"] and r["cat"] == "sleep"):
            continue
        if not gap_ok and not r["urgent"]:
            continue
        picked.append(r)
        if len(picked) >= limit:
            break
    return picked


def plan(uid, now=None, hours=24, step_minutes=15):
    """iPhone: iOS can't wake the app every 15 minutes like Android, so the app schedules the next day of
    notifications ahead of time. We walk the coming hours in steps with today's facts and the same limits
    (window, once per topic, quiet hours, gap, daily cap). The app plans again whenever data changes."""
    now = now or datetime.now()
    s = settings(uid)
    if not s["on"]:
        return []
    con = get_db()
    sent_by_day = {}
    for r in con.execute("SELECT day, key, sent_at FROM notify_log WHERE user_id=? AND day>=?",
                         (uid, now.date().isoformat())):
        sent_by_day.setdefault(r["day"], {})[r["key"]] = r["sent_at"]
    out, t = [], now.replace(second=0, microsecond=0) + timedelta(minutes=1)
    end = now + timedelta(hours=hours)
    while t <= end:
        sent = sent_by_day.setdefault(t.date().isoformat(), {})
        for r in select(uid, t, s, sent):
            sent[r["key"]] = t.isoformat(timespec="seconds")
            out.append({**r, "at": t.isoformat(timespec="seconds"), "day": t.date().isoformat()})
        t += timedelta(minutes=step_minutes)
    return out


def record_sent(uid, items):
    """Notifications the phone already showed: [(day, key, sent_at iso)]."""
    con = get_db()
    for day, key, at in items:
        con.execute("INSERT OR IGNORE INTO notify_log(user_id, day, key, sent_at) VALUES(?,?,?,?)", (uid, day, key, at))
    con.commit()


def due(uid, now=None, limit=1, record=True):
    """Notifications to post now for this user (already filtered by settings, quiet hours, gap and daily cap)."""
    now = now or datetime.now()
    s = settings(uid)
    if not s["on"]:
        return []
    con = get_db()
    day = now.date().isoformat()
    sent = {r["key"]: r["sent_at"] for r in con.execute("SELECT key, sent_at FROM notify_log WHERE user_id=? AND day=?", (uid, day))}
    picked = select(uid, now, s, sent, limit)
    if record:
        for r in picked:
            con.execute("INSERT OR IGNORE INTO notify_log(user_id, day, key, sent_at) VALUES(?,?,?,?)",
                        (uid, day, r["key"], now.isoformat(timespec="seconds")))
        con.execute("DELETE FROM notify_log WHERE day < ?", ((now.date() - timedelta(14)).isoformat(),))
        con.commit()
    return picked


def preview(uid, now=None):
    """Every rule that would apply right now, ignoring settings and history (settings page 'try it')."""
    return sorted(rules(Day(uid, now or datetime.now())), key=lambda r: -r["prio"])


# ---------------------------------------------------------------- actions from the notification
def act(uid, action, now=None):
    """Run a notification button. Returns a short text for the updated notification.
    `now`: when the button was pressed (the iPhone app may run it later)."""
    if action == "water_add":
        d = Day(uid, now or datetime.now())
        if d.nf():
            con = get_db()
            con.execute("INSERT INTO nf_water_log(user_id, date, ml) VALUES(?,?,?)", (uid, d.d, CUP_ML))
            con.commit()
        elif d.has("lifestyle"):
            from ..modules.lifestyle.engine import logic
            cur = logic.today_trackers(uid)["water_cups"]
            logic.sync_today_trackers(uid, water_cups=cur + 1)
        w = d.water_cups()
        return f"اتسجلت. بقوا {w[0]} من {w[1]} كوبايات." if w else "اتسجلت."
    return ""
