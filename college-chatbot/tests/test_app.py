import pytest

from app import create_app

H = {"X-Requested-With": "fetch"}


@pytest.fixture()
def client(tmp_path):
    app = create_app(str(tmp_path / "t.db"))
    app.config["TESTING"] = True
    return app.test_client()


def login(c, u, p):
    return c.post("/login", data={"username": u, "password": p})


def test_requires_login(client):
    assert client.get("/").status_code == 302
    assert client.post("/api/chat", json={"message": "hi"}, headers=H).status_code == 401


def test_bad_password(client):
    assert b"Invalid" in login(client, "23WH1A0501", "nope").data


def test_student_chat_and_dashboard(client):
    login(client, "23wh1a0501", "student123")  # roll number is case-insensitive
    r = client.post("/api/chat", json={"message": "what is the eamcet code"}, headers=H).get_json()
    assert "BVRW" in r["answer"]
    d = client.get("/api/dashboard").get_json()
    assert d["profile"]["roll"] == "23WH1A0501" and d["attendance"]["overall"] > 0
    assert client.post("/api/feedback", json={"id": r["id"], "helpful": True}, headers=H).get_json()["ok"]


def test_post_without_header_rejected(client):
    login(client, "23WH1A0501", "student123")
    assert client.post("/api/chat", json={"message": "hi"}).status_code == 400


def test_student_cannot_use_admin_api(client):
    login(client, "23WH1A0501", "student123")
    assert client.get("/api/admin/overview").status_code == 403


def test_admin_workflow(client):
    s = client.application.test_client()
    login(s, "23WH1A0501", "student123")
    tid = s.post("/api/tickets", json={"category": "leave", "description": "Medical leave 2 days"}, headers=H).get_json()["id"]
    s.post("/api/chat", json={"message": "is there a swimming pool"}, headers=H)

    login(client, "admin", "admin123")
    o = client.get("/api/admin/overview").get_json()
    assert o["stats"]["open_tickets"] == 1
    assert any("swimming" in u["question"] for u in o["unanswered"])

    client.post(f"/api/admin/tickets/{tid}", json={"status": "resolved", "note": "Approved"}, headers=H)
    uid = o["unanswered"][0]["id"]
    assert client.post("/api/admin/faqs", json={"question": "is there a swimming pool",
                       "answer": "No, the campus has no swimming pool.", "keywords": "swimming,pool",
                       "resolve_id": uid}, headers=H).status_code == 201
    client.post("/api/admin/notices", json={"title": "Holiday", "body": "College closed on Friday."}, headers=H)

    r = s.post("/api/chat", json={"message": "swimming pool available?"}, headers=H).get_json()
    assert "no swimming pool" in r["answer"]
    d = s.get("/api/dashboard").get_json()
    assert d["tickets"][0]["status"] == "resolved" and d["notices"][0]["title"] == "Holiday"
