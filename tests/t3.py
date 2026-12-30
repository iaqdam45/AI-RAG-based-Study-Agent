import sys, time; sys.path.insert(0,".")
from classroom import sync
from agents import agent1_tutor as a1, agent2_coach as a2
from rag import store
from db import models as db
db.reset_all(); import shutil
sync.sync_demo()
print("plan0", [(p["topic"],p["priority"],p["reasons"]) for p in a2.plan()])
n=a1.make_notes(topic="Enzymes"); print("NOTES", n[:300].replace("\n"," "))
qs=a1.make_quiz("Enzymes",n=5,types=["mcq","true_false","fill_blank","short_answer"])
print("Q", len(qs), [(q["type"],q["question"][:50]) for q in qs])
ans=[]
for q in qs:
    wrong = q["type"]=="mcq" or q["type"]=="true_false"
    a = (q["options"][0] if q["options"] and q["options"][0]!=q["correct_answer"] else (q["options"][1] if q["options"] else "no idea")) if wrong else q["correct_answer"]
    ans.append(dict(question_id=q["id"],answer=a,confidence="sure" if wrong else "unsure"))
res=a2.grade_attempt(ans)
for r in res: print(r["verdict"],r["flag"],r["repeated"],(r["explanation"] or "")[:90])
print("mastery", db.q("SELECT topic,score,leitner_box,misconceptions FROM topic_mastery"))
qs2,p=a2.recommended_quiz(n=3); print("REC", [x["topic"] for x in p], [q["topic"] for q in qs2])
print(a2.exam_plan(4))
r=a2.weekly_report(); print(r.headline if r else None)
