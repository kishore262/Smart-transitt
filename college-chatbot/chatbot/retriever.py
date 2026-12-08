"""Lightweight TF-IDF retriever over the college knowledge base (no external deps)."""
from __future__ import annotations

import math
import re
from collections import Counter
from dataclasses import dataclass, field

STOPWORDS = set("""
a an the is are was were be been am i me my we our you your it its of in on at to for from by with
and or not no do does did can could would should will shall may might what which who whom whose how
when why this that these those there here about tell please give show any some much many is'
there's whats what's ok hi hello hey kindly want know need get have has had also if so than then just
""".split())

SYNONYMS = {
    "canteen": "cafeteria", "cafetaria": "cafeteria", "eapcet": "eamcet", "counseling": "counselling",
    "bus": "transport", "buses": "transport", "csm": "aiml", "fees": "fee", "hostels": "hostel",
    "placed": "placement", "placements": "placement", "salary": "package", "lpa": "package",
    "seats": "intake", "seat": "intake", "branches": "branch", "courses": "course",
    "programmes": "program", "programme": "program", "programs": "program", "head": "hod", "hods": "hod",
}


def _stem(tok: str) -> str:
    for suf in ("ing", "ies", "es", "s"):
        if len(tok) > 4 and tok.endswith(suf):
            return tok[: -len(suf)] + ("y" if suf == "ies" else "")
    return tok


def tokenize(text: str) -> list[str]:
    # "IT" the department, not the pronoun: capitalised, or right after of/in/for/dept/branch/hod.
    text = re.sub(r"\bIT\b", " itdept ", text)
    text = re.sub(r"\b(of|in|for|dept|department|branch|hod)\s+it\b", r"\1 itdept", text, flags=re.I)
    toks = re.findall(r"[a-z0-9][a-z0-9.&+-]*", text.lower())
    out = []
    for t in toks:
        t = t.strip(".-")
        t = t.replace("b.tech", "btech").replace("m.tech", "mtech").replace("ph.d", "phd")
        if not t or t in STOPWORDS:
            continue
        t = SYNONYMS.get(t, t)
        out.append(_stem(t))
    return out


TITLE_WEIGHT = 0.35  # share of the score from the title field
SHORT_WEB_WORDS = 30  # crawled passages shorter than this are scored down proportionally


@dataclass
class Doc:
    id: str
    topic: str
    answer: str
    source: str = ""
    questions: list[str] = field(default_factory=list)
    keywords: list[str] = field(default_factory=list)
    kind: str = "curated"     # "curated" (hand-checked KB / admin FAQ) or "web" (crawled site passage)

    def index_text(self) -> str:
        # Questions and keywords are weighted by repetition; the answer adds recall.
        return " ".join([self.topic] * 2 + self.questions * 2 + self.keywords * 3 + [self.answer])


@dataclass
class Hit:
    doc: Doc
    score: float


class Retriever:
    def __init__(self, docs: list[Doc]):
        self.docs = docs
        self._build()

    def _build(self) -> None:
        self.tfs = [Counter(tokenize(d.index_text())) for d in self.docs]
        # A short "title field" (topic, address words, curated questions) scored separately, so that
        # what a page is *about* counts, not just how often a word appears in its body.
        title_tfs = [Counter(tokenize(" ".join([d.topic] + d.keywords + d.questions))) for d in self.docs]
        n = len(self.docs)
        df = Counter()
        for tf in self.tfs:
            df.update(tf.keys())
        self.idf = {t: math.log((1 + n) / (1 + c)) + 1 for t, c in df.items()}
        self.vecs = [self._weigh(tf) for tf in self.tfs]
        self.title_vecs = [self._weigh(tf) for tf in title_tfs]

    def _weigh(self, tf: Counter) -> dict[str, float]:
        vec = {t: (1 + math.log(c)) * self.idf.get(t, 0.0) for t, c in tf.items()}
        norm = math.sqrt(sum(v * v for v in vec.values())) or 1.0
        return {t: v / norm for t, v in vec.items()}

    def search(self, query: str, k: int = 3, kind: str | None = None) -> list[Hit]:
        q = self._weigh(Counter(tokenize(query)))
        hits = []
        for doc, vec, tvec in zip(self.docs, self.vecs, self.title_vecs):
            if kind and doc.kind != kind:
                continue
            body = sum(w * vec.get(t, 0.0) for t, w in q.items())
            title = sum(w * tvec.get(t, 0.0) for t, w in q.items())
            s = TITLE_WEIGHT * title + (1 - TITLE_WEIGHT) * body
            if doc.kind == "web":  # a 5-word link label shouldn't outrank real content
                s *= min(1.0, len(doc.answer.split()) / SHORT_WEB_WORDS)
            if s > 0:
                hits.append(Hit(doc, s))
        hits.sort(key=lambda h: h.score, reverse=True)
        return hits[:k]
