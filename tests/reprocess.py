import sys, time; sys.path.insert(0, ".")
from rag import store
from db import models as db
from classroom import sync
s = store.lectures()
print("index ok: chunks", len(s.meta), "embedded", len(s.meta) - s.pending_count())
like = " OR ".join(f"detail LIKE '%{e}:%'" for e in (".py", ".ipynb", ".csv", ".html", ".pyc", ".zip", ".rar"))
ids = db.q(f"SELECT id FROM items WHERE {like}")
for r in ids: db.x("UPDATE items SET ver=NULL WHERE id=?", (r["id"],))
print("re-processing", len(ids), "items")
t = time.time()
print(sync.sync_classroom(lambda m: None, embed=False), round(time.time() - t), "s")
print(db.q("SELECT status, count(*) n FROM items GROUP BY status"))
s = store.lectures(); print("chunks", len(s.meta), "embedded", len(s.meta) - s.pending_count())
