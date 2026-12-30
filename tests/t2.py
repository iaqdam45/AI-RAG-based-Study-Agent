import sys; sys.path.insert(0,".")
from classroom import sync
from rag import store
print(sync.sync_demo(print))
s=store.lectures(); print(len(s.meta), s.vecs.shape, {m["topic"] for m in s.meta})
r=s.hybrid_search("what is RuBisCO?",k=3); print([(x["citation"],round(x["score"],3)) for x in r])
