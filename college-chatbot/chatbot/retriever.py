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
    "programmes": "program", "programme": "program", "programs": "program",
}


def _stem(tok: str) -> str:
    for suf in ("ing", "ies", "es", "s"):
        if len(tok) > 4 and tok.endswith(suf):
            return tok[: -len(suf)] + ("y" if suf == "ies" else "")
    return tok


def tokenize(text: str) -> list[str]:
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
        n = len(self.docs)
        df = Counter()
        for tf in self.tfs:
            df.update(tf.keys())
        self.idf = {t: math.log((1 + n) / (1 + c)) + 1 for t, c in df.items()}
        self.vecs = [self._weigh(tf) for tf in self.tfs]

    def _weigh(self, tf: Counter) -> dict[str, float]:
        vec = {t: (1 + math.log(c)) * self.idf.get(t, 0.0) for t, c in tf.items()}
        norm = math.sqrt(sum(v * v for v in vec.values())) or 1.0
        return {t: v / norm for t, v in vec.items()}

    def search(self, query: str, k: int = 3, kind: str | None = None) -> list[Hit]:
        q = self._weigh(Counter(tokenize(query)))
        hits = []
        for doc, vec in zip(self.docs, self.vecs):
            if kind and doc.kind != kind:
                continue
            s = sum(w * vec.get(t, 0.0) for t, w in q.items())
            if s > 0:
                hits.append(Hit(doc, s))
        hits.sort(key=lambda h: h.score, reverse=True)
        return hits[:k]
