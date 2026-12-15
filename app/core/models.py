"""Core data access: users, shared profile, goals, preferences, module settings, onboarding answers,
activity feed. Modules read the shared profile through these functions (never through SQL)."""
import json

from werkzeug.security import check_password_hash, generate_password_hash

from .database import get_db

GENDERS = {"male": "ذكر", "female": "أنثى"}
ACTIVITY_LEVELS = {
    "low": ("قليل الحركة", "شغل مكتبي ومشي قليل"),
    "light": ("نشاط خفيف", "مشي أو رياضة خفيفة 1-3 مرات في الأسبوع"),
    "moderate": ("نشاط متوسط", "رياضة 3-5 مرات في الأسبوع"),
    "high": ("نشاط عالي", "رياضة شبه يومية أو شغل بمجهود بدني"),
}
GENERAL_GOALS = {
    "weight": ("أظبط وزني", "scale"),
    "fitness": ("ألعب رياضة بانتظام", "dumbbell"),
    "eat": ("آكل أكل صحي", "bowl"),
    "health": ("أطمن على صحتي", "heart"),
    "skin": ("أهتم ببشرتي", "drop"),
    "money": ("أنظم فلوسي وأدخر", "wallet"),
    "sleep": ("أنام أحسن", "moon"),
    "focus": ("أبقى منتج ومنظم أكتر", "target"),
    "habits": ("أبني عادات يومية", "check"),
}


# ------------------------------------------------------------------ users
def create_user(username, password, display_name):
    con = get_db()
    cur = con.execute("INSERT INTO users(username, password_hash, display_name) VALUES(?,?,?)",
                      (username, generate_password_hash(password, method="pbkdf2:sha256"), display_name))
    uid = cur.lastrowid
    con.execute("INSERT INTO user_profiles(user_id) VALUES(?)", (uid,))
    con.execute("INSERT INTO user_preferences(user_id) VALUES(?)", (uid,))
    con.commit()
    return uid


def user_by_id(uid):
    return get_db().execute("SELECT * FROM users WHERE id=?", (uid,)).fetchone()


def user_by_username(username):
    return get_db().execute("SELECT * FROM users WHERE username=?", (username,)).fetchone()


def verify_password(user, password):
    return bool(user) and check_password_hash(user["password_hash"], password)


def set_password(uid, password):
    get_db().execute("UPDATE users SET password_hash=? WHERE id=?",
                     (generate_password_hash(password, method="pbkdf2:sha256"), uid))
    get_db().commit()


def touch_login(uid):
    get_db().execute("UPDATE users SET last_login=datetime('now','localtime') WHERE id=?", (uid,))
    get_db().commit()


def update_user(uid, **fields):
    allowed = {"display_name", "onboarded"}
    con = get_db()
    for key, value in fields.items():
        if key in allowed:
            con.execute(f"UPDATE users SET {key}=? WHERE id=?", (value, uid))
    con.commit()


def delete_user(uid, module_cleanups=()):
    con = get_db()
    for cleanup in module_cleanups:
        cleanup(con, uid)
    con.execute("DELETE FROM users WHERE id=?", (uid,))
    con.commit()


# ------------------------------------------------------------------ shared profile
PROFILE_FIELDS = ("age", "gender", "height_cm", "weight_kg", "activity_level")


def profile(uid):
    row = get_db().execute("SELECT * FROM user_profiles WHERE user_id=?", (uid,)).fetchone()
    return dict(row) if row else {k: None for k in PROFILE_FIELDS}


def update_profile(uid, **fields):
    """Partial update; modules call this to share what they learn (e.g. a new weight)."""
    fields = {k: v for k, v in fields.items() if k in PROFILE_FIELDS}
    if not fields:
        return
    con = get_db()
    con.execute("INSERT OR IGNORE INTO user_profiles(user_id) VALUES(?)", (uid,))
    con.execute("UPDATE user_profiles SET " + ",".join(f"{k}=?" for k in fields)
                + ", updated_at=CURRENT_TIMESTAMP WHERE user_id=?", (*fields.values(), uid))
    con.commit()


# ------------------------------------------------------------------ goals
def goals(uid):
    return [r["goal_key"] for r in get_db().execute(
        "SELECT goal_key FROM user_goals WHERE user_id=? ORDER BY id", (uid,))]


def set_goals(uid, keys):
    con = get_db()
    con.execute("DELETE FROM user_goals WHERE user_id=?", (uid,))
    for key in keys:
        if key in GENERAL_GOALS:
            con.execute("INSERT OR IGNORE INTO user_goals(user_id, goal_key) VALUES(?,?)", (uid, key))
    con.commit()


# ------------------------------------------------------------------ preferences
def preferences(uid):
    row = get_db().execute("SELECT * FROM user_preferences WHERE user_id=?", (uid,)).fetchone()
    if not row:
        return {"theme": "auto", "data": {}}
    return {"theme": row["theme"], "data": json.loads(row["data"] or "{}")}


def set_preference(uid, theme=None, **data):
    con = get_db()
    con.execute("INSERT OR IGNORE INTO user_preferences(user_id) VALUES(?)", (uid,))
    if theme in ("auto", "light", "dark"):
        con.execute("UPDATE user_preferences SET theme=? WHERE user_id=?", (theme, uid))
    if data:
        merged = {**preferences(uid)["data"], **data}
        con.execute("UPDATE user_preferences SET data=? WHERE user_id=?",
                    (json.dumps(merged, ensure_ascii=False), uid))
    con.commit()


# ------------------------------------------------------------------ module settings
def module_state(uid, module):
    row = get_db().execute("SELECT * FROM module_settings WHERE user_id=? AND module=?",
                           (uid, module)).fetchone()
    if not row:
        return {"enabled": False, "setup_done": False, "settings": {}, "known": False}
    return {"enabled": bool(row["enabled"]), "setup_done": bool(row["setup_done"]),
            "settings": json.loads(row["settings"] or "{}"), "known": True}


def enabled_modules(uid):
    return {r["module"] for r in get_db().execute(
        "SELECT module FROM module_settings WHERE user_id=? AND enabled=1", (uid,))}


def set_module(uid, module, enabled=None, setup_done=None, **settings):
    con = get_db()
    con.execute("INSERT OR IGNORE INTO module_settings(user_id, module, enabled) VALUES(?,?,0)", (uid, module))
    if enabled is not None:
        con.execute("UPDATE module_settings SET enabled=?, updated_at=CURRENT_TIMESTAMP "
                    "WHERE user_id=? AND module=?", (int(enabled), uid, module))
    if setup_done is not None:
        con.execute("UPDATE module_settings SET setup_done=?, updated_at=CURRENT_TIMESTAMP "
                    "WHERE user_id=? AND module=?", (int(setup_done), uid, module))
    if settings:
        merged = {**module_state(uid, module)["settings"], **settings}
        con.execute("UPDATE module_settings SET settings=? WHERE user_id=? AND module=?",
                    (json.dumps(merged, ensure_ascii=False), uid, module))
    con.commit()


# ------------------------------------------------------------------ onboarding answers
def save_answers(uid, step, answers):
    con = get_db()
    for question, answer in answers.items():
        con.execute("INSERT INTO onboarding_responses(user_id, step, question, answer) VALUES(?,?,?,?) "
                    "ON CONFLICT(user_id, step, question) DO UPDATE SET answer=excluded.answer",
                    (uid, step, question, json.dumps(answer, ensure_ascii=False)))
    con.commit()


def answers(uid, step=None):
    sql, args = "SELECT * FROM onboarding_responses WHERE user_id=?", [uid]
    if step:
        sql += " AND step=?"
        args.append(step)
    return {(r["step"], r["question"]): json.loads(r["answer"]) for r in get_db().execute(sql, args)}


# ------------------------------------------------------------------ activity feed
def record(uid, module, text, icon=None, link=None):
    con = get_db()
    con.execute("INSERT INTO activity_log(user_id, module, icon, text, link) VALUES(?,?,?,?,?)",
                (uid, module, icon, text[:200], link))
    # keep the feed small
    con.execute("DELETE FROM activity_log WHERE user_id=? AND id NOT IN "
                "(SELECT id FROM activity_log WHERE user_id=? ORDER BY id DESC LIMIT 300)", (uid, uid))
    con.commit()


def recent_activity(uid, limit=8):
    return [dict(r) for r in get_db().execute(
        "SELECT * FROM activity_log WHERE user_id=? ORDER BY id DESC LIMIT ?", (uid, limit))]
