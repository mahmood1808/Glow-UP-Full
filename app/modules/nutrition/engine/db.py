"""Nutrition & Fitness tables (from glowup_v18), stored in the central GlowUp database with the nf_ prefix.

nf_users holds the fitness profile; its id IS the GlowUp user id (one row per user), so all the
original queries ("WHERE id=?", "user_id=?") keep working unchanged.
"""
from ....core.database import add_columns, get_db

SCHEMA = """
CREATE TABLE IF NOT EXISTS nf_users(
  id INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
  age INTEGER, sex TEXT, height_cm REAL, weight REAL,
  goal TEXT, kcal_target INTEGER, water_target INTEGER, steps_target INTEGER,
  workout_days INTEGER, reminder TEXT, goal_weight REAL, goal_start REAL,
  phone_steps_since TEXT, participant TEXT,
  day_start INTEGER NOT NULL DEFAULT 0, day_current TEXT);
CREATE TABLE IF NOT EXISTS nf_days(
  user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE, date TEXT NOT NULL,
  weight REAL, steps INTEGER, food_done INTEGER NOT NULL DEFAULT 0,
  steps_auto INTEGER NOT NULL DEFAULT 0,
  PRIMARY KEY(user_id, date));
CREATE TABLE IF NOT EXISTS nf_foods_log(
  id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE, date TEXT NOT NULL,
  name TEXT, amount REAL, unit TEXT, kcal REAL, protein REAL, fat REAL, carbs REAL,
  sugar REAL, fiber REAL, meal TEXT);
CREATE INDEX IF NOT EXISTS ix_nf_foods_day ON nf_foods_log(user_id, date);
CREATE TABLE IF NOT EXISTS nf_custom_foods(
  id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  name TEXT NOT NULL, kcal REAL NOT NULL, unit TEXT NOT NULL,
  protein REAL, carbs REAL, fat REAL);
CREATE TABLE IF NOT EXISTS nf_food_prefs(
  user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE, name TEXT NOT NULL, pref TEXT NOT NULL,
  PRIMARY KEY(user_id, name));
CREATE TABLE IF NOT EXISTS nf_water_log(
  id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE, date TEXT NOT NULL,
  ml INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS nf_exercise_log(
  id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE, date TEXT NOT NULL,
  name TEXT NOT NULL, amount REAL NOT NULL, unit TEXT NOT NULL,
  sets INTEGER, reps INTEGER, load REAL, kcal REAL, minutes REAL, intensity TEXT);
CREATE TABLE IF NOT EXISTS nf_routines(
  id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE, name TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS nf_routine_items(
  id INTEGER PRIMARY KEY, routine_id INTEGER NOT NULL REFERENCES nf_routines(id) ON DELETE CASCADE,
  name TEXT NOT NULL, sets INTEGER, reps INTEGER, load REAL, minutes REAL, intensity TEXT);
CREATE TABLE IF NOT EXISTS nf_meals(
  id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE, name TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS nf_meal_items(
  id INTEGER PRIMARY KEY, meal_id INTEGER NOT NULL REFERENCES nf_meals(id) ON DELETE CASCADE,
  name TEXT, amount REAL, unit TEXT, kcal REAL, protein REAL, fat REAL, carbs REAL,
  sugar REAL, fiber REAL);
CREATE TABLE IF NOT EXISTS nf_predictions(
  user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE, made_on TEXT NOT NULL,
  baseline REAL NOT NULL, predicted REAL NOT NULL, method TEXT NOT NULL,
  PRIMARY KEY(user_id, made_on));
"""


def get():
    return get_db()


def init(con):
    con.executescript(SCHEMA)
    # future columns go here (additive only), e.g. add_columns(con, "nf_users", [("x", "REAL")])
    add_columns(con, "nf_foods_log", [("meal", "TEXT")])
