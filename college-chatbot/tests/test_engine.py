import pytest

import db
from chatbot import intents
from chatbot import engine as engine_mod
from chatbot.engine import ChatEngine, excerpt
from chatbot.retriever import tokenize


@pytest.fixture()
def env():
    conn = db.connect(":memory:")
    db.init_db(conn)
    return conn, ChatEngine(conn), db.get_user(conn, "23WH1A0501")


@pytest.mark.parametrize("question, expected_id", [
    ("what is the eamcet code", "college_code"),
    ("fee structure for cse", "fees"),
    ("is there a hostel?", "hostel"),
    ("bus from miyapur", "transport_route1"),
    ("highest package in placements", "placements"),
    ("who is the principal", "principal"),
    ("naac grade", "accreditation"),
    ("documents required for admission", "documents"),
    ("how many seats in cse", "intake"),
    ("where is the college located", "contact"),
    ("is there a canteen", "cafeteria"),
    ("tell me about aiml branch", "aiml"),
    ("what clubs are there", "clubs"),
    ("library e-journals access", "library"),
])
def test_retrieval_top_hit(env, question, expected_id):
    _, engine, _ = env
    hits = engine.retriever.search(question, kind="curated")
    assert hits and hits[0].doc.id == expected_id


@pytest.mark.parametrize("text, intent", [
    ("what is my attendance", "attendance"),
    ("how many classes can I skip", "attendance"),
    ("my cgpa", "results"),
    ("show my marks", "results"),
    ("today's classes", "timetable"),
    ("timetable for monday", "timetable"),
    ("any assignments due", "assignments"),
    ("do I have pending fees", "fee_due"),
    ("raise a request for bonafide certificate", "ticket"),
    ("status of my requests", "my_tickets"),
    ("latest notices", "notices"),
    ("hello", "greeting"),
    ("fee structure", None),       # general -> knowledge base
    ("naac grade", None),          # 'grade' alone is not a personal question
    ("what is the R22 attendance requirement", None),  # a rules question, not the student's own
    ("attendance", "attendance"),
])
def test_intent_detection(text, intent):
    assert intents.detect(text) == intent


def test_personal_answers_use_records(env):
    conn, engine, user = env
    r = engine.ask("what is my attendance", user)
    assert r.source == "records" and "81.8%" in r.answer
    r = engine.ask("do I have pending fees", user)
    assert "28,500" in r.answer


def test_ticket_flow(env):
    conn, engine, user = env
    r = engine.ask("raise a request for bonafide certificate for internship", user)
    assert r.intent == "ticket"
    t = db.user_tickets(conn, user["id"])[0]
    assert t["category"] == "certificate" and "bonafide" in t["description"]
    assert "#%d" % t["id"] in engine.ask("status of my requests", user).answer


def test_unknown_question_is_logged_for_admin(env):
    conn, engine, user = env
    r = engine.ask("what is the capital of france", user)
    assert r.source == "none" and r.intent == "unanswered"
    row = conn.execute("SELECT intent FROM chat_log WHERE id=?", (r.log_id,)).fetchone()
    assert row["intent"] == "unanswered"


def test_admin_faq_is_searchable_after_reload(env):
    conn, engine, user = env
    conn.execute("INSERT INTO faqs (topic, question, answer, keywords) VALUES (?,?,?,?)",
                 ("Hackathon", "when is the annual hackathon", "The hackathon is in March.", "hackathon"))
    engine.reload()
    r = engine.ask("when is the hackathon", user)
    assert r.answer.startswith("The hackathon is in March.")


def test_attendance_math():
    assert db.classes_needed(60, 100) == 60      # (60+60)/(100+60) = 75%
    assert db.classes_needed(80, 100) == 0
    assert db.classes_can_skip(90, 100) == 20    # 90/120 = 75%


def test_tokenize_normalises():
    assert "btech" in tokenize("B.Tech courses")
    assert "transport" in tokenize("bus")


class FakeLLM:
    available = True

    def __init__(self):
        self.calls = []

    def answer(self, question, passages, student, history):
        self.calls.append((question, passages, student, history))
        return "LLM says hi"


def test_llm_receives_grounding_and_student_context(env):
    conn, _, user = env
    fake = FakeLLM()
    engine = ChatEngine(conn, fake)
    r = engine.ask("what is the fee for ece and is my fee pending?", user)
    # Personal fee intent wins for an explicit personal question
    assert r.source == "records"
    r = engine.ask("tell me about hostel safety", user)
    assert r.source == "claude" and r.answer == "LLM says hi"
    q, passages, student, history = fake.calls[-1]
    assert {"Hostel", "Campus security and safety"} & {p["topic"] for p in passages}
    assert "23WH1A0501" in student


def test_website_passages_answer_when_no_curated_match(env, tmp_path, monkeypatch):
    import json
    corpus = tmp_path / "c.json"
    corpus.write_text(json.dumps({"passages": [
        {"id": "p0", "url": "https://bvrithyderabad.edu.in/drone-lab/", "title": "Drone Technology Laboratory",
         "text": "The Drone Technology Laboratory trains students in UAV assembly, flight control and "
                 "aerial imaging. It has 12 quadcopters and a flight simulator."}]}))
    monkeypatch.setattr(engine_mod, "CORPUS_PATH", str(corpus))
    conn, _, user = env
    e = ChatEngine(conn)
    r = e.ask("how many quadcopters in the drone lab", user)
    assert r.source == "website" and "12 quadcopters" in r.answer
    assert r.references[0]["source"] == "https://bvrithyderabad.edu.in/drone-lab/"
    # curated answers still win for core questions
    assert e.ask("what is the eamcet code", user).source == "knowledge_base"


def test_excerpt_centres_on_relevant_sentence():
    text = " ".join(f"Filler sentence number {i} about nothing much." for i in range(30))
    text += " The hostel mess serves breakfast at 7:30 AM. " + text
    out = excerpt(text, "hostel breakfast time", limit=200)
    assert "breakfast at 7:30" in out and len(out) <= 210


def test_web_labels_use_department_from_address():
    from chatbot.engine import url_words, web_label
    u = "https://bvrithyderabad.edu.in/electronics-and-communication-engineering/about-hod/"
    assert web_label(u, "About HOD") == "ECE · About HOD"
    assert "ece" in url_words(u) and "hod" in url_words(u)
    assert url_words("https://bvrithyderabad.edu.in/wp-content/uploads/2025/07/x.pdf") == []
