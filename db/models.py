import sqlite3, json, time
import config

SCHEMA = """
CREATE TABLE IF NOT EXISTS courses(id TEXT PRIMARY KEY, name TEXT, demo INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS items(id TEXT PRIMARY KEY, course_id TEXT, title TEXT, topic TEXT, created TEXT, due TEXT, update_time TEXT, status TEXT, week INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS questions(id TEXT PRIMARY KEY, course_id TEXT, topic TEXT, data TEXT, created REAL, reported INTEGER DEFAULT 0, last_asked REAL);
CREATE TABLE IF NOT EXISTS attempts(id INTEGER PRIMARY KEY AUTOINCREMENT, question_id TEXT, answer TEXT, correct TEXT, confidence TEXT, grade_reason TEXT, ts REAL);
CREATE TABLE IF NOT EXISTS topic_mastery(topic TEXT, course_id TEXT, score REAL DEFAULT 50, leitner_box INTEGER DEFAULT 1, next_review REAL DEFAULT 0, misconceptions INTEGER DEFAULT 0, attempts INTEGER DEFAULT 0, PRIMARY KEY(topic, course_id));
CREATE TABLE IF NOT EXISTS feedback(id INTEGER PRIMARY KEY AUTOINCREMENT, question_id TEXT, note TEXT, ts REAL);
CREATE TABLE IF NOT EXISTS cache(key TEXT PRIMARY KEY, value TEXT, created REAL);
"""

# columns added after the first version: kind (material/assignment/quiz/announcement), state (submission state),
# link (open in Classroom), detail (what was read / why not), ver (sync pipeline version)
_NEW_ITEM_COLS = {"kind": "TEXT", "state": "TEXT", "link": "TEXT", "detail": "TEXT", "ver": "INTEGER"}
_migrated = False

def conn():
    global _migrated
    c = sqlite3.connect(config.DB_PATH)
    c.row_factory = sqlite3.Row
    if not _migrated:
        c.executescript(SCHEMA)
        have = {r[1] for r in c.execute("PRAGMA table_info(items)")}
        for col, typ in _NEW_ITEM_COLS.items():
            if col not in have:
                c.execute(f"ALTER TABLE items ADD COLUMN {col} {typ}")
        c.commit()
        _migrated = True
    return c

def upsert_item(**f):
    cols = ",".join(f)
    x(f"INSERT OR REPLACE INTO items({cols}) VALUES({','.join('?' * len(f))})", tuple(f.values()))

def q(sql, args=()):
    with conn() as c:
        return [dict(r) for r in c.execute(sql, args).fetchall()]

def x(sql, args=()):
    c = conn()
    try:
        with c:
            c.execute(sql, args)
    finally:
        c.close()

def cache_get(key):
    r = q("SELECT value FROM cache WHERE key=?", (key,))
    return json.loads(r[0]["value"]) if r else None

def cache_set(key, val):
    x("INSERT OR REPLACE INTO cache VALUES(?,?,?)", (key, json.dumps(val), time.time()))

def reset_all():
    c = conn()
    with c:
        for t in ("courses", "items", "questions", "attempts", "topic_mastery", "feedback", "cache"):
            c.execute(f"DELETE FROM {t}")
    c.close()
