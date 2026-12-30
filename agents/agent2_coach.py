import json, time, uuid, re, datetime as dt
from typing import Literal
from pydantic import BaseModel
import numpy as np
import config, llm
from db import models as db
from rag import store
from agents.prompts import AGENT_2_COACH
from agents import agent1_tutor

INTERVALS = {1: 1, 2: 3, 3: 7, 4: 14}
ALPHA = 0.3
REPEAT_COS = 0.78
DAY = 86400

class OpenGrade(BaseModel):
    question_id: str
    verdict: Literal["correct", "partial", "incorrect"]
    reason: str

class OpenGrades(BaseModel):
    grades: list[OpenGrade]

class Expl(BaseModel):
    question_id: str
    explanation: str
    misconception: str

class Expls(BaseModel):
    items: list[Expl]

class Report(BaseModel):
    headline: str
    strengths: list[str]
    weaknesses: list[str]
    next_week_plan: list[str]

def _norm(s): return re.sub(r"[^\w\s]", "", (s or "").lower()).strip()

def _code_grade(q, ans):
    t = q["type"]
    if t in ("mcq", "true_false"):
        return "correct" if _norm(ans) == _norm(q["correct_answer"]) else "incorrect"
    if t == "fill_blank":
        a, c = _norm(ans), _norm(q["correct_answer"])
        return "correct" if a and (a == c or c in a.split() or a in c.split()) and len(a) >= 2 else "incorrect"
    return None

def grade_attempt(answers):
    """answers: list of dict(question_id, answer, confidence in sure/unsure/guess). Returns list of result dicts."""
    qs = {}
    for a in answers:
        r = db.q("SELECT data FROM questions WHERE id=?", (a["question_id"],))
        qs[a["question_id"]] = json.loads(r[0]["data"])
    res = {}
    open_items = []
    for a in answers:
        q = qs[a["question_id"]]
        v = _code_grade(q, a["answer"])
        if v is None:
            if not (a["answer"] or "").strip():
                res[q["id"]] = ("incorrect", "No answer given.")
            else:
                open_items.append(a)
        else:
            res[q["id"]] = (v, "Matches the correct answer." if v == "correct" else f"Correct answer: {q['correct_answer']}")
    if open_items:  # ONE call
        payload = []
        ctx_chunks = {}
        for a in open_items:
            q = qs[a["question_id"]]
            ch = store.lectures().get_chunks(q["source_chunk_ids"])
            for c in ch: ctx_chunks[c["chunk_id"]] = c
            payload.append({"question_id": q["id"], "question": q["question"], "student_answer": a["answer"], "model_answer": q["correct_answer"]})
        try:
            g = llm.llm_call(f"<context>\n{store.context_block(list(ctx_chunks.values()))}\n</context>\n"
                             f"Grade each student answer:\n{json.dumps(payload)}",
                             system=AGENT_2_COACH, model=config.MODEL_FAST, schema=OpenGrades, temperature=0).grades
            for x in g: res[x.question_id] = (x.verdict, x.reason)
        except llm.RateLimitError:
            raise
        except Exception:
            pass
        for a in open_items:
            res.setdefault(a["question_id"], ("incorrect", "Could not be graded automatically."))
    results = []
    for a in answers:
        q = qs[a["question_id"]]
        verdict, reason = res[q["id"]]
        conf = a.get("confidence", "unsure")
        flag = None
        if verdict != "correct" and conf == "sure": flag = "misconception"
        elif verdict == "correct" and conf == "guess": flag = "shaky"
        results.append(dict(question_id=q["id"], question=q, answer=a["answer"], verdict=verdict, confidence=conf,
                            reason=reason, flag=flag, explanation="", repeated=None))
    _explain_and_remember(results)
    for r in results:
        db.x("INSERT INTO attempts(question_id, answer, correct, confidence, grade_reason, ts) VALUES(?,?,?,?,?,?)",
             (r["question_id"], r["answer"], r["verdict"], r["confidence"], r["reason"], time.time()))
        db.x("UPDATE questions SET last_asked=? WHERE id=?", (time.time(), r["question_id"]))
        update_mastery(r["question"]["topic"], r["question"].get("course_id") or _course_of(r["question_id"]),
                       r["verdict"], r["confidence"], r["flag"])
    return results

def _course_of(qid):
    r = db.q("SELECT course_id FROM questions WHERE id=?", (qid,))
    return r[0]["course_id"] if r else ""

def _explain_and_remember(results):
    wrong = [r for r in results if r["verdict"] != "correct"]
    if not wrong: return
    mst = store.mistakes()
    texts = [f"{r['question']['question']} | wrong answer: {r['answer']}" for r in wrong]
    vecs = llm.embed(texts)
    ctx, payload = {}, []
    for r, v in zip(wrong, vecs):
        past = []
        if len(mst.meta):
            for m in mst.hybrid_search(texts[wrong.index(r)], k=2, qvec=v):
                if m["cosine"] >= REPEAT_COS and m.get("topic") == r["question"]["topic"]:
                    past.append(m["misconception"])
        r["repeated"] = past[0] if past else None
        for c in store.lectures().get_chunks(r["question"]["source_chunk_ids"]): ctx[c["chunk_id"]] = c
        payload.append({"question_id": r["question_id"], "question": r["question"]["question"], "student_answer": r["answer"],
                        "correct_answer": r["question"]["correct_answer"], "past_mistakes": past})
    try:  # ONE call
        ex = llm.llm_call(f"<context>\n{store.context_block(list(ctx.values()))}\n</context>\n"
                          f"<past_mistakes> are included per item.\nFor each wrong answer give explanation (2-4 sentences, with citation; if past_mistakes is non-empty, "
                          f"say clearly it is a repeated misconception) and a one-sentence misconception summary.\n{json.dumps(payload)}",
                          system=AGENT_2_COACH, model=config.MODEL_FAST, schema=Expls, temperature=0.2).items
        em = {e.question_id: e for e in ex}
    except llm.RateLimitError:
        raise
    except Exception:
        em = {}
    metas = []
    for r in wrong:
        e = em.get(r["question_id"])
        r["explanation"] = e.explanation if e else r["question"]["explanation"]
        misc = e.misconception if e else f"Answered '{r['answer']}' instead of '{r['question']['correct_answer']}'"
        metas.append(dict(chunk_id=uuid.uuid4().hex[:10], topic=r["question"]["topic"], question=r["question"]["question"],
                          wrong_answer=r["answer"], misconception=misc, text=f"{r['question']['question']} {r['answer']} {misc}", ts=time.time(),
                          course_id=_course_of(r["question_id"])))
        r["misconception"] = misc
    mst.add(metas, vecs)

def update_mastery(topic, course_id, verdict, confidence, flag):
    row = db.q("SELECT * FROM topic_mastery WHERE topic=? AND course_id=?", (topic, course_id))
    if row:
        row = row[0]
    else:
        row = dict(score=50.0, leitner_box=1, misconceptions=0, attempts=0)
    outcome = {"correct": 100.0, "partial": 50.0, "incorrect": 0.0}[verdict]
    if flag == "shaky": outcome = 65.0
    score = (1 - ALPHA) * row["score"] + ALPHA * outcome
    miscs = row["misconceptions"]
    if flag == "misconception":
        score -= 8; miscs += 1
    score = max(0.0, min(100.0, score))
    box = row["leitner_box"]
    if verdict == "correct" and flag != "shaky": box = min(4, box + 1)
    elif verdict == "incorrect": box = 1
    nxt = time.time() + INTERVALS[box] * DAY
    db.x("INSERT OR REPLACE INTO topic_mastery VALUES(?,?,?,?,?,?,?)",
         (topic, course_id, score, box, nxt, miscs, row["attempts"] + 1))

# ---------------- planning ----------------
def plan(course_id=None):
    """Ranked focus list of topics (pure code)."""
    f = {"course_id": course_id} if course_id else {}
    metas = store.lectures().filter(f)
    topics = {}
    for m in metas:
        t = topics.setdefault(m["topic"], dict(topic=m["topic"], course_id=m["course_id"], week=m.get("week", 0), lecture_ids=set()))
        t["lecture_ids"].add(m["lecture_id"])
    if not topics: return []
    maxweek = max(t["week"] for t in topics.values())
    now = time.time()
    out = []
    for t in topics.values():
        mr = db.q("SELECT * FROM topic_mastery WHERE topic=? AND course_id=?", (t["topic"], t["course_id"]))
        mastery = mr[0]["score"] if mr else 50.0
        miscs = mr[0]["misconceptions"] if mr else 0
        due_rev = bool(mr) and mr[0]["next_review"] <= now
        days = None
        # unfinished work due soon: the topic's own items, plus any assignment filed under the same Classroom topic
        ids = list(t["lecture_ids"])
        rows = db.q("SELECT due, state FROM items WHERE due IS NOT NULL AND (topic=? AND course_id=? OR id IN (%s))"
                    % ",".join("?" * len(ids)), (t["topic"], t["course_id"], *ids))
        for r in rows:
            if (r["state"] or "") in ("TURNED_IN", "RETURNED"):
                continue
            due = dt.datetime.fromisoformat(r["due"].replace("Z", "+00:00"))
            if due.tzinfo is None: due = due.replace(tzinfo=dt.timezone.utc)
            d = (due - dt.datetime.now(dt.timezone.utc)).total_seconds() / DAY
            if d >= -1 and (days is None or d < days): days = d
        pts, why = 0.0, []
        if days is not None and days <= 7:
            pts += 100 + (7 - max(days, 0)) * 3; why.append(f"deadline in {max(days,0):.0f} day(s)")
        if miscs: pts += 60 + 10 * min(miscs, 3); why.append(f"{miscs} misconception(s)")
        pts += (100 - mastery) * 0.5
        if mastery < 60: why.append(f"low mastery ({mastery:.0f})")
        if due_rev: pts += 25; why.append("review due")
        if t["week"] == maxweek and maxweek: pts += 10; why.append("this week's topic")
        out.append(dict(topic=t["topic"], course_id=t["course_id"], priority=round(pts, 1), mastery=round(mastery, 1),
                        reasons=why or ["keep fresh"], due_review=due_rev, misconceptions=miscs))
    return sorted(out, key=lambda x: -x["priority"])

def recommended_quiz(n=6, course_id=None, top=2, difficulty="medium", types=None):
    """Feedback loop: Coach picks weak topics -> Tutor makes the quiz."""
    p = [x for x in plan(course_id) if x["topic"] != "Course admin"][:top]
    if not p: return [], []
    qs = agent1_tutor.make_quiz([x["topic"] for x in p], n=n, difficulty=difficulty, types=types, course_id=course_id)
    return qs, p

def due_reviews():
    return db.q("SELECT * FROM topic_mastery WHERE next_review<=? ORDER BY next_review", (time.time(),))

def weekly_report():
    since = time.time() - 7 * DAY
    rows = db.q("SELECT a.correct, a.confidence, q.topic FROM attempts a JOIN questions q ON q.id=a.question_id WHERE a.ts>=?", (since,))
    if not rows: return None
    per = {}
    for r in rows:
        d = per.setdefault(r["topic"], dict(n=0, ok=0, misc=0, shaky=0)); d["n"] += 1
        d["ok"] += r["correct"] == "correct"
        d["misc"] += r["correct"] != "correct" and r["confidence"] == "sure"
        d["shaky"] += r["correct"] == "correct" and r["confidence"] == "guess"
    mastery = {m["topic"]: round(m["score"]) for m in db.q("SELECT * FROM topic_mastery")}
    stats = dict(total=len(rows), per_topic=per, mastery=mastery, focus=[p["topic"] for p in plan()[:3]])
    return llm.llm_call(f"Write the weekly report from these stats:\n{json.dumps(stats)}", system=AGENT_2_COACH, model=config.MODEL_MAIN, schema=Report)

def exam_plan(days, course_id=None):
    """Day-by-day schedule weighted by (100-mastery). Pure code."""
    p = plan(course_id)
    if not p or days < 1: return []
    w = np.array([max(5.0, 100 - x["mastery"]) for x in p])
    slots = max(days * 2, len(p))
    alloc = np.maximum(1, np.round(w / w.sum() * slots)).astype(int)
    queue = []
    pools = [[x["topic"]] * int(a) for x, a in zip(p, alloc)]
    while any(pools):
        for pl in pools:
            if pl: queue.append(pl.pop())
    sched = [[] for _ in range(days)]
    body = days - 1 if days > 1 else 1
    for i, t in enumerate(queue): sched[i % body].append(t)
    if days > 1: sched[-1] = ["Final review: " + ", ".join(x["topic"] for x in p[:3]), "Rest & light recap"]
    return [dict(day=i + 1, tasks=list(dict.fromkeys(s))) for i, s in enumerate(sched)]
