"""Orchestrates intent detection, retrieval and answer generation."""
from __future__ import annotations

import json
import os
from dataclasses import dataclass

import db
from . import intents
from .llm import ClaudeAnswerer
from .retriever import Doc, Retriever

KB_PATH = os.path.join(os.path.dirname(os.path.dirname(__file__)), "data", "knowledge_base.json")

# Retrieval scores are cosine similarities in [0, 1].
ANSWER_THRESHOLD = 0.18   # below this, the offline fallback admits it doesn't know
CONTEXT_THRESHOLD = 0.08  # passages above this are shown to Claude

FALLBACK_REPLY = ("Sorry, I don't have that information yet. I've noted your question for the admin team. "
                  "Meanwhile you can call the college office at +91 40 4241 7773 or visit "
                  "bvrithyderabad.edu.in, or say 'raise a request: <your question>'.")


@dataclass
class Reply:
    answer: str
    intent: str
    confidence: float
    source: str           # "records", "claude", "knowledge_base" or "none"
    references: list[dict]
    log_id: int | None = None


def load_kb_docs(conn=None) -> list[Doc]:
    with open(KB_PATH, encoding="utf-8") as f:
        data = json.load(f)
    docs = [Doc(id=e["id"], topic=e["topic"], answer=e["answer"], source=e.get("source", ""),
                questions=e.get("questions", []), keywords=e.get("keywords", [])) for e in data["entries"]]
    if conn is not None:
        for fq in db.faqs(conn):
            docs.append(Doc(id=f"faq-{fq['id']}", topic=fq["topic"] or fq["question"], answer=fq["answer"],
                            source="Admin FAQ", questions=[fq["question"]],
                            keywords=(fq["keywords"] or "").replace(",", " ").split()))
    return docs


class ChatEngine:
    def __init__(self, conn, llm: ClaudeAnswerer | None = None):
        self.conn = conn
        self.llm = llm if llm is not None else ClaudeAnswerer()
        self.reload()

    def reload(self) -> None:
        """Rebuild the index (call after admins add FAQs)."""
        self.retriever = Retriever(load_kb_docs(self.conn))

    def ask(self, question: str, user) -> Reply:
        question = question.strip()[:1000]
        if not question:
            return Reply("Please type a question.", "empty", 0.0, "none", [])

        intent = intents.detect(question)
        is_student = user is not None and user["role"] == "student"
        if intent and (is_student or intent in ("greeting", "thanks")):
            ans = intents.handle(intent, question, self.conn, user)
            if ans:
                return self._log(user, question, Reply(ans, intent, 1.0, "records", []))

        hits = self.retriever.search(question, k=3)
        top = hits[0].score if hits else 0.0
        refs = [{"topic": h.doc.topic, "source": h.doc.source} for h in hits if h.score >= CONTEXT_THRESHOLD]

        if self.llm.available:
            passages = [{"topic": h.doc.topic, "answer": h.doc.answer, "source": h.doc.source}
                        for h in hits if h.score >= CONTEXT_THRESHOLD]
            snapshot = intents.student_snapshot(self.conn, user) if is_student else None
            history = db.recent_history(self.conn, user["id"]) if user else []
            ans = self.llm.answer(question, passages, snapshot, history)
            if ans:
                # Keep low-retrieval questions visible to admins even when Claude handled them.
                kind = "kb" if top >= ANSWER_THRESHOLD else "unanswered"
                return self._log(user, question, Reply(ans, kind, round(top, 3), "claude", refs))

        if hits and top >= ANSWER_THRESHOLD:
            best = hits[0].doc
            ans = best.answer
            if len(hits) > 1 and hits[1].score >= 0.8 * top:
                ans += f"\n\nRelated: you can also ask about *{hits[1].doc.topic.lower()}*."
            return self._log(user, question, Reply(ans, "kb", round(top, 3), "knowledge_base", refs[:1]))

        return self._log(user, question, Reply(FALLBACK_REPLY, "unanswered", round(top, 3), "none", []))

    def _log(self, user, question: str, reply: Reply) -> Reply:
        reply.log_id = db.log_chat(self.conn, user["id"] if user else None, question, reply.answer,
                                   reply.intent, reply.confidence, reply.source)
        return reply
