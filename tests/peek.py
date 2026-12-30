import sys; sys.path.insert(0, ".")
from db import models as db
for r in db.q("SELECT status, detail FROM items WHERE ver=2 AND status NOT IN ('indexed')"):
    print(r["status"], "|", (r["detail"] or "")[:160])
print(db.q("SELECT status, count(*) n FROM items WHERE ver=2 GROUP BY status"))
