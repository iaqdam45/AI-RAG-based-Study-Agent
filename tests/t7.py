import sys; sys.path.insert(0, ".")
import config
from rag import store
s = store.lectures()
print("chunks", len(s.meta), "pending", s.pending_count(), "dim", s.vecs.shape)
r = s.hybrid_search("photosynthesis chlorophyll", k=3, qvec=None) if s.meta else []
print("search ok", len(r))
from ingest import extract
print("pptx", len(extract.extract_file(config.DEMO_DIR / "Lecture1_Photosynthesis.pptx")))
