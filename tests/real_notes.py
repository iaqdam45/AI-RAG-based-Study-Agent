import sys, re; sys.path.insert(0, ".")
from db import models as db
from classroom import sync
from agents import agent1_tutor as tutor
it = db.q("SELECT * FROM items WHERE status='indexed' AND detail LIKE '%.pdf:%' AND kind='material' LIMIT 1")[0]
print("lecture kind:", it["kind"], "| source:", re.sub(r"[^,:;|0-9a-z ]", "", it["detail"].split(":")[1])[:40])
notes = tutor.make_notes(lecture_id=it["id"], use_cache=False)
print("notes chars:", len(notes), "| citations:", len(re.findall(r"\[[^\]]+, (?:page|slide) \d+\]", notes)), "| sections:", len(re.findall(r"^#+ ", notes, re.M)))
print("topics per course:", [r["t"] for r in db.q("SELECT count(DISTINCT topic) t FROM items WHERE status IN ('indexed','partial') GROUP BY course_id")])
print("kinds:", {r["kind"]: r["n"] for r in db.q("SELECT kind, count(*) n FROM items GROUP BY kind")})
rem, allw = sync.deadlines(True), sync.deadlines(False)
print("deadlines:", len(allw), "| not turned in:", len(rem), "| upcoming not turned in:", sum(r["days_left"] >= 0 for r in rem))
