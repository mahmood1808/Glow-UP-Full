"""(GlowUp: tables carry the sk_ prefix; accounts belong to the platform.)
Accounts, saved profile/routine, per-step daily check-ins (SQLite) + statistics.

A day's morning (or night) score = steps ticked / steps in the routine  (0..1),
so a half-done routine counts as 50 %, not as "done" or "not done".
"""
import json
import sqlite3
from datetime import date, timedelta

SCHEMA = """
CREATE TABLE IF NOT EXISTS sk_profiles(
  user_id INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE, profile TEXT NOT NULL,
  owned TEXT NOT NULL DEFAULT '{}', checks TEXT NOT NULL DEFAULT '[]');
CREATE TABLE IF NOT EXISTS sk_routines2(
  user_id INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE, routine TEXT NOT NULL, start_date TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS sk_steps_done(
  user_id INTEGER NOT NULL, day TEXT NOT NULL, period TEXT NOT NULL, steps TEXT NOT NULL DEFAULT '[]',
  PRIMARY KEY(user_id, day, period));
CREATE TABLE IF NOT EXISTS sk_ratings(
  user_id INTEGER NOT NULL, day TEXT NOT NULL, rating INTEGER NOT NULL, PRIMARY KEY(user_id, day));
"""


def connect(path):
    con = sqlite3.connect(path)
    con.row_factory = sqlite3.Row
    con.executescript(SCHEMA)
    return con


# ---------------------------------------------------------------- profile / products / routine
def save_profile(con, uid, profile):
    con.execute("INSERT INTO sk_profiles(user_id,profile) VALUES(?,?) ON CONFLICT(user_id) DO UPDATE SET profile=excluded.profile",
                (uid, json.dumps(profile)))
    con.commit()


def save_owned(con, uid, owned, checks):
    con.execute("UPDATE sk_profiles SET owned=?, checks=? WHERE user_id=?", (json.dumps(owned), json.dumps(checks), uid))
    con.commit()


def get_profile(con, uid):
    r = con.execute("SELECT * FROM sk_profiles WHERE user_id=?", (uid,)).fetchone()
    return None if not r else dict(profile=json.loads(r["profile"]), owned=json.loads(r["owned"]),
                                   checks=json.loads(r["checks"]))


def save_routine(con, uid, routine, today):
    row = con.execute("SELECT start_date FROM sk_routines2 WHERE user_id=?", (uid,)).fetchone()
    start = row["start_date"] if row else today.isoformat()      # start date is kept when the routine is rebuilt
    con.execute("REPLACE INTO sk_routines2(user_id,routine,start_date) VALUES(?,?,?)",
                (uid, json.dumps(routine), start))
    con.commit()


def get_routine(con, uid):
    r = con.execute("SELECT * FROM sk_routines2 WHERE user_id=?", (uid,)).fetchone()
    return None if not r else dict(routine=json.loads(r["routine"]), start=date.fromisoformat(r["start_date"]))


# ---------------------------------------------------------------- check-ins
def done_steps(con, uid, day, period):
    r = con.execute("SELECT steps FROM sk_steps_done WHERE user_id=? AND day=? AND period=?",
                    (uid, day.isoformat(), period)).fetchone()
    return set(json.loads(r["steps"])) if r else set()


def toggle_step(con, uid, day, period, step_key):
    s = done_steps(con, uid, day, period)
    s ^= {step_key}
    con.execute("REPLACE INTO sk_steps_done(user_id,day,period,steps) VALUES(?,?,?,?)",
                (uid, day.isoformat(), period, json.dumps(sorted(s))))
    con.commit()


def set_rating(con, uid, day, rating):
    con.execute("REPLACE INTO sk_ratings(user_id,day,rating) VALUES(?,?,?)", (uid, day.isoformat(), rating))
    con.commit()


def get_checkins(con, uid, totals):
    """-> {date: {am: 0..1, pm: 0..1, rating, am_done:[keys], pm_done:[keys]}}.
    totals = {"AM": {step keys}, "PM": {step keys}} of the CURRENT routine."""
    ck = {}
    for r in con.execute("SELECT * FROM sk_steps_done WHERE user_id=?", (uid,)):
        d = date.fromisoformat(r["day"])
        per = r["period"]
        valid = set(json.loads(r["steps"])) & totals[per.upper()]
        c = ck.setdefault(d, dict(am=0.0, pm=0.0, rating=None, am_done=[], pm_done=[]))
        c[per] = len(valid) / len(totals[per.upper()]) if totals[per.upper()] else 0.0
        c[per + "_done"] = sorted(valid)
    for r in con.execute("SELECT * FROM sk_ratings WHERE user_id=?", (uid,)):
        ck.setdefault(date.fromisoformat(r["day"]), dict(am=0.0, pm=0.0, rating=None, am_done=[], pm_done=[]))["rating"] = r["rating"]
    return ck


# ---------------------------------------------------------------- statistics
def _val(c):
    return ((c or {}).get("am", 0) + (c or {}).get("pm", 0)) / 2


def _avg(ck, start, today, n, key=None):
    first = max(start, today - timedelta(days=n - 1))
    days = [first + timedelta(d) for d in range((today - first).days + 1)]
    vals = [_val(ck.get(d)) if key is None else (ck.get(d) or {}).get(key, 0) for d in days]
    return round(100 * sum(vals) / len(vals))


def stats(ck, start, today, grid_days=14, streak_threshold=0.8):
    n_days = (today - start).days + 1
    monday = max(today - timedelta(days=today.weekday()), start)
    wdays = (today - monday).days + 1

    ok = lambda d: _val(ck.get(d)) >= streak_threshold
    streak, d = 0, (today if ok(today) else today - timedelta(days=1))      # today is still in progress
    while d >= start and ok(d):
        streak += 1
        d -= timedelta(days=1)
    best = run = 0
    for k in range(n_days):
        run = run + 1 if ok(start + timedelta(k)) else 0
        best = max(best, run)

    grid = []
    for k in range(grid_days - 1, -1, -1):
        d = today - timedelta(days=k)
        c = ck.get(d) or {}
        grid.append(dict(day=d, pct=round(100 * _val(c)), am=round(100 * c.get("am", 0)), pm=round(100 * c.get("pm", 0)),
                         rating=c.get("rating"), active=d >= start, is_today=d == today))

    weeks = []                     # average skin rating, last 4 weeks (newest last)
    for k in range(3, -1, -1):
        end = today - timedelta(days=7 * k)
        rs = [(ck.get(end - timedelta(d)) or {}).get("rating") for d in range(7)]
        rs = [r for r in rs if r]
        weeks.append(dict(end=end, start=end - timedelta(days=6), avg=round(sum(rs) / len(rs), 1) if rs else None))

    return dict(
        days_since_start=n_days,
        week_am=_avg(ck, start, today, wdays, "am"), week_pm=_avg(ck, start, today, wdays, "pm"),
        week_all=_avg(ck, start, today, wdays),
        adh7=_avg(ck, start, today, 7), adh30=_avg(ck, start, today, 30), adh_all=_avg(ck, start, today, max(n_days, 1)),
        all_am=_avg(ck, start, today, max(n_days, 1), "am"), all_pm=_avg(ck, start, today, max(n_days, 1), "pm"),
        streak=streak, best_streak=best, grid=grid, rating_weeks=weeks,
    )
