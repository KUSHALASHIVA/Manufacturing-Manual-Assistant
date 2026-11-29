"""Hybrid retrieval: dense vectors + TF-IDF fused with reciprocal-rank fusion.
Machine isolation is enforced three times: store filter, candidate set, final assert."""
import re
from dataclasses import dataclass, field

import numpy as np

RRF_K = 60


@dataclass
class PassageRec:
    id: int
    machine_id: str
    manual_id: int
    document_id: str
    revision: str
    page: int
    heading: str
    text: str


@dataclass
class Hit:
    rec: PassageRec
    score: float = 0.0
    dense: float = 0.0
    lexical: float = 0.0

    @property
    def relevance(self):
        return max(self.dense, self.lexical)


def passage_text(r: PassageRec) -> str:
    return f"{r.heading}. {r.text}" if r.heading else r.text


def lexical_scores(question, recs):
    from sklearn.feature_extraction.text import TfidfVectorizer
    docs = [passage_text(r) + " " + r.document_id for r in recs]
    try:
        vec = TfidfVectorizer(sublinear_tf=True, ngram_range=(1, 2), stop_words="english")
        mat = vec.fit_transform(docs)
        q = vec.transform([question])
    except ValueError:  # empty vocabulary
        return {}
    sims = (mat @ q.T).toarray().ravel()
    return {r.id: float(s) for r, s in zip(recs, sims) if s > 0}


CODE_RE = re.compile(r"\b[A-Za-z]{1,3}-?\d{1,4}\b")


def retrieve(question, machine_id, recs, embedder, store, k=8, min_per_doc=0.12):
    """recs: ALL current passages of the selected machine. Returns [Hit] best-first."""
    by_id = {r.id: r for r in recs if r.machine_id == machine_id}
    if not by_id:
        return []
    qv = embedder.embed([question])[0]
    dense = {pid: s for pid, s in store.search(qv, machine_id, k * 3) if pid in by_id}
    lex = lexical_scores(question, list(by_id.values()))

    fused = {}
    for ranking in (sorted(dense, key=dense.get, reverse=True), sorted(lex, key=lex.get, reverse=True)):
        for rank, pid in enumerate(ranking):
            fused[pid] = fused.get(pid, 0.0) + 1.0 / (RRF_K + rank + 1)
    # exact identifier bonus (alarm codes / part numbers such as E17, RF-20, AF-10)
    codes = {c.lower() for c in CODE_RE.findall(question)}
    for pid in list(fused):
        text = passage_text(by_id[pid]).lower()
        fused[pid] += 0.02 * sum(1 for c in codes if re.search(r"\b" + re.escape(c) + r"\b", text))
    hits = [Hit(by_id[pid], fused[pid], dense.get(pid, 0.0), lex.get(pid, 0.0)) for pid in fused]
    hits.sort(key=lambda h: h.score, reverse=True)
    top = hits[:k]

    # Complementary manuals: make sure each current manual of this machine contributes
    # its best passage when that passage is at least somewhat relevant.
    present = {h.rec.manual_id for h in top}
    for h in hits[k:]:
        if h.rec.manual_id not in present and h.relevance >= min_per_doc:
            top.append(h)
            present.add(h.rec.manual_id)

    assert all(h.rec.machine_id == machine_id for h in top), "machine isolation violated"
    return top


def other_machine_mentioned(question, machines, selected_machine_id):
    """machines: iterable of (machine_id, model). Returns the model name of another machine
    that the question explicitly names, else None."""
    for mid, model in machines:
        if mid == selected_machine_id:
            continue
        for name in (model, mid):
            toks = re.findall(r"[A-Za-z]+|\d+", name)
            if toks and re.search(r"(?<![A-Za-z0-9])" + r"[\W_]*".join(map(re.escape, toks)) + r"(?![A-Za-z0-9])",
                                  question, re.I):
                return model
    return None
