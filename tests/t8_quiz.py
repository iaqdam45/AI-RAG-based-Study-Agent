import sys, json; sys.path.insert(0, ".")
from db import models as db
from classroom import sync
from agents import agent1_tutor as tutor, agent2_coach as coach
from streamlit.testing.v1 import AppTest
cid = db.q("SELECT course_id, count(*) n FROM items WHERE status='indexed' AND kind='material' GROUP BY course_id ORDER BY n DESC")[0]["course_id"]
lects = [i["id"] for i in sync.readable_items(cid) if i["kind"] == "material"][:3]
qs = tutor.make_quiz(n=5, difficulty="medium", types=["mcq", "true_false", "fill_blank", "short_answer"], course_id=cid, lecture_ids=lects)
print("questions:", len(qs), "| types:", [q["type"] for q in qs])
print("from chosen lectures only:", all(set(c["lecture_id"] for c in __import__("rag.store", fromlist=["x"]).lectures().get_chunks(q["source_chunk_ids"])) <= set(lects) for q in qs))
print("lectures covered:", len({q["lecture_title"] for q in qs}), "| all have citations:", all(q.get("citations") for q in qs))
params = dict(cid=cid, source="lectures", lecture_ids=lects, scope="2 lectures", n=5, difficulty="medium", types=["mcq"])

at = AppTest.from_file("../app.py", default_timeout=180)
at.session_state["quiz"] = qs; at.session_state["quiz_params"] = params; at.session_state["why"] = []
at.run(); at.sidebar.radio[0].set_value("quiz").run()
print("answer screen errors:", [e.value[:150] for e in at.exception], "| radios:", len(at.radio) - 1, "| text inputs:", len(at.text_input) + len(at.text_area))

answers = [dict(question_id=q["id"], answer=(q["correct_answer"] if k % 2 == 0 else (q["options"][-1] if q["options"] and q["options"][-1] != q["correct_answer"] else "not sure")))
           for k, q in enumerate(qs)]
res = coach.grade_attempt(answers)
print("verdicts:", [r["verdict"] for r in res], "| explanations for wrong:", sum(bool(r["explanation"]) for r in res if r["verdict"] != "correct"),
      "| any confidence flags:", any(r["flag"] for r in res))
at.session_state["results"] = res; at.session_state["mastery_before"] = {}
at.run()
print("results screen errors:", [e.value[:150] for e in at.exception], "| expanders:", len(at.expander))

