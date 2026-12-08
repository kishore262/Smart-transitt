"""BVRITH Smart Assistant: AI-powered college chatbot and student assistance system."""
from __future__ import annotations

import os
import secrets
import threading
from functools import wraps

from flask import Flask, abort, g, jsonify, redirect, render_template, request, session, url_for
from werkzeug.security import check_password_hash

import db
from chatbot.engine import ChatEngine
from chatbot.llm import ClaudeAnswerer

TICKET_STATUSES = ("open", "in_progress", "resolved", "rejected")


def create_app(db_path: str | None = None, llm: ClaudeAnswerer | None = None) -> Flask:
    app = Flask(__name__)
    app.config["SECRET_KEY"] = os.environ.get("SECRET_KEY") or secrets.token_hex(32)
    app.config["SESSION_COOKIE_HTTPONLY"] = True
    app.config["SESSION_COOKIE_SAMESITE"] = "Lax"

    path = db_path or os.environ.get("CHATBOT_DB") or os.path.join(app.instance_path, "college.db")
    if path != ":memory:":
        os.makedirs(os.path.dirname(path), exist_ok=True)
    conn = db.connect(path)
    db.init_db(conn)
    lock = threading.Lock()  # one shared sqlite connection; serialize access
    engine = ChatEngine(conn, llm)
    app.extensions["engine"] = engine
    app.extensions["conn"] = conn

    # ---------- helpers ----------
    def current_user():
        uid = session.get("uid")
        return db.get_user_by_id(conn, uid) if uid else None

    def login_required(role=None):
        def deco(fn):
            @wraps(fn)
            def wrapper(*a, **kw):
                with lock:
                    user = current_user()
                if not user:
                    if request.path.startswith("/api/"):
                        return jsonify(error="login required"), 401
                    return redirect(url_for("login"))
                if role and user["role"] != role:
                    abort(403)
                g.user = user
                return fn(*a, **kw)
            return wrapper
        return deco

    @app.before_request
    def csrf_protect():
        # JSON APIs require a same-origin header that browsers won't send cross-site without CORS.
        if request.method == "POST" and request.path.startswith("/api/"):
            if request.headers.get("X-Requested-With") != "fetch":
                return jsonify(error="bad request"), 400

    # ---------- pages ----------
    @app.route("/login", methods=["GET", "POST"])
    def login():
        error = None
        if request.method == "POST":
            username = request.form.get("username", "").strip().upper()
            if username == "ADMIN":
                username = "admin"
            with lock:
                user = db.get_user(conn, username)
            if user and check_password_hash(user["password_hash"], request.form.get("password", "")):
                session.clear()
                session["uid"] = user["id"]
                return redirect(url_for("admin_page" if user["role"] == "admin" else "home"))
            error = "Invalid roll number or password."
        return render_template("login.html", error=error, llm=engine.llm.available)

    @app.route("/logout")
    def logout():
        session.clear()
        return redirect(url_for("login"))

    @app.route("/")
    @login_required()
    def home():
        if g.user["role"] == "admin":
            return redirect(url_for("admin_page"))
        return render_template("student.html", user=g.user, llm=engine.llm.available)

    @app.route("/admin")
    @login_required("admin")
    def admin_page():
        return render_template("admin.html", user=g.user, llm=engine.llm.available)

    # ---------- student APIs ----------
    @app.post("/api/chat")
    @login_required()
    def api_chat():
        q = (request.get_json(silent=True) or {}).get("message", "")
        if not isinstance(q, str):
            return jsonify(error="message must be text"), 400
        with lock:
            r = engine.ask(q, g.user)
        return jsonify(answer=r.answer, intent=r.intent, confidence=r.confidence, source=r.source,
                       references=r.references, id=r.log_id)

    @app.post("/api/feedback")
    @login_required()
    def api_feedback():
        data = request.get_json(silent=True) or {}
        val = 1 if data.get("helpful") else -1
        with lock:
            conn.execute("UPDATE chat_log SET feedback=? WHERE id=? AND user_id=?", (val, data.get("id"), g.user["id"]))
            conn.commit()
        return jsonify(ok=True)

    @app.get("/api/dashboard")
    @login_required("student")
    def api_dashboard():
        from datetime import date
        u = g.user
        with lock:
            att = db.attendance(conn, u["id"])
            return jsonify(
                profile={"name": u["name"], "roll": u["username"], "branch": u["branch"], "year": u["year"],
                         "section": u["section"], "bus_route": u["bus_route"], "hostel": bool(u["hostel"])},
                attendance=att,
                classes_needed=db.classes_needed(att["attended"], att["held"]),
                results=db.results(conn, u["id"]),
                today=db.timetable(conn, u, date.today().strftime("%A")),
                assignments=db.assignments(conn, u),
                fees=db.fee_status(conn, u["id"]),
                notices=db.notices(conn, 5),
                tickets=db.user_tickets(conn, u["id"]),
            )

    @app.post("/api/tickets")
    @login_required("student")
    def api_new_ticket():
        data = request.get_json(silent=True) or {}
        desc = str(data.get("description", "")).strip()
        cat = str(data.get("category", "general"))
        if not desc or len(desc) > 2000:
            return jsonify(error="description is required (max 2000 chars)"), 400
        with lock:
            tid = db.create_ticket(conn, g.user["id"], cat[:30], desc)
        return jsonify(id=tid), 201

    # ---------- admin APIs ----------
    @app.get("/api/admin/overview")
    @login_required("admin")
    def api_admin_overview():
        with lock:
            q = lambda sql, *a: conn.execute(sql, a).fetchone()[0]  # noqa: E731
            stats = {
                "students": q("SELECT COUNT(*) FROM users WHERE role='student'"),
                "chats": q("SELECT COUNT(*) FROM chat_log"),
                "unanswered": q("SELECT COUNT(*) FROM chat_log WHERE intent='unanswered'"),
                "open_tickets": q("SELECT COUNT(*) FROM tickets WHERE status IN ('open','in_progress')"),
                "helpful": q("SELECT COUNT(*) FROM chat_log WHERE feedback=1"),
                "not_helpful": q("SELECT COUNT(*) FROM chat_log WHERE feedback=-1"),
            }
            intents = [dict(r) for r in conn.execute(
                "SELECT intent, COUNT(*) n FROM chat_log GROUP BY intent ORDER BY n DESC").fetchall()]
            unanswered = [dict(r) for r in conn.execute(
                "SELECT id, question, created FROM chat_log WHERE intent='unanswered' OR feedback=-1"
                " ORDER BY id DESC LIMIT 50").fetchall()]
            tickets = [dict(r) for r in conn.execute(
                "SELECT t.*, u.username, u.name FROM tickets t JOIN users u ON u.id=t.user_id"
                " ORDER BY CASE t.status WHEN 'open' THEN 0 WHEN 'in_progress' THEN 1 ELSE 2 END, t.id DESC"
            ).fetchall()]
            return jsonify(stats=stats, intents=intents, unanswered=unanswered, tickets=tickets,
                           faqs=db.faqs(conn), notices=db.notices(conn, 50))

    @app.post("/api/admin/tickets/<int:tid>")
    @login_required("admin")
    def api_update_ticket(tid):
        data = request.get_json(silent=True) or {}
        status = data.get("status")
        if status not in TICKET_STATUSES:
            return jsonify(error="invalid status"), 400
        with lock:
            conn.execute("UPDATE tickets SET status=?, admin_note=?, updated=datetime('now') WHERE id=?",
                         (status, str(data.get("note", ""))[:500] or None, tid))
            conn.commit()
        return jsonify(ok=True)

    @app.post("/api/admin/faqs")
    @login_required("admin")
    def api_add_faq():
        d = request.get_json(silent=True) or {}
        question, answer = str(d.get("question", "")).strip(), str(d.get("answer", "")).strip()
        if not question or not answer:
            return jsonify(error="question and answer are required"), 400
        with lock:
            conn.execute("INSERT INTO faqs (topic, question, answer, keywords) VALUES (?,?,?,?)",
                         (str(d.get("topic", "")).strip() or question, question, answer, str(d.get("keywords", ""))))
            if d.get("resolve_id"):
                conn.execute("UPDATE chat_log SET intent='resolved' WHERE id=?", (d["resolve_id"],))
            conn.commit()
            engine.reload()
        return jsonify(ok=True), 201

    @app.post("/api/admin/faqs/<int:fid>/delete")
    @login_required("admin")
    def api_delete_faq(fid):
        with lock:
            conn.execute("DELETE FROM faqs WHERE id=?", (fid,))
            conn.commit()
            engine.reload()
        return jsonify(ok=True)

    @app.post("/api/admin/notices")
    @login_required("admin")
    def api_add_notice():
        d = request.get_json(silent=True) or {}
        title, body = str(d.get("title", "")).strip(), str(d.get("body", "")).strip()
        if not title or not body:
            return jsonify(error="title and body are required"), 400
        with lock:
            conn.execute("INSERT INTO notices (title, body) VALUES (?,?)", (title[:200], body[:2000]))
            conn.commit()
        return jsonify(ok=True), 201

    @app.post("/api/admin/notices/<int:nid>/delete")
    @login_required("admin")
    def api_delete_notice(nid):
        with lock:
            conn.execute("DELETE FROM notices WHERE id=?", (nid,))
            conn.commit()
        return jsonify(ok=True)

    return app


if __name__ == "__main__":
    create_app().run(host="127.0.0.1", port=int(os.environ.get("PORT", 5000)), debug=False)
