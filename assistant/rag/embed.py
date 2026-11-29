"""Embedding backends.  EMBEDDING_BACKEND = auto | sbert | openai | hash"""
import os
import numpy as np

_cache = {}


def _norm(m):
    m = np.asarray(m, dtype="float32")
    n = np.linalg.norm(m, axis=1, keepdims=True)
    n[n == 0] = 1
    return m / n


class HashEmbedder:
    """Offline fallback (no download, no credentials): hashed word/bigram vectors."""
    name = "hash2048"

    def __init__(self):
        from sklearn.feature_extraction.text import HashingVectorizer
        self.v = HashingVectorizer(n_features=2048, ngram_range=(1, 2), alternate_sign=False,
                                   norm="l2", stop_words="english")

    def embed(self, texts):
        return _norm(self.v.transform(list(texts)).toarray())


class SbertEmbedder:
    def __init__(self, model):
        from sentence_transformers import SentenceTransformer
        self.m = SentenceTransformer(model)
        self.name = "sbert-" + model.split("/")[-1].replace(".", "_")

    def embed(self, texts):
        return _norm(self.m.encode(list(texts), normalize_embeddings=True))


class OpenAIEmbedder:
    """Any OpenAI-compatible /embeddings endpoint (OpenAI, Together, Ollama, ...)."""

    def __init__(self, model, base, key):
        self.model, self.base, self.key = model, base.rstrip("/"), key
        self.name = "oai-" + model.replace("/", "_").replace(".", "_")

    def embed(self, texts):
        import requests
        r = requests.post(f"{self.base}/embeddings", timeout=60,
                          headers={"Authorization": f"Bearer {self.key}"},
                          json={"model": self.model, "input": list(texts)})
        r.raise_for_status()
        data = sorted(r.json()["data"], key=lambda d: d["index"])
        return _norm([d["embedding"] for d in data])


def get_embedder():
    backend = os.environ.get("EMBEDDING_BACKEND", "auto").lower()
    model = os.environ.get("EMBEDDING_MODEL", "sentence-transformers/all-MiniLM-L6-v2")
    key = (backend, model)
    if key in _cache:
        return _cache[key]
    emb = None
    if backend in ("auto", "sbert"):
        try:
            emb = SbertEmbedder(model)
        except Exception:
            if backend == "sbert":
                raise
    if backend == "openai":
        emb = OpenAIEmbedder(os.environ.get("EMBEDDING_MODEL", "text-embedding-3-small"),
                             os.environ.get("EMBEDDING_BASE_URL", "https://api.openai.com/v1"),
                             os.environ.get("EMBEDDING_API_KEY", os.environ.get("LLM_API_KEY", "")))
    if emb is None:
        emb = HashEmbedder()
    _cache[key] = emb
    return emb
