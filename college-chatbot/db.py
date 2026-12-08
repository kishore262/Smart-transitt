"""SQLite storage: users, academic records, notices, tickets, chat log, admin-added FAQs."""
from __future__ import annotations

import sqlite3
from datetime import date, timedelta

from werkzeug.security import generate_password_hash

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY,
    username TEXT UNIQUE NOT NULL,          -- roll number for students
    password_hash TEXT NOT NULL,
    name TEXT NOT NULL,
    role TEXT NOT NULL CHECK (role IN ('student','admin')),
    branch TEXT, year INTEGER, section TEXT,
    bus_route INTEGER, hostel INTEGER DEFAULT 0
);
CREATE TABLE IF NOT EXISTS subjects (
    id INTEGER PRIMARY KEY, code TEXT, name TEXT, branch TEXT, year INTEGER
);
CREATE TABLE IF NOT EXISTS attendance (
    user_id INTEGER, subject_id INTEGER, attended INTEGER, held INTEGER,
    PRIMARY KEY (user_id, subject_id)
);
CREATE TABLE IF NOT EXISTS marks (
    user_id INTEGER, semester INTEGER, subject TEXT, internal INTEGER, external INTEGER,
    grade TEXT, credits REAL
);
CREATE TABLE IF NOT EXISTS timetable (
    branch TEXT, year INTEGER, section TEXT, day TEXT, period INTEGER, start TEXT, subject TEXT, room TEXT
);
CREATE TABLE IF NOT EXISTS assignments (
    id INTEGER PRIMARY KEY, branch TEXT, year INTEGER, subject TEXT, title TEXT, due TEXT
);
CREATE TABLE IF NOT EXISTS fee_dues (
    user_id INTEGER PRIMARY KEY, total REAL, paid REAL, due_date TEXT
);
CREATE TABLE IF NOT EXISTS notices (
    id INTEGER PRIMARY KEY, title TEXT, body TEXT, audience TEXT DEFAULT 'all',
    created TEXT DEFAULT (datetime('now'))
);
CREATE TABLE IF NOT EXISTS tickets (
    id INTEGER PRIMARY KEY, user_id INTEGER, category TEXT, description TEXT,
    status TEXT DEFAULT 'open', admin_note TEXT,
    created TEXT DEFAULT (datetime('now')), updated TEXT DEFAULT (datetime('now'))
);
CREATE TABLE IF NOT EXISTS chat_log (
    id INTEGER PRIMARY KEY, user_id INTEGER, question TEXT, answer TEXT,
    intent TEXT, confidence REAL, source TEXT, feedback INTEGER,
    created TEXT DEFAULT (datetime('now'))
);
CREATE TABLE IF NOT EXISTS faqs (
    id INTEGER PRIMARY KEY, topic TEXT, question TEXT, answer TEXT, keywords TEXT,
    created TEXT DEFAULT (datetime('now'))
);
"""

GRADE_POINTS = {"O": 10, "A+": 9, "A": 8, "B+": 7, "B": 6, "C": 5, "F": 0, "Ab": 0}
DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday"]


def connect(path: str) -> sqlite3.Connection:
    conn = sqlite3.connect(path, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_db(conn: sqlite3.Connection, seed: bool = True) -> None:
    conn.executescript(SCHEMA)
    if seed and conn.execute("SELECT COUNT(*) FROM users").fetchone()[0] == 0:
        _seed(conn)
    conn.commit()


def _seed(conn: sqlite3.Connection) -> None:
    """Demo data so the app is usable out of the box. Replace with real ERP data in production."""
    users = [
        ("admin", "admin123", "Admin Office", "admin", None, None, None, None, 0),
        ("23WH1A0501", "student123", "Demo Student A", "student", "CSE", 3, "A", 1, 0),
        ("23WH1A0502", "student123", "Demo Student B", "student", "CSE", 3, "A", None, 1),
    ]
    for u, pw, name, role, br, yr, sec, route, hostel in users:
        conn.execute(
            "INSERT INTO users (username,password_hash,name,role,branch,year,section,bus_route,hostel)"
            " VALUES (?,?,?,?,?,?,?,?,?)",
            (u, generate_password_hash(pw), name, role, br, yr, sec, route, hostel),
        )

    subjects = [
        ("CS501", "Design and Analysis of Algorithms"), ("CS502", "Computer Networks"),
        ("CS503", "Machine Learning"), ("CS504", "Software Engineering"),
        ("CS505", "Compiler Design"), ("CS506", "ML Lab"),
    ]
    for code, name in subjects:
        conn.execute("INSERT INTO subjects (code,name,branch,year) VALUES (?,?,?,?)", (code, name, "CSE", 3))

    att = {2: [(38, 42), (30, 40), (35, 38), (27, 39), (33, 41), (12, 14)],
           3: [(40, 42), (36, 40), (37, 38), (35, 39), (39, 41), (14, 14)]}
    for uid, rows in att.items():
        for sid, (a, h) in enumerate(rows, start=1):
            conn.execute("INSERT INTO attendance VALUES (?,?,?,?)", (uid, sid, a, h))

    sem_marks = {
        3: [("Data Structures", "A+", 3), ("Discrete Mathematics", "A", 3), ("Digital Logic Design", "B+", 3),
            ("OOP through Java", "O", 3), ("DS Lab", "O", 1.5)],
        4: [("Operating Systems", "A", 3), ("DBMS", "A+", 3), ("Probability & Statistics", "B+", 3),
            ("Computer Organization", "A", 3), ("DBMS Lab", "O", 1.5)],
    }
    for uid in (2, 3):
        for sem, rows in sem_marks.items():
            for subj, grade, cr in rows:
                conn.execute(
                    "INSERT INTO marks VALUES (?,?,?,?,?,?,?)",
                    (uid, sem, subj, 25 + len(subj) % 10, 45 + (3 * len(subj)) % 20, grade, cr),
                )

    periods = [("09:00", 1), ("09:50", 2), ("10:50", 3), ("11:40", 4), ("13:20", 5), ("14:10", 6)]
    plan = {
        "Monday": ["DAA", "CN", "ML", "SE", "CD", "Library"],
        "Tuesday": ["CN", "ML", "DAA", "CD", "ML Lab", "ML Lab"],
        "Wednesday": ["ML", "SE", "CD", "DAA", "CN", "Sports"],
        "Thursday": ["SE", "DAA", "CN", "ML", "Mentoring", "CD"],
        "Friday": ["CD", "CN", "SE", "DAA", "Placement Training", "Placement Training"],
        "Saturday": ["ML", "DAA", "CN", "Club Activity", "", ""],
    }
    for day, subs in plan.items():
        for (start, p), s in zip(periods, subs):
            if s:
                conn.execute("INSERT INTO timetable VALUES (?,?,?,?,?,?,?,?)",
                             ("CSE", 3, "A", day, p, start, s, "Block-B 204"))

    today = date.today()
    for subj, title, days in [("Machine Learning", "Regression mini-project", 3),
                              ("Computer Networks", "Socket programming assignment", 6),
                              ("Compiler Design", "LL(1) parser problems", 10),
                              ("Software Engineering", "SRS document", 14)]:
        conn.execute("INSERT INTO assignments (branch,year,subject,title,due) VALUES (?,?,?,?,?)",
                     ("CSE", 3, subj, title, (today + timedelta(days=days)).isoformat()))

    conn.execute("INSERT INTO fee_dues VALUES (?,?,?,?)", (2, 128500, 100000, (today + timedelta(days=20)).isoformat()))
    conn.execute("INSERT INTO fee_dues VALUES (?,?,?,?)", (3, 128500, 128500, None))

    for title, body in [
        ("Mid-term examinations", "Mid-II examinations for III year begin next week. Check the exam cell notice board for the schedule."),
        ("Placement drive", "Pre-placement talk by a product company on Friday 2 PM in the seminar hall. Registration via TAP cell."),
        ("Library e-resources", "Register on KNIMBUS with your institute mail ID to access e-journals and previous question papers."),
    ]:
        conn.execute("INSERT INTO notices (title, body) VALUES (?,?)", (title, body))


# ---------- query helpers ----------

def get_user(conn, username):
    return conn.execute("SELECT * FROM users WHERE username = ?", (username,)).fetchone()


def get_user_by_id(conn, uid):
    return conn.execute("SELECT * FROM users WHERE id = ?", (uid,)).fetchone()


def attendance(conn, uid):
    rows = conn.execute(
        "SELECT s.code, s.name, a.attended, a.held FROM attendance a JOIN subjects s ON s.id = a.subject_id"
        " WHERE a.user_id = ? ORDER BY s.code", (uid,)).fetchall()
    items = [{"code": r["code"], "subject": r["name"], "attended": r["attended"], "held": r["held"],
              "percent": round(100 * r["attended"] / r["held"], 1) if r["held"] else 0.0} for r in rows]
    att = sum(i["attended"] for i in items)
    held = sum(i["held"] for i in items)
    return {"subjects": items, "overall": round(100 * att / held, 1) if held else 0.0,
            "attended": att, "held": held}


def classes_needed(attended: int, held: int, target: float = 75.0) -> int:
    """Consecutive classes to attend to reach target %."""
    if held == 0 or 100 * attended / held >= target:
        return 0
    t = target / 100
    return max(0, int(-(-(t * held - attended) // (1 - t))))  # ceil


def classes_can_skip(attended: int, held: int, target: float = 75.0) -> int:
    t = target / 100
    return max(0, int((attended - t * held) // t)) if held else 0


def results(conn, uid):
    rows = conn.execute("SELECT * FROM marks WHERE user_id = ? ORDER BY semester, subject", (uid,)).fetchall()
    sems: dict[int, list] = {}
    for r in rows:
        sems.setdefault(r["semester"], []).append(dict(r))
    out, tot_pts, tot_cr = [], 0.0, 0.0
    for sem, subs in sems.items():
        pts = sum(GRADE_POINTS.get(s["grade"], 0) * s["credits"] for s in subs)
        cr = sum(s["credits"] for s in subs)
        tot_pts += pts
        tot_cr += cr
        out.append({"semester": sem, "subjects": subs, "sgpa": round(pts / cr, 2) if cr else 0})
    return {"semesters": out, "cgpa": round(tot_pts / tot_cr, 2) if tot_cr else 0}


def timetable(conn, user, day: str | None = None):
    q = "SELECT day, period, start, subject, room FROM timetable WHERE branch=? AND year=? AND section=?"
    args = [user["branch"], user["year"], user["section"]]
    if day:
        q += " AND day = ?"
        args.append(day)
    q += " ORDER BY CASE day " + " ".join(f"WHEN '{d}' THEN {i}" for i, d in enumerate(DAYS)) + " END, period"
    return [dict(r) for r in conn.execute(q, args).fetchall()]


def assignments(conn, user):
    rows = conn.execute("SELECT subject, title, due FROM assignments WHERE branch=? AND year=? AND due >= ?"
                        " ORDER BY due", (user["branch"], user["year"], date.today().isoformat())).fetchall()
    return [dict(r) for r in rows]


def fee_status(conn, uid):
    r = conn.execute("SELECT * FROM fee_dues WHERE user_id = ?", (uid,)).fetchone()
    if not r:
        return None
    return {"total": r["total"], "paid": r["paid"], "balance": r["total"] - r["paid"], "due_date": r["due_date"]}


def notices(conn, limit=10):
    return [dict(r) for r in conn.execute("SELECT * FROM notices ORDER BY id DESC LIMIT ?", (limit,)).fetchall()]


def create_ticket(conn, uid, category, description):
    cur = conn.execute("INSERT INTO tickets (user_id, category, description) VALUES (?,?,?)",
                       (uid, category, description))
    conn.commit()
    return cur.lastrowid


def user_tickets(conn, uid):
    return [dict(r) for r in conn.execute(
        "SELECT * FROM tickets WHERE user_id = ? ORDER BY id DESC", (uid,)).fetchall()]


def log_chat(conn, uid, question, answer, intent, confidence, source):
    cur = conn.execute("INSERT INTO chat_log (user_id,question,answer,intent,confidence,source) VALUES (?,?,?,?,?,?)",
                       (uid, question, answer, intent, confidence, source))
    conn.commit()
    return cur.lastrowid


def recent_history(conn, uid, n=4):
    rows = conn.execute("SELECT question, answer FROM chat_log WHERE user_id = ? ORDER BY id DESC LIMIT ?",
                        (uid, n)).fetchall()
    return [dict(r) for r in reversed(rows)]


def faqs(conn):
    return [dict(r) for r in conn.execute("SELECT * FROM faqs ORDER BY id").fetchall()]
