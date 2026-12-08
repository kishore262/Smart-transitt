"""Orchestrates intent detection, retrieval and answer generation."""
from __future__ import annotations

import json
import os
from dataclasses import dataclass

import db
from . import intents
from .llm import ClaudeAnswerer
from .retriever import Doc, Retriever

DATA_DIR = os.path.join(os.path.dirname(os.path.dirname(__file__)), "data")
KB_PATH = os.path.join(DATA_DIR, "knowledge_base.json")
CORPUS_PATH = os.path.join(DATA_DIR, "site_corpus.json")  # built by tools/crawl_site.py

# Retrieval scores are cosine similarities in [0, 1].
ANSWER_THRESHOLD = 0.18   # curated answer accepted offline at or above this
WEB_THRESHOLD = 0.20      # crawled-page passage accepted offline at or above this
CONTEXT_THRESHOLD = 0.08  # passages above this are shown to Claude

FALLBACK_REPLY = ("Sorry, I don't have that information yet. I've noted your question for the admin team. "
                  "Meanwhile you can call the college office at +91 40 4241 7773 or visit "
                  "bvrithyderabad.edu.in, or say 'raise a request: <your question>'.")


@dataclass
class Reply:
    answer: str
    intent: str
    confidence: float
    source: str           # "records", "claude", "knowledge_base", "website" or "none"
    references: list[dict]
    log_id: int | None = None


def load_corpus_docs(path: str | None = None) -> list[Doc]:
    """Passages crawled from the whole college website (pages and PDFs)."""
    path = path or CORPUS_PATH
    if not os.path.exists(path):
        return []
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    from html import unescape
    return [Doc(id=p["id"], topic=web_label(p["url"], unescape(p["title"])), answer=unescape(p["text"]),
                source=p["url"], kind="web",
                keywords=url_words(p["url"])) for p in data.get("passages", [])]


DEPT_SHORT = {
    "computer-science-engineering": "CSE", "computer-science-and-engineering": "CSE",
    "cse-artificial-intelligence-and-machine-learning": "CSE (AI&ML)", "information-technology": "IT",
    "electronics-and-communication-engineering": "ECE", "electrical-and-electronics-engineering": "EEE",
    "basic-sciences-and-humanities": "BS&H",
}


DEPT_ALIASES = {"IT": ["itdept"], "CSE (AI&ML)": ["aiml", "csm", "ai", "ml"], "BS&H": ["bs&h", "bsh"]}


def url_words(url: str) -> list[str]:
    """Words from a page's address, e.g. .../electronics-and-communication-engineering/about-hod/."""
    import re
    path = url.split("://", 1)[-1].split("/", 1)[-1]
    if path.startswith("wp-content/"):
        return []
    words = re.split(r"[-_/.]+", path.lower())
    for seg, short in DEPT_SHORT.items():
        if seg in path:
            words += DEPT_ALIASES.get(short, [short.lower().split()[0]])
    return [w for w in words if w and not w.isdigit() and w not in ("html", "php")]


def web_label(url: str, title: str) -> str:
    """Readable topic, prefixed with the department when the address shows one ("ECE · About HOD")."""
    for seg, short in DEPT_SHORT.items():
        if f"/{seg}/" in url and short.lower() not in title.lower():
            return f"{short} · {title}"
    return title


def excerpt(text: str, question: str, limit: int = 550) -> str:
    """The most relevant few sentences of a long crawled passage."""
    import re
    from .retriever import tokenize
    sents = [x.strip() for x in re.split(r"(?<=[.!?])\s+|\s\|\s", text) if x.strip()]
    if len(text) <= limit or len(sents) < 2:
        return text if len(text) <= limit else text[:limit].rsplit(" ", 1)[0] + "…"
    q = set(tokenize(question))
    best = max(range(len(sents)), key=lambda i: len(q & set(tokenize(sents[i]))))
    lo = hi = best
    out = sents[best]
    while True:
        grew = False
        if hi + 1 < len(sents) and len(out) + len(sents[hi + 1]) < limit:
            hi += 1
            out = out + " " + sents[hi]
            grew = True
        if lo > 0 and len(out) + len(sents[lo - 1]) < limit:
            lo -= 1
            out = sents[lo] + " " + out
            grew = True
        if not grew:
            break
    return ("… " if lo > 0 else "") + out + (" …" if hi < len(sents) - 1 else "")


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


def _prefer_page_opening(hits):
    """If the best page also matched through its first passage (which usually names the person or
    states the main fact), lead with that passage."""
    if not hits:
        return hits
    top = hits[0]
    same = [h for h in hits if h.doc.source == top.doc.source and h.score >= 0.8 * top.score]
    first = min(same, key=lambda h: int(h.doc.id.lstrip("p") or 0) if h.doc.id.lstrip("p").isdigit() else 0)
    return [first] + [h for h in hits if h is not first]


def _refs(hits) -> list[dict]:
    seen, out = set(), []
    for h in hits:
        if h.doc.source not in seen:
            seen.add(h.doc.source)
            out.append({"topic": h.doc.topic, "source": h.doc.source})
    return out[:3]


class ChatEngine:
    def __init__(self, conn, llm: ClaudeAnswerer | None = None):
        self.conn = conn
        self.llm = llm if llm is not None else ClaudeAnswerer()
        self.reload()

    def reload(self) -> None:
        """Rebuild the index (call after admins add FAQs)."""
        self.retriever = Retriever(load_kb_docs(self.conn) + load_corpus_docs())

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

        curated = self.retriever.search(question, k=3, kind="curated")
        web = _prefer_page_opening(self.retriever.search(question, k=10, kind="web"))[:4]
        c_top = curated[0].score if curated else 0.0
        w_top = web[0].score if web else 0.0
        top = max(c_top, w_top)
        context = [h for h in curated + web if h.score >= CONTEXT_THRESHOLD]
        context.sort(key=lambda h: h.score, reverse=True)
        refs = _refs(context)

        if self.llm.available:
            passages = [{"topic": h.doc.topic, "answer": h.doc.answer, "source": h.doc.source} for h in context[:6]]
            snapshot = intents.student_snapshot(self.conn, user) if is_student else None
            history = db.recent_history(self.conn, user["id"]) if user else []
            ans = self.llm.answer(question, passages, snapshot, history)
            if ans:
                # Keep low-retrieval questions visible to admins even when Claude handled them.
                kind = "kb" if c_top >= ANSWER_THRESHOLD or w_top >= WEB_THRESHOLD else "unanswered"
                return self._log(user, question, Reply(ans, kind, round(top, 3), "claude", refs))

        # Offline: prefer the hand-checked answer unless a website passage is clearly more relevant.
        if c_top >= ANSWER_THRESHOLD and (w_top < WEB_THRESHOLD or c_top >= 0.75 * w_top):
            best = curated[0].doc
            ans = best.answer
            if len(curated) > 1 and curated[1].score >= 0.8 * c_top:
                ans += f"\n\nRelated: you can also ask about *{curated[1].doc.topic.lower()}*."
            more = web[:1] if w_top >= WEB_THRESHOLD else []  # e.g. the syllabus PDF behind a general answer
            return self._log(user, question, Reply(ans, "kb", round(c_top, 3), "knowledge_base",
                                                   _refs(curated[:1] + more)))
        if w_top >= WEB_THRESHOLD:
            best = web[0].doc
            ans = f"From the college website (*{best.topic}*):\n\n{excerpt(best.answer, question)}"
            return self._log(user, question, Reply(ans, "kb", round(w_top, 3), "website", _refs(web[:1])))

        return self._log(user, question, Reply(FALLBACK_REPLY, "unanswered", round(top, 3), "none", []))

    def _log(self, user, question: str, reply: Reply) -> Reply:
        reply.log_id = db.log_chat(self.conn, user["id"] if user else None, question, reply.answer,
                                   reply.intent, reply.confidence, reply.source)
        return reply
