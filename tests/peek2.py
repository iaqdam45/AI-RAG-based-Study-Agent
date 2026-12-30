import sys; sys.path.insert(0, ".")
from db import models as db
print(db.q("SELECT status, count(*) n FROM items WHERE ver=3 GROUP BY status"))
