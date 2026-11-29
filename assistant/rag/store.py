"""Vector stores with a hard machine_id filter.  VECTOR_BACKEND = auto | chroma | numpy"""
import os
import pickle
import threading
import numpy as np

_cache = {}


class NumpyStore:
    """Tiny persistent cosine store (pickle file). Used when ChromaDB is not installed."""

    def __init__(self, path):
        self.path, self.lock, self._mtime, self.rows = path, threading.Lock(), None, {}

    def _load(self):
        if os.path.exists(self.path):
            m = os.path.getmtime(self.path)
            if m != self._mtime:
                with open(self.path, "rb") as f:
                    self.rows = pickle.load(f)
                self._mtime = m
        else:
            self.rows = {}

    def _save(self):
        tmp = self.path + ".tmp"
        with open(tmp, "wb") as f:
            pickle.dump(self.rows, f)
        os.replace(tmp, self.path)
        self._mtime = os.path.getmtime(self.path)

    def upsert(self, ids, machine_ids, vectors):
        with self.lock:
            self._load()
            for i, m, v in zip(ids, machine_ids, vectors):
                self.rows[int(i)] = (m, np.asarray(v, dtype="float32"))
            self._save()

    def delete(self, ids):
        with self.lock:
            self._load()
            for i in ids:
                self.rows.pop(int(i), None)
            self._save()

    def search(self, vec, machine_id, k):
        with self.lock:
            self._load()
            cand = [(i, v) for i, (m, v) in self.rows.items() if m == machine_id]  # filter BEFORE scoring
        if not cand:
            return []
        sims = np.stack([v for _, v in cand]) @ np.asarray(vec, dtype="float32")
        order = np.argsort(-sims)[:k]
        return [(cand[j][0], float(sims[j])) for j in order]


class ChromaStore:
    def __init__(self, path, collection):
        import chromadb
        self.col = chromadb.PersistentClient(path=path).get_or_create_collection(
            collection, metadata={"hnsw:space": "cosine"})

    def upsert(self, ids, machine_ids, vectors):
        self.col.upsert(ids=[str(i) for i in ids],
                        embeddings=[np.asarray(v).tolist() for v in vectors],
                        metadatas=[{"machine_id": m} for m in machine_ids])

    def delete(self, ids):
        self.col.delete(ids=[str(i) for i in ids])

    def search(self, vec, machine_id, k):
        n = self.col.count()
        if not n:
            return []
        r = self.col.query(query_embeddings=[np.asarray(vec).tolist()], n_results=min(k, n),
                           where={"machine_id": machine_id})  # metadata filter = machine isolation
        return [(int(i), 1.0 - float(d)) for i, d in zip(r["ids"][0], r["distances"][0])]


def get_store(embedder_name):
    base = os.environ.get("VECTOR_DIR", "data")
    os.makedirs(base, exist_ok=True)
    backend = os.environ.get("VECTOR_BACKEND", "auto").lower()
    key = (base, backend, embedder_name)
    if key in _cache:
        return _cache[key]
    store = None
    if backend in ("auto", "chroma"):
        try:
            store = ChromaStore(os.path.join(base, "chroma"), f"manuals_{embedder_name}"[:60])
        except Exception:
            if backend == "chroma":
                raise
    if store is None:
        store = NumpyStore(os.path.join(base, f"vectors_{embedder_name}.pkl"))
    _cache[key] = store
    return store
