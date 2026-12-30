import sys, re, collections; sys.path.insert(0, ".")
from db import models as db
c = collections.Counter()
for r in db.q("SELECT status, detail FROM items WHERE ver=3 AND status IN ('partial','unsupported','needs_ocr','blocked','error')"):
    for part in (r["detail"] or "").split("not read: ")[-1].split("; "):
        p = part.split(": ", 1)[-1]
        p = re.sub(r"\(\d+\)", "", p)
        c[p[:60]] += 1
for k, v in c.most_common(12): print(v, k)
print("ppt read:", sum(".ppt:" in (r["detail"] or "").split("not read")[0] for r in db.q("SELECT detail FROM items WHERE ver=3")))
