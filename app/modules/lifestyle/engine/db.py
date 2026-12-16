"""Lifestyle tables (from Mind Garden) in the central GlowUp database, prefixed with ls_.

q() / ex() keep the original helper signatures, so logic.py is unchanged; they use the request's
shared connection instead of opening a new file connection per query.
"""
from ....core.database import get_db

SCHEMA = """
CREATE TABLE IF NOT EXISTS ls_lifestyle_profiles (
    id INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
    name TEXT NOT NULL, age INTEGER, gender TEXT, occupation TEXT, chronotype TEXT,
    created_at TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS ls_sleep_logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    log_date TEXT NOT NULL, bedtime TEXT, sleep_hours REAL NOT NULL,
    UNIQUE(user_id, log_date));
CREATE TABLE IF NOT EXISTS ls_daily_metrics (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    log_date TEXT NOT NULL, screen_time_hours REAL NOT NULL, steps INTEGER NOT NULL,
    exercise_minutes INTEGER NOT NULL, caffeine_mg INTEGER NOT NULL, mood_score REAL NOT NULL,
    productivity_rating INTEGER NOT NULL,
    water_cups INTEGER NOT NULL DEFAULT 0, note TEXT,
    UNIQUE(user_id, log_date));
CREATE TABLE IF NOT EXISTS ls_daily_trackers (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    log_date TEXT NOT NULL, water_cups INTEGER NOT NULL DEFAULT 0, note TEXT,
    workout_minutes INTEGER NOT NULL DEFAULT 0,
    UNIQUE(user_id, log_date));
CREATE TABLE IF NOT EXISTS ls_habits (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    name TEXT NOT NULL, kind TEXT NOT NULL DEFAULT 'manual', auto_key TEXT,
    active INTEGER NOT NULL DEFAULT 1, created_at TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS ls_habit_logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    habit_id INTEGER NOT NULL REFERENCES ls_habits(id) ON DELETE CASCADE,
    user_id INTEGER NOT NULL, log_date TEXT NOT NULL, completed INTEGER NOT NULL,
    UNIQUE(habit_id, log_date));
CREATE TABLE IF NOT EXISTS ls_tasks (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    title TEXT NOT NULL, due_date TEXT, priority TEXT NOT NULL DEFAULT 'medium',
    status TEXT NOT NULL DEFAULT 'pending', created_at TEXT DEFAULT CURRENT_TIMESTAMP, completed_at TEXT);
CREATE TABLE IF NOT EXISTS ls_task_logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    task_id INTEGER NOT NULL REFERENCES ls_tasks(id) ON DELETE CASCADE,
    user_id INTEGER NOT NULL, action TEXT NOT NULL, note TEXT, created_at TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS ls_personal_goals (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    title TEXT NOT NULL, target_value REAL NOT NULL, unit TEXT, start_value REAL NOT NULL DEFAULT 0,
    start_date TEXT NOT NULL, deadline TEXT NOT NULL, created_at TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS ls_goal_progress (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    goal_id INTEGER NOT NULL REFERENCES ls_personal_goals(id) ON DELETE CASCADE,
    log_date TEXT NOT NULL, value REAL NOT NULL,
    UNIQUE(goal_id, log_date));
CREATE TABLE IF NOT EXISTS ls_lifestyle_predictions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    kind TEXT NOT NULL, input_json TEXT, output_json TEXT, created_at TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS ls_productivity_reports (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    week_start TEXT NOT NULL, report_json TEXT NOT NULL, created_at TEXT DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(user_id, week_start));
"""


def init(con):
    from ....core.database import add_columns
    con.executescript(SCHEMA)
    # Mind Garden update: water cups + daily note on the daily log (older databases get the columns added)
    add_columns(con, "ls_daily_metrics", [("water_cups", "INTEGER NOT NULL DEFAULT 0"), ("note", "TEXT")])


class _SharedConn:
    """get_conn() for code written against a private connection: same request connection, close() is a no-op."""
    def __init__(self, con):
        self._con = con

    def execute(self, *a):
        return self._con.execute(*a)

    def commit(self):
        self._con.commit()

    def rollback(self):
        self._con.rollback()

    def close(self):
        pass


def get_conn():
    return _SharedConn(get_db())


def q(sql, args=(), one=False):
    """Run a SELECT and return a list of dicts (or one dict / None)."""
    rows = [dict(r) for r in get_db().execute(sql, args).fetchall()]
    if one:
        return rows[0] if rows else None
    return rows


def ex(sql, args=()):
    """Run an INSERT/UPDATE/DELETE, commit, and return the last row id."""
    con = get_db()
    cur = con.execute(sql, args)
    con.commit()
    return cur.lastrowid
