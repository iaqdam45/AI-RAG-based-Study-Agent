import sys, time, logging; sys.path.insert(0, ".")
logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(message)s")
from classroom import sync
from db import models as db
t = time.time()
try:
    s = sync.sync_classroom(lambda m: print(round(time.time()-t), m[:90], flush=True))
    print("SUMMARY", s)
except Exception as e:
    print("STOPPED", type(e).__name__, str(e)[:200])
print("STATUS", db.q("SELECT status, count(*) n FROM items GROUP BY status"))
print("KINDS", db.q("SELECT kind, count(*) n FROM items GROUP BY kind"))
print("TOPICS", db.q("SELECT course_id, count(DISTINCT topic) t FROM items WHERE status IN (\u0027indexed\u0027,\u0027partial\u0027) GROUP BY course_id"))
print("DEADLINES", len(sync.deadlines(True)), "remaining of", len(sync.deadlines(False)))

