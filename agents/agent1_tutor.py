import json, time, hashlib, uuid
from typing import Literal, Optional
from pydantic import BaseModel
import config, llm
from db import models as db
from rag import store
from agents.prompts import AGENT_1_TUTOR

QTYPES = ["mcq", "true_false", "short_answer", "fill_blank", "case_based"]
BLOOM = {"easy": "recall", "medium": "understand/apply", "hard": "apply/analyze"}

class Question(BaseModel):
    id: str
    type: Literal["mcq", "true_false", "short_answer", "fill_blank", "case_based"]
    question: str
    options: list[str]
    correct_answer: str
    explanation: str
    topic: str
    difficulty: str
    source_chunk_ids: list[str]

class Quiz(BaseModel):
    questions: list[Question]

class Check(BaseModel):
    supported_ids: list[str]

class Card(BaseModel):
    front: str
    back: str
    citation: str

class Cards(BaseModel):
    cards: list[Card]

def _chunks_for(topic=None, lecture_id=None, course_id=None, limit=24):
    f = {}
    if topic: f["topic"] = topic
    if lecture_id: f["lecture_id"] = lecture_id
    if course_id: f["course_id"] = course_id
    return store.lectures().filter(f)[:limit]

def make_notes(lecture_id=None, topic=None, course_id=None, use_cache=True):
    key = "notes:" + (lecture_id or "") + ":" + (topic or "") + ":" + (course_id or "")
    chunks = _chunks_for(topic, lecture_id, course_id, limit=150)  # whole lecture (Flash has a large context)
    if not chunks:
        return "No indexed content found for this selection."
    sig = hashlib.md5("".join(c["chunk_id"] for c in chunks).encode()).hexdigest()
    cached = db.cache_get(key)
    if use_cache and cached and cached.get("sig") == sig:
        return cached["text"]
    prompt = (f"<context>\n{store.context_block(chunks)}\n</context>\n\n"
              "Write study notes in Markdown with sections: Summary, Key Concepts, Definitions, Examples, Common Pitfalls. "
              "Cite every key point with its citation label from the chunks. For THIS request output plain Markdown text, not JSON.")
    text = llm.llm_call(prompt, system=AGENT_1_TUTOR, model=config.MODEL_MAIN).strip()
    if text.startswith("{"):  # model obeyed the JSON rule of the system prompt anyway
        try:
            o = json.loads(text); text = next((v for v in o.values() if isinstance(v, str)), text)
        except Exception:
            pass
    db.cache_set(key, {"sig": sig, "text": text})
    return text

def _excluded(topic, include_due=False):
    rows = db.q("SELECT id, data, reported FROM questions WHERE topic=?", (topic,))
    return rows

def _spread(chunks, k):
    """k chunks evenly spaced through a lecture, so a quiz covers the whole lecture, not just its first pages."""
    if len(chunks) <= k: return chunks
    step = len(chunks) / k
    return [chunks[int(i * step)] for i in range(k)]

MAX_QUIZ_CHUNKS = 30

def make_quiz(topics=None, n=5, difficulty="medium", types=None, exclude_mastered=True, course_id=None, lecture_ids=None):
    """Generates n questions from the given lectures (lecture_ids) or topics. Returns question dicts (saved to DB)."""
    types = types or ["mcq", "true_false", "fill_blank", "short_answer"]
    chunks = []
    if lecture_ids:
        per = max(4, MAX_QUIZ_CHUNKS // len(lecture_ids))
        for lid in lecture_ids:
            chunks += _spread(_chunks_for(lecture_id=lid, limit=10000), per)
        use = list(dict.fromkeys(c["topic"] for c in chunks))
        scope = "these lectures: " + ", ".join(dict.fromkeys(c["lecture_title"] for c in chunks))
    else:
        if isinstance(topics, str): topics = [topics]
        mastered = {r["topic"] for r in db.q("SELECT topic FROM topic_mastery WHERE score>=90")} if exclude_mastered else set()
        use = [t for t in topics if t not in mastered] or topics
        per = max(6, MAX_QUIZ_CHUNKS // len(use))
        for t in use:
            chunks += _spread(_chunks_for(topic=t, course_id=course_id, limit=10000), per)
        scope = f"these topics: {use}"
    if not chunks:
        return []
    seen = db.q("SELECT data FROM questions WHERE topic IN (%s) ORDER BY created DESC LIMIT 60" % ",".join("?" * len(use)), use)
    exclude = [json.loads(r["data"])["question"] for r in seen]
    # balance: a quota per lecture (or topic); ask for a couple extra because the self-check may drop some
    gkey = "lecture_id" if lecture_ids else "topic"
    glabel = "lecture_title" if lecture_ids else "topic"
    groups = list(dict.fromkeys(c[gkey] for c in chunks))
    names = {c[gkey]: c[glabel] for c in chunks}
    ask = n + min(3, max(1, n // 3))
    quota = {g: ask // len(groups) + (1 if k < ask % len(groups) else 0) for k, g in enumerate(groups)}
    plan = "; ".join(f"{quota[g]} from '{names[g]}'" for g in groups if quota[g])
    prompt = (f"<context>\n{store.context_block(chunks)}\n</context>\n"
              f"<exclude>\n{json.dumps(exclude)}\n</exclude>\n\n"
              f"Create {ask} questions covering {scope}. Distribution: {plan}. Within each, spread questions across its whole content. "
              f"Each question's topic must be exactly one of: {use}. Question types to mix: {types}. Difficulty: {difficulty} "
              f"(Bloom level: {BLOOM.get(difficulty, 'understand')}). Give each a unique short id. "
              "For true_false options=['True','False']. For mcq give exactly 4 options and correct_answer must equal one option text exactly. "
              "For fill_blank use '____' in the question, options=[], correct_answer = the missing word(s). "
              "For short_answer/case_based options=[] and correct_answer is a model answer. source_chunk_ids must be chunk ids from context.")
    qs = llm.llm_call(prompt, system=AGENT_1_TUTOR, model=config.MODEL_MAIN, schema=Quiz).questions
    valid_ids = {c["chunk_id"] for c in chunks}
    qs = [q for q in qs if [i for i in q.source_chunk_ids if i in valid_ids]]
    qs = self_check(qs, chunks)
    # round-robin across lectures/topics so every selected lecture is represented
    byid = {c["chunk_id"]: c for c in chunks}
    buckets = {g: [] for g in groups}
    for q in qs:
        g = next((byid[i][gkey] for i in q.source_chunk_ids if i in byid), groups[0])
        buckets.setdefault(g, []).append(q)
    picked = []
    while len(picked) < n and any(buckets.values()):
        for g in list(buckets):
            if buckets[g] and len(picked) < n:
                picked.append(buckets[g].pop(0))
    out = []
    for q in picked:
        d = q.model_dump()
        d["id"] = uuid.uuid4().hex[:10]
        d["source_chunk_ids"] = [i for i in d["source_chunk_ids"] if i in valid_ids]
        src = store.lectures().get_chunks(d["source_chunk_ids"])
        cid = src[0]["course_id"]
        if d["topic"] not in use:               # keep mastery tracking on real topics
            d["topic"] = src[0]["topic"]
        d["citations"] = list(dict.fromkeys(c["citation"] for c in src))
        d["lecture_title"] = src[0]["lecture_title"]
        db.x("INSERT INTO questions(id, course_id, topic, data, created) VALUES(?,?,?,?,?)",
             (d["id"], cid, d["topic"], json.dumps(d), time.time()))
        out.append(d)
    return out

def self_check(qs, chunks):
    """ONE MODEL_FAST call: drop questions not supported by their sources."""
    if not qs: return qs
    byid = {c["chunk_id"]: c for c in chunks}
    items = [{"id": q.id, "question": q.question, "answer": q.correct_answer,
              "sources": [byid[i]["text"] for i in q.source_chunk_ids if i in byid]} for q in qs]
    try:
        r = llm.llm_call("For each quiz item, decide whether the answer is fully supported by its sources and the question is unambiguous. "
                         "Return supported_ids = ids of items that pass.\n" + json.dumps(items),
                         model=config.MODEL_FAST, schema=Check, temperature=0)
        ok = set(r.supported_ids)
        kept = [q for q in qs if q.id in ok]
        return kept or qs  # never return empty because of a flaky checker
    except llm.RateLimitError:
        raise
    except Exception:
        return qs

def make_flashcards(topic):
    chunks = _chunks_for(topic=topic)
    if not chunks: return []
    prompt = f"<context>\n{store.context_block(chunks)}\n</context>\nCreate 8 flashcards (front=question/term, back=answer, citation=label)."
    return [c.model_dump() for c in llm.llm_call(prompt, system=AGENT_1_TUTOR, schema=Cards).cards]

def topics_for(course_id=None):
    f = {"course_id": course_id} if course_id else {}
    seen = []
    for m in store.lectures().filter(f):
        if m["topic"] not in seen: seen.append(m["topic"])
    return seen

