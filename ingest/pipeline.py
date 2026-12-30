import logging, hashlib
from pydantic import BaseModel
import config, llm
from ingest import chunker
from rag import store
log = logging.getLogger("studypilot")

class Label(BaseModel):
    topic: str

def label_topic(title, pages_text):
    """One MODEL_FAST call for the whole lecture."""
    sample = pages_text[:6000]
    try:
        r = llm.llm_call(f"Lecture title: {title}\nGive ONE short topic name (2-4 words) for this lecture.\n\n{sample}",
                         model=config.MODEL_FAST, schema=Label)
        return r.topic.strip() or title
    except llm.RateLimitError:
        raise
    except Exception:
        return title

def ingest_docs(course_id, course_name, item_id, title, docs, topic=None, week=0, embed_now=False):
    """docs: list of dict(source=<file name>, unit='page'|'slide'|'min', pages=[(page, text)]).
    Replaces any old chunks of this item. Returns (n_chunks, n_empty_pages)."""
    st = store.lectures()
    st.remove(lambda m: m["lecture_id"] == item_id)
    many = len([d for d in docs if d["pages"]]) > 1
    rows, empty = [], 0
    for d in docs:
        for page, text, needs_ocr in chunker.chunk_pages(d["pages"]):
            if needs_ocr:
                empty += 1
            elif text:
                rows.append((d, page, text))
    if empty:
        log.info("%s: %d page(s) need OCR", title, empty)
    if not rows:
        return 0, empty
    if not topic:
        topic = label_topic(title, " ".join(r[2] for r in rows)) if embed_now else (course_name or title)
    metas = []
    for n, (d, page, text) in enumerate(rows):
        cid = hashlib.md5(f"{item_id}:{d['source']}:{page}:{n}".encode()).hexdigest()[:10]
        src = f" - {d['source']}" if many and d["source"] != title else ""
        cite = f"[{title}{src}, {d['unit']} {page}]" if d["unit"] != "text" else f"[{title}{src}]"
        metas.append(dict(chunk_id=cid, course_id=course_id, course_name=course_name, lecture_id=item_id,
                          lecture_title=title, source_file=d["source"], page_or_slide=page, topic=topic, week=week,
                          citation=cite, text=text, needs_ocr=False))
    vecs = llm.embed([m["lecture_title"] + ": " + m["text"] for m in metas]) if embed_now else None
    st.add(metas, vecs)
    return len(metas), empty

class TopicAssign(BaseModel):
    item_id: str
    topic: str

class TopicAssigns(BaseModel):
    items: list[TopicAssign]

def label_course_topics(course_name, items, existing=()):
    """ONE MODEL_FAST call per course. items: [dict(id, title, snippet)] -> {id: topic}.
    Groups related lectures under the same short topic so mastery/quizzes work per topic."""
    if not items: return {}
    listing = "\n".join(f"- id={i['id']} | {i['title']} | {i['snippet'][:300]}" for i in items)
    reuse = f"Topics already used in this course (reuse them when they fit): {sorted(set(existing))}\n" if existing else ""
    prompt = (f"Course: {course_name}\n{reuse}Assign each item below a short topic name (2-4 words). Use between 3 and 12 distinct "
              "topics for the whole course and REUSE the same topic name for related items. Items that are only admin/"
              f"announcements get the topic 'Course admin'.\n{listing}")
    r = llm.llm_call(prompt, model=config.MODEL_FAST, schema=TopicAssigns, temperature=0)
    valid = {i["id"] for i in items}
    return {a.item_id: a.topic.strip() for a in r.items if a.item_id in valid and a.topic.strip()}

def ingest_pages(course_id, course_name, item_id, title, pages, source_file, topic=None, week=0, unit="page"):
    """Single-file convenience wrapper (used by demo mode)."""
    return ingest_docs(course_id, course_name, item_id, title,
                       [dict(source=source_file, unit=unit, pages=pages)], topic, week, embed_now=True)
