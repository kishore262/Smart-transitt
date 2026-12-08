"""Rule-based detection of personal student-assistance intents, answered from the student's own records."""
from __future__ import annotations

import re
from datetime import date, datetime, timedelta

import db

# Order matters: first match wins.
INTENT_PATTERNS: list[tuple[str, str]] = [
    ("greeting", r"^\s*(hi+|hello+|hey+|good (morning|afternoon|evening)|namaste)\b[\s!.]*$"),
    ("thanks", r"^\s*(thanks|thank you|thx|ok thanks|great thanks)\b"),
    ("ticket", r"\b(raise|create|open|file|submit|lodge)\b.*\b(ticket|complaint|request|grievance|leave)\b"
               r"|\b(apply|applying)\b.*\b(leave|bonafide|certificate)\b"),
    ("my_tickets", r"\b(my|status of( my)?)\s+(tickets?|requests?|complaints?)\b"),
    ("attendance", r"\b(my|i|me|am i)\b.*\battendance\b|\battendance\b.*\b(my|i|me)\b|^\s*attendance\s*\??$"
                   r"|\bbunk|\bskip\b.*\bclass|\bclasses? (can i )?(miss|skip)"),
    ("results", r"\b(cgpa|sgpa|gpa)\b|\b(my|i|me)\b.*\b(grades?|marks|results?|scores?)\b"),
    ("timetable", r"\b(time ?table|schedule|classes?|periods?)\b.*\b(today|tomorrow|monday|tuesday|wednesday|"
                  r"thursday|friday|saturday|week|next)\b|\b(today|tomorrow)'?s? (classes|timetable|schedule)\b"
                  r"|\bnext (class|period)\b|\bmy (time ?table|classes)\b"),
    ("assignments", r"\b(assignments?|deadlines?|submissions?|homework|due)\b"),
    ("fee_due", r"\b(my|pending|balance|due|outstanding)\b.*\bfees?\b|\bfees?\b.*\b(due|pending|balance|paid)\b"),
    ("notices", r"\b(notices?|announcements?|circulars?|news|updates?)\b"),
    ("my_bus", r"\bmy (bus|route)\b|\bwhich bus\b.*\bme\b"),
]

TICKET_CATEGORIES = {
    "leave": r"\bleave\b",
    "certificate": r"\b(bonafide|certificate|tc|transcript)\b",
    "hostel": r"\bhostel|warden|mess\b",
    "transport": r"\bbus|transport\b",
    "fee": r"\bfee|payment|scholarship\b",
    "academic": r"\bexam|marks|attendance|revaluation|faculty|class\b",
}


def detect(text: str) -> str | None:
    t = text.lower()
    # A general question about fees/hostel/etc. without a personal pronoun is a knowledge-base question.
    for name, pat in INTENT_PATTERNS:
        if re.search(pat, t):
            if name == "fee_due" and not re.search(r"\b(my|i|me|pending|balance|outstanding|paid)\b", t):
                continue
            if name == "assignments" and re.search(r"\bfee", t):
                continue
            return name
    return None


def ticket_category(text: str) -> str:
    t = text.lower()
    for cat, pat in TICKET_CATEGORIES.items():
        if re.search(pat, t):
            return cat
    return "general"


def _day_from_text(t: str) -> str | None:
    t = t.lower()
    for d in db.DAYS:
        if d.lower() in t:
            return d
    if "tomorrow" in t:
        return (date.today() + timedelta(days=1)).strftime("%A")
    if "today" in t or "next class" in t or "next period" in t:
        return date.today().strftime("%A")
    return None


def handle(intent: str, text: str, conn, user) -> str:
    """Return a ready answer for a personal intent. `user` is a sqlite Row for a student."""
    uid = user["id"]
    first = user["name"].split()[0]

    if intent == "greeting":
        return (f"Hi {first}! I'm the BVRITH assistant. Ask me about admissions, fees, placements, hostel, "
                "buses or the library, or about your own attendance, results, timetable, assignments and requests.")
    if intent == "thanks":
        return "You're welcome! Anything else I can help with?"

    if intent == "attendance":
        a = db.attendance(conn, uid)
        if not a["subjects"]:
            return "I couldn't find attendance records for you yet."
        lines = [f"Your overall attendance is **{a['overall']}%** ({a['attended']}/{a['held']} classes)."]
        low = [s for s in a["subjects"] if s["percent"] < 75]
        for s in a["subjects"]:
            flag = " ⚠️" if s["percent"] < 75 else ""
            lines.append(f"- {s['subject']}: {s['percent']}% ({s['attended']}/{s['held']}){flag}")
        need = db.classes_needed(a["attended"], a["held"])
        if need:
            lines.append(f"You need to attend the next **{need}** classes in a row to reach 75% overall.")
        else:
            lines.append(f"You can miss up to {db.classes_can_skip(a['attended'], a['held'])} classes and stay at "
                         "or above 75% overall.")
        if low:
            lines.append("Subjects marked ⚠️ are below 75%. 75% is the usual minimum to sit the end-semester "
                         "exams; please confirm the exact rule with your department.")
        return "\n".join(lines)

    if intent == "results":
        r = db.results(conn, uid)
        if not r["semesters"]:
            return "No results are available for you yet."
        lines = [f"Your CGPA is **{r['cgpa']}**."]
        for s in r["semesters"]:
            subs = ", ".join(f"{x['subject']} ({x['grade']})" for x in s["subjects"])
            lines.append(f"- Semester {s['semester']}: SGPA {s['sgpa']}. {subs}")
        return "\n".join(lines)

    if intent == "timetable":
        day = _day_from_text(text)
        rows = db.timetable(conn, user, day)
        if not rows:
            return f"No classes are scheduled{(' on ' + day) if day else ''}."
        if day:
            if "next class" in text.lower() or "next period" in text.lower():
                now = datetime.now().strftime("%H:%M")
                upcoming = [r for r in rows if r["start"] > now]
                if not upcoming:
                    return "You have no more classes today."
                r = upcoming[0]
                return f"Your next class is **{r['subject']}** at {r['start']} in {r['room']}."
            body = "\n".join(f"- P{r['period']} {r['start']}: {r['subject']} ({r['room']})" for r in rows)
            return f"Your classes on {day}:\n{body}"
        by_day: dict[str, list[str]] = {}
        for r in rows:
            by_day.setdefault(r["day"], []).append(r["subject"])
        return "Your weekly timetable:\n" + "\n".join(f"- {d}: {', '.join(s)}" for d, s in by_day.items())

    if intent == "assignments":
        items = db.assignments(conn, user)
        if not items:
            return "You have no upcoming assignment deadlines. 🎉"
        today = date.today()
        lines = ["Upcoming deadlines:"]
        for a in items:
            days = (date.fromisoformat(a["due"]) - today).days
            when = "today" if days == 0 else f"in {days} day{'s' if days != 1 else ''}"
            lines.append(f"- {a['subject']}: {a['title']}, due {a['due']} ({when})")
        return "\n".join(lines)

    if intent == "fee_due":
        f = db.fee_status(conn, uid)
        if not f:
            return "I couldn't find a fee record for you. Please contact the accounts office."
        if f["balance"] <= 0:
            return f"Your fees are fully paid (₹{f['paid']:,.0f}). No dues pending."
        return (f"Fee status: total ₹{f['total']:,.0f}, paid ₹{f['paid']:,.0f}, **balance ₹{f['balance']:,.0f}**"
                f" due by {f['due_date']}. Contact the accounts office for payment options.")

    if intent == "notices":
        ns = db.notices(conn, 5)
        if not ns:
            return "There are no notices right now."
        return "Latest notices:\n" + "\n".join(f"- **{n['title']}**: {n['body']}" for n in ns)

    if intent == "my_bus":
        if not user["bus_route"]:
            return ("You are not registered for college transport. The college runs 15 GPS-tracked bus routes; "
                    "ask me 'bus routes' for the list, or contact the transport in-charge.")
        return (f"You're registered on **Route {user['bus_route']}**. Ask 'route {user['bus_route']} timings' "
                "for the stops and timings.")

    if intent == "ticket":
        desc = re.sub(r"^\s*(please\s+)?(raise|create|open|file|submit|lodge)\s+(a\s+)?(ticket|complaint|request)"
                      r"\s*(for|about|:|-)?\s*", "", text, flags=re.I).strip() or text
        cat = ticket_category(text)
        tid = db.create_ticket(conn, uid, cat, desc)
        return (f"I've raised request **#{tid}** (category: {cat}). The admin office will review it; "
                "ask 'status of my requests' to track it.")

    if intent == "my_tickets":
        ts = db.user_tickets(conn, uid)
        if not ts:
            return "You have no requests yet. Say e.g. 'raise a request for a bonafide certificate'."
        return "Your requests:\n" + "\n".join(
            f"- #{t['id']} [{t['category']}] {t['description'][:60]}: **{t['status']}**"
            + (f" (note: {t['admin_note']})" if t["admin_note"] else "") for t in ts[:8])

    return ""


def student_snapshot(conn, user) -> str:
    """Compact personal context handed to the LLM so it can answer mixed questions."""
    a = db.attendance(conn, user["id"])
    r = db.results(conn, user["id"])
    f = db.fee_status(conn, user["id"])
    asg = db.assignments(conn, user)[:3]
    return (
        f"Name: {user['name']}; Roll: {user['username']}; Branch: {user['branch']}; Year: {user['year']}; "
        f"Section: {user['section']}; Hostel: {'yes' if user['hostel'] else 'no'}; "
        f"Bus route: {user['bus_route'] or 'none'}\n"
        f"Overall attendance: {a['overall']}%; CGPA: {r['cgpa']}\n"
        f"Fee balance: {('₹%.0f due %s' % (f['balance'], f['due_date'])) if f and f['balance'] > 0 else 'nil'}\n"
        f"Upcoming deadlines: {'; '.join(x['subject'] + ' - ' + x['title'] + ' (' + x['due'] + ')' for x in asg) or 'none'}"
    )
