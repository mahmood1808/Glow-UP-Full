"""One central SQLite database for the whole platform.

* Core tables (users, profiles, goals, preferences, module settings, onboarding, activity) live here.
* Every module owns its own tables with a short prefix (nf_, hl_, sk_, fn_, ls_) and registers its
  schema through the module registry, so modules never touch each other's tables directly.
* Schema changes are additive: CREATE TABLE IF NOT EXISTS + `add_columns` for new columns.
  Nothing is ever dropped on start-up, so updating the code never deletes user data.
* A dated copy of the database is kept every day (last N days) in <data>/backups.
"""
import shutil
import os
import sqlite3
from datetime import date
from pathlib import Path

from flask import current_app, g

CORE_SCHEMA = """
CREATE TABLE IF NOT EXISTS users(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  username TEXT UNIQUE NOT NULL,
  password_hash TEXT NOT NULL,
  display_name TEXT NOT NULL,
  created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
  last_login TEXT,
  onboarded INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS user_profiles(
  user_id INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
  age INTEGER, gender TEXT, height_cm REAL, weight_kg REAL, activity_level TEXT,
  updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS user_goals(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  goal_key TEXT NOT NULL,
  created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
  UNIQUE(user_id, goal_key));
CREATE TABLE IF NOT EXISTS user_preferences(
  user_id INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
  theme TEXT NOT NULL DEFAULT 'auto',
  data TEXT NOT NULL DEFAULT '{}');
CREATE TABLE IF NOT EXISTS module_settings(
  user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  module TEXT NOT NULL,
  enabled INTEGER NOT NULL DEFAULT 1,
  setup_done INTEGER NOT NULL DEFAULT 0,
  settings TEXT NOT NULL DEFAULT '{}',
  updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY(user_id, module));
CREATE TABLE IF NOT EXISTS onboarding_responses(
  user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  step TEXT NOT NULL,
  question TEXT NOT NULL,
  answer TEXT,
  created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY(user_id, step, question));
CREATE TABLE IF NOT EXISTS activity_log(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  module TEXT NOT NULL,
  icon TEXT,
  text TEXT NOT NULL,
  link TEXT,
  created_at TEXT NOT NULL DEFAULT (datetime('now','localtime')));
CREATE INDEX IF NOT EXISTS ix_activity_user ON activity_log(user_id, id DESC);
CREATE TABLE IF NOT EXISTS notify_log(
  user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  day TEXT NOT NULL,
  key TEXT NOT NULL,
  sent_at TEXT NOT NULL,
  PRIMARY KEY(user_id, day, key));
CREATE TABLE IF NOT EXISTS schema_info(
  module TEXT PRIMARY KEY, version INTEGER NOT NULL, updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);
"""


def connect(path):
    con = sqlite3.connect(path, timeout=15)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys = ON")
    return con


def get_db():
    """Connection for the current request (opened once, closed at teardown)."""
    if "db" not in g:
        g.db = connect(current_app.config["DATABASE"])
    return g.db


def close_db(_=None):
    con = g.pop("db", None)
    if con is not None:
        con.close()


def columns(con, table):
    return {r["name"] for r in con.execute(f"PRAGMA table_info({table})")}


def add_columns(con, table, specs):
    """Additive migration: add each (column, type) that is missing."""
    have = columns(con, table)
    for column, kind in specs:
        if column not in have:
            con.execute(f"ALTER TABLE {table} ADD COLUMN {column} {kind}")


def set_version(con, module, version):
    con.execute("INSERT INTO schema_info(module, version) VALUES(?,?) ON CONFLICT(module) DO UPDATE "
                "SET version=excluded.version, updated_at=CURRENT_TIMESTAMP", (module, version))


def daily_backup(path, keep=7):
    src = Path(path)
    if not src.exists() or src.stat().st_size == 0:
        return
    folder = src.parent / "backups"
    folder.mkdir(exist_ok=True)
    target = folder / f"{src.stem}-{date.today().isoformat()}.db"
    if not target.exists():
        # sqlite backup API: consistent copy even if another process has the file open
        with sqlite3.connect(src) as source, sqlite3.connect(target) as dest:
            source.backup(dest)
    for old in sorted(folder.glob(f"{src.stem}-*.db"))[:-keep]:
        old.unlink(missing_ok=True)


def init_app(app, modules):
    """Create/upgrade every table. Safe to run on every start."""
    Path(app.config["DATABASE"]).parent.mkdir(parents=True, exist_ok=True)
    if not app.config.get("TESTING"):
        try:
            daily_backup(app.config["DATABASE"], app.config.get("BACKUP_DAYS", 7))
        except (OSError, sqlite3.Error) as e:          # a failed backup must never stop the app
            app.logger.warning("Backup skipped: %s", e)
    con = connect(app.config["DATABASE"])
    try:
        # WAL needs shared memory, which the iPhone build (Python in WebAssembly) does not have
        con.execute(f"PRAGMA journal_mode = {os.environ.get('GLOWUP_JOURNAL', 'WAL')}")
        con.executescript(CORE_SCHEMA)
        set_version(con, "core", 1)
        for module in modules:
            if module.init_schema:
                module.init_schema(con)
                set_version(con, module.key, module.schema_version)
        con.commit()
    finally:
        con.close()
    app.teardown_appcontext(close_db)


def copy_file(src, dst):
    shutil.copy2(src, dst)
