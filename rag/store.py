import json, re, logging
import numpy as np
from rank_bm25 import BM25Okapi
import config, llm

log = logging.getLogger("studypilot")
def _tokens(s): return re.findall(r"\w+", s.lower())

class Store:
    """numpy vectors + JSON metadata. Chunks can be stored before they are embedded (meta['embedded']=False):
    they are usable for notes/quizzes and keyword search at once; embed_pending() fills vectors within quota."""
    def __init__(self, vec_name="vectors.npy", meta_name="chunks.json"):
        self.vp = config.DATA_DIR / vec_name
        self.mp = config.DATA_DIR / meta_name
        self.load()

    def load(self):
        self.meta = json.loads(self.mp.read_text(encoding="utf-8")) if self.mp.exists() else []
        vecs = np.load(self.vp) if self.vp.exists() and self.meta else None
        if vecs is None or vecs.ndim != 2 or len(vecs) != len(self.meta) or vecs.shape[1] != config.EMBED_DIM:
            if self.meta:
                log.info("%s: vectors missing or old size -> chunks will be re-embedded", self.mp.name)
            vecs = np.zeros((len(self.meta), config.EMBED_DIM), "float32")
            for m in self.meta: m["embedded"] = False
        for m in self.meta: m.setdefault("embedded", True)
        self.vecs = vecs.astype("float32")
        self._bm = None

    def save(self):
        """Atomic: write temp files, then swap, so a crash or closed window never leaves a half-written index."""
        import os
        tm, tv = self.mp.with_suffix(".json.tmp"), self.vp.with_suffix(".tmp.npy")
        tm.write_text(json.dumps(self.meta, ensure_ascii=False), encoding="utf-8")
        np.save(tv, self.vecs)
        os.replace(tv, self.vp)
        os.replace(tm, self.mp)

    def _bm25(self):
        if self._bm is None and self.meta:
            self._bm = BM25Okapi([_tokens(m["text"]) for m in self.meta])
        return self._bm

    def add(self, metas, vecs=None):
        if not metas: return
        if vecs is None:
            vecs = np.zeros((len(metas), config.EMBED_DIM), "float32")
            for m in metas: m["embedded"] = False
        else:
            for m in metas: m["embedded"] = True
        self.meta.extend(metas)
        self.vecs = np.vstack([self.vecs, vecs.astype("float32")]) if len(self.vecs) else vecs.astype("float32")
        self._bm = None
        self.save()

    def remove(self, pred):
        keep = [i for i, m in enumerate(self.meta) if not pred(m)]
        if len(keep) == len(self.meta): return
        self.meta = [self.meta[i] for i in keep]
        self.vecs = self.vecs[keep] if keep else np.zeros((0, config.EMBED_DIM), "float32")
        self._bm = None
        self.save()

    def set_topic(self, lecture_topics):
        """lecture_topics: {lecture_id: topic}"""
        for m in self.meta:
            if m.get("lecture_id") in lecture_topics:
                m["topic"] = lecture_topics[m["lecture_id"]]
        self.save()

    def pending_count(self):
        return sum(not m["embedded"] for m in self.meta)

    def embed_pending(self, progress=lambda s: None, batch=40):
        """Embeds not-yet-embedded chunks, saving after every batch. Stops quietly when the quota runs out.
        Returns (embedded_now, still_pending, stopped_reason or None)."""
        todo = [i for i, m in enumerate(self.meta) if not m["embedded"]]
        done = 0
        for s in range(0, len(todo), batch):
            part = todo[s:s + batch]
            try:
                v = llm.embed([self.meta[i].get("lecture_title", "") + ": " + self.meta[i]["text"] for i in part])
            except llm.RateLimitError as e:
                self.save()
                return done, len(todo) - done, str(e)
            self.vecs[part] = v
            for i in part: self.meta[i]["embedded"] = True
            done += len(part)
            self.save()
            progress(f"Search index: {done}/{len(todo)} chunks")
        return done, 0, None

    def _mask(self, filters):
        filters = filters or {}
        return [i for i, m in enumerate(self.meta)
                if all(m.get(k) == v for k, v in filters.items() if v not in (None, "", "All"))]

    def hybrid_search(self, query, filters=None, k=6, qvec=None):
        """Cosine (embedded chunks only) + BM25 (all chunks), merged with Reciprocal Rank Fusion."""
        idx = self._mask(filters)
        if not idx: return []
        emb = np.array([self.meta[i]["embedded"] for i in idx])
        sims = np.full(len(idx), -1.0)
        if emb.any():
            if qvec is None:
                try:
                    qvec = llm.embed([query])[0]
                except llm.RateLimitError:
                    qvec = None  # fall back to keyword search only
            if qvec is not None:
                sims[emb] = self.vecs[np.array(idx)[emb]] @ qvec
        bs = np.array(self._bm25().get_scores(_tokens(query)))[idx]
        score = {}
        for r, j in enumerate([j for j in np.argsort(-sims) if sims[j] > -1]):
            score[j] = score.get(j, 0) + 1 / (60 + r)
        for r, j in enumerate([j for j in np.argsort(-bs) if bs[j] > 0]):
            score[j] = score.get(j, 0) + 1 / (60 + r)
        top = sorted(score, key=lambda j: -score[j])[:k]
        res = []
        for j in top:
            m = dict(self.meta[idx[j]])
            m.update(score=float(score[j]), cosine=float(sims[j]), bm25=float(bs[j]))
            res.append(m)
        return res

    def get_chunks(self, ids):
        s = set(ids)
        return [m for m in self.meta if m["chunk_id"] in s]

    def filter(self, filters=None):
        return [self.meta[i] for i in self._mask(filters)]

def context_block(chunks):
    return "\n\n".join(f'<chunk id="{c["chunk_id"]}" cite="{c["citation"]}">\n{c["text"]}\n</chunk>' for c in chunks)

_stores = {}
def lectures():
    if "l" not in _stores: _stores["l"] = Store()
    return _stores["l"]
def mistakes():
    if "m" not in _stores: _stores["m"] = Store("mistakes_vectors.npy", "mistakes.json")
    return _stores["m"]
def reload_all():
    _stores.clear()
