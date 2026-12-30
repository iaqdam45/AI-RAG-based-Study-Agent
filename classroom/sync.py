import json, io, os, logging, datetime as dt, tempfile
from pathlib import Path
import config, llm
from db import models as db
from ingest import extract, pipeline
from rag import store

os.environ["OAUTHLIB_RELAX_TOKEN_SCOPE"] = "1"  # accept it if the user grants only some scopes
log = logging.getLogger("studypilot")
SCOPES = [
 "https://www.googleapis.com/auth/classroom.courses.readonly",
 "https://www.googleapis.com/auth/classroom.courseworkmaterials.readonly",
 "https://www.googleapis.com/auth/classroom.coursework.me.readonly",
 "https://www.googleapis.com/auth/classroom.announcements.readonly",
 "https://www.googleapis.com/auth/classroom.topics.readonly",
 "https://www.googleapis.com/auth/drive.readonly",
]
SYNC_VER = 3          # bump to force every item to be re-processed once (3: .ppt/.doc support)
MAX_FILE_MB = 60
READABLE = ("indexed", "partial")
DONE_STATES = ("TURNED_IN", "RETURNED")

def _now(): return dt.datetime.now(dt.timezone.utc)

def _parse(ts):
    if not ts: return None
    d = dt.datetime.fromisoformat(ts.replace("Z", "+00:00"))
    return d if d.tzinfo else d.replace(tzinfo=dt.timezone.utc)

# ---------------- DEMO ----------------
def sync_demo(progress=lambda s: None):
    meta = json.loads((config.DEMO_DIR / "course.json").read_text(encoding="utf-8"))
    cid, cname = meta["id"], meta["name"]
    db.x("INSERT OR REPLACE INTO courses VALUES(?,?,1)", (cid, cname))
    done = 0
    for it in meta["items"]:
        old = db.q("SELECT status FROM items WHERE id=?", (it["id"],))
        if old and old[0]["status"] == "indexed":
            continue
        due = (_now() + dt.timedelta(days=it["due_in_days"])).isoformat() if it.get("due_in_days") else None
        db.upsert_item(id=it["id"], course_id=cid, title=it["title"], topic=it["topic"], created=_now().isoformat(),
                       due=due, update_time="demo-1", status="new", week=it.get("week", 0),
                       kind="assignment" if due else "material", state="CREATED" if due else None, ver=SYNC_VER)
        progress(f"Indexing {it['title']}...")
        path = config.DEMO_DIR / it["file"]
        pages = extract.extract_file(path)
        n, _ = pipeline.ingest_pages(cid, cname, it["id"], it["title"], pages, it["file"], it["topic"], it.get("week", 0),
                                     unit="slide" if path.suffix == ".pptx" else "page")
        db.x("UPDATE items SET status=?, detail=? WHERE id=?", ("indexed" if n else "no_text", f"{it['file']}: {n} chunks", it["id"]))
        done += 1
    store.lectures().embed_pending(progress)  # re-embeds older demo chunks if the vector size changed
    return dict(processed=done, indexed=done, problems=0)

# ---------------- REAL ----------------
def get_credentials():
    from google.oauth2.credentials import Credentials
    from google.auth.transport.requests import Request
    from google_auth_oauthlib.flow import InstalledAppFlow
    creds = None
    if config.TOKEN_PATH.exists():
        creds = Credentials.from_authorized_user_file(str(config.TOKEN_PATH), SCOPES)
    if creds and creds.expired and creds.refresh_token:
        try:
            creds.refresh(Request())
        except Exception:
            creds = None  # revoked/expired refresh token -> sign in again
    if not creds or not creds.valid:
        if not config.CREDS_PATH.exists():
            raise FileNotFoundError(f"credentials.json not found next to the app ({config.CREDS_PATH}).")
        flow = InstalledAppFlow.from_client_secrets_file(str(config.CREDS_PATH), SCOPES)
        creds = flow.run_local_server(port=0)
    config.TOKEN_PATH.write_text(creds.to_json())
    granted = set(getattr(creds, "granted_scopes", None) or creds.scopes or [])
    if granted and SCOPES[-1] not in granted:
        log.warning("Drive permission was not granted - attachments cannot be read.")
    return creds

def _paged(fn, key, **kw):
    out, tok = [], None
    while True:
        r = fn(pageToken=tok, **kw).execute()
        out += r.get(key, [])
        tok = r.get("nextPageToken")
        if not tok: return out

def _due(cw):
    """Classroom due date/time are in UTC."""
    d = cw.get("dueDate")
    if not d: return None
    t = cw.get("dueTime") or {}
    return dt.datetime(d["year"], d["month"], d["day"], t.get("hours", 23), t.get("minutes", 59),
                       tzinfo=dt.timezone.utc).isoformat()

MIME_EXT = {
    "application/pdf": ".pdf",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document": ".docx",
    "application/vnd.openxmlformats-officedocument.presentationml.presentation": ".pptx",
    "text/plain": ".txt", "text/markdown": ".md",
    "application/vnd.ms-powerpoint": ".ppt", "application/msword": ".doc",
}
PPTX = "application/vnd.openxmlformats-officedocument.presentationml.presentation"

def _download(req, path):
    from googleapiclient.http import MediaIoBaseDownload
    buf = io.BytesIO()
    dl = MediaIoBaseDownload(buf, req)
    done = False
    while not done:
        _, done = dl.next_chunk()
    Path(path).write_bytes(buf.getvalue())

def read_drive_file(drive, file_id, title, tmpdir):
    """Returns (doc or None, note). doc = dict(source, unit, pages). note explains the outcome."""
    from googleapiclient.errors import HttpError
    try:
        meta = drive.files().get(fileId=file_id, supportsAllDrives=True,
                                 fields="name,mimeType,size,capabilities(canDownload)").execute()
    except HttpError as e:
        return None, ("blocked", f"{title}: no access to the file in Drive ({e.resp.status})")
    name, mime = meta.get("name") or title, meta.get("mimeType", "")
    try:
        if mime == "application/vnd.google-apps.document":
            text = drive.files().export_media(fileId=file_id, mimeType="text/plain").execute().decode("utf-8", "ignore")
            pages = [(i // 3000 + 1, text[i:i + 3000]) for i in range(0, max(len(text), 1), 3000)]
            return dict(source=name, unit="page", pages=pages), ("ok", f"{name}: Google Doc")
        if mime == "application/vnd.google-apps.presentation":
            p = Path(tmpdir) / f"{file_id}.pptx"
            _download(drive.files().export_media(fileId=file_id, mimeType=PPTX), p)
            return dict(source=name, unit="slide", pages=extract.extract_pptx(p)), ("ok", f"{name}: Google Slides")
        if mime.startswith("application/vnd.google-apps."):
            return None, ("unsupported", f"{name}: {mime.split('.')[-1]} not supported")
        ext = MIME_EXT.get(mime) or Path(name).suffix.lower()
        if mime.startswith("video/") or mime.startswith("audio/"):
            return None, ("unsupported", f"{name}: video/audio file (no transcript available)")
        if mime.startswith("image/"):
            return None, ("unsupported", f"{name}: image (no OCR yet)")
        if ext in (".zip", ".rar", ".7z"):
            return None, ("unsupported", f"{name}: archive (open it and upload the files inside)")
        if ext not in (".pdf", ".docx", ".pptx", ".ppt", ".doc", ".html", ".htm", ".ipynb") + extract.TEXT_EXT:
            return None, ("unsupported", f"{name}: file type {ext or mime} not supported")
        if not (meta.get("capabilities") or {}).get("canDownload", True):
            return None, ("blocked", f"{name}: the owner disabled downloads")
        if int(meta.get("size") or 0) > MAX_FILE_MB * 1024 * 1024:
            return None, ("unsupported", f"{name}: larger than {MAX_FILE_MB} MB")
        p = Path(tmpdir) / f"{file_id}{ext}"
        _download(drive.files().get_media(fileId=file_id, supportsAllDrives=True), p)
        pages = extract.extract_file(p)
        if not pages:
            return None, ("unsupported", f"{name}: could not extract text")
        slides = ext in (".pptx", ".ppt")
        return dict(source=name, unit="slide" if slides else "page", pages=pages), ("ok", f"{name}: {len(pages)} {'slides' if slides else 'pages'}")
    except HttpError as e:
        return None, ("blocked", f"{name}: download refused by Google ({e.resp.status})")

def _kind(src, it):
    if src == "work":
        mats = it.get("materials", [])
        if it.get("workType") in ("SHORT_ANSWER_QUESTION", "MULTIPLE_CHOICE_QUESTION") or any("form" in m for m in mats):
            return "quiz"
        return "assignment"
    return src  # material / announcement

def _process_item(drive, cid, cname, iid, title, topic, week, it, src):
    """Reads description + all attachments, indexes them. Returns (status, detail)."""
    docs, notes = [], []
    body = it.get("text") if src == "announcement" else it.get("description")
    if body and body.strip():
        docs.append(dict(source="Description", unit="text", pages=[(1, body)]))
    with tempfile.TemporaryDirectory() as td:
        for m in it.get("materials", []):
            try:
                if "driveFile" in m:
                    f = m["driveFile"]["driveFile"]
                    doc, note = read_drive_file(drive, f["id"], f.get("title", f["id"]), td)
                    notes.append(note)
                    if doc: docs.append(doc)
                elif "youtubeVideo" in m:
                    v = m["youtubeVideo"]
                    pages = extract.extract_youtube(v.get("alternateLink", ""))
                    if pages:
                        docs.append(dict(source=v.get("title", "Video"), unit="min", pages=pages))
                        notes.append(("ok", f"{v.get('title', 'Video')}: transcript"))
                    else:
                        notes.append(("unsupported", f"{v.get('title', 'Video')}: no captions"))
                elif "form" in m:
                    notes.append(("unsupported", f"{m['form'].get('title', 'Form')}: Google Form (not readable)"))
                elif "link" in m:
                    notes.append(("unsupported", f"link skipped: {m['link'].get('title') or m['link'].get('url', '')[:60]}"))
            except llm.RateLimitError:
                raise
            except Exception as e:
                notes.append(("error", f"attachment failed: {str(e)[:100]}"))
    n, empty = pipeline.ingest_docs(cid, cname, iid, title, docs, topic, week) if docs else (0, 0)
    failed = [t for k, t in notes if k != "ok"]
    if empty and not n:
        failed.append("scanned pages without text (needs OCR)")
    detail = "; ".join(t for k, t in notes if k == "ok") or ("description only" if n else "")
    if failed:
        detail = (detail + " | " if detail else "") + "not read: " + "; ".join(failed)
    if n:
        status = "partial" if failed else "indexed"
    elif empty:
        status = "needs_ocr"
    elif any(k == "blocked" for k, _ in notes):
        status = "blocked"
    elif notes:
        status = "unsupported"
    else:
        status = "no_text"
    return status, detail

def sync_classroom(progress=lambda s: None, force=False, embed=True):
    """Incremental sync. Returns summary dict. Raises llm.RateLimitError if Gemini quota runs out
    (everything finished so far is kept; the next sync continues where it stopped)."""
    from googleapiclient.discovery import build
    creds = get_credentials()
    cr = build("classroom", "v1", credentials=creds, cache_discovery=False)
    drive = build("drive", "v3", credentials=creds, cache_discovery=False)
    courses = _paged(cr.courses().list, "courses", courseStates=["ACTIVE"], studentId="me")
    summary = dict(courses=len(courses), processed=0, indexed=0, problems=0)
    for ci, c in enumerate(courses, 1):
        cid, cname = c["id"], c["name"]
        db.x("INSERT OR REPLACE INTO courses VALUES(?,?,0)", (cid, cname))
        progress(f"[{ci}/{len(courses)}] {cname}: listing...")
        try:
            topics = {t["topicId"]: t["name"] for t in _paged(cr.courses().topics().list, "topic", courseId=cid)}
        except Exception:
            topics = {}
        subs = {}
        try:
            for s in _paged(cr.courses().courseWork().studentSubmissions().list, "studentSubmissions",
                            courseId=cid, courseWorkId="-", userId="me"):
                subs[s["courseWorkId"]] = s.get("state")
        except Exception as e:
            log.warning("Could not read submissions for %s: %s", cname, e)
        items = []
        for src, fn, key in (("material", cr.courses().courseWorkMaterials().list, "courseWorkMaterial"),
                             ("work", cr.courses().courseWork().list, "courseWork"),
                             ("announcement", cr.courses().announcements().list, "announcements")):
            try:
                items += [(src, it) for it in _paged(fn, key, courseId=cid)]
            except Exception as e:
                log.warning("Could not list %s for %s: %s", src, cname, e)
        c_start = _parse(c.get("creationTime")) or _now()
        seen = set()
        for k, (src, it) in enumerate(items, 1):
            iid = f"{cid}:{src}:{it['id']}"
            seen.add(iid)
            ut = it.get("updateTime", "")
            due = _due(it)
            state = subs.get(it["id"]) if src == "work" else None
            old = db.q("SELECT update_time, ver FROM items WHERE id=?", (iid,))
            if not force and old and old[0]["update_time"] == ut and old[0]["ver"] == SYNC_VER:
                db.x("UPDATE items SET state=?, due=? WHERE id=?", (state, due, iid))  # submission state can change
                continue
            title = (it.get("title") or (it.get("text") or "").strip().split("\n")[0][:60] or src).strip()
            created = it.get("creationTime")
            week = max(1, ((_parse(created) or _now()) - c_start).days // 7 + 1)
            topic = topics.get(it.get("topicId"))
            db.upsert_item(id=iid, course_id=cid, title=title, topic=topic, created=created, due=due, update_time=ut,
                           status="processing", week=week, kind=_kind(src, it), state=state,
                           link=it.get("alternateLink"), detail="", ver=None)
            progress(f"[{ci}/{len(courses)}] {cname} ({k}/{len(items)}): {title}")
            try:
                status, detail = _process_item(drive, cid, cname, iid, title, topic, week, it, src)
                db.x("UPDATE items SET status=?, detail=?, ver=? WHERE id=?", (status, detail, SYNC_VER, iid))
            except llm.RateLimitError:
                db.x("UPDATE items SET status='pending', detail='Gemini limit reached - will continue on next sync' WHERE id=?", (iid,))
                raise
            except Exception as e:
                log.exception("Item failed: %s", title)
                status = "error"
                db.x("UPDATE items SET status='error', detail=? WHERE id=?", (str(e)[:200], iid))
            summary["processed"] += 1
            summary["indexed"] += status in READABLE
            summary["problems"] += status not in READABLE + ("no_text",)
        # items deleted in Classroom -> drop them and their chunks
        for r in db.q("SELECT id FROM items WHERE course_id=?", (cid,)):
            if r["id"] not in seen:
                db.x("DELETE FROM items WHERE id=?", (r["id"],))
                store.lectures().remove(lambda m, i=r["id"]: m["lecture_id"] == i)
        label_topics(cid, cname, progress, summary)
    # search index (embeddings) last, within the free-tier quota; resumes on the next sync
    st = store.lectures()
    if embed and st.pending_count():
        progress(f"Building search index for {st.pending_count()} chunks (paced for the free tier)...")
        done, left, why = st.embed_pending(progress)
        summary["search_pending"] = left
        if why: summary["note"] = why
    return summary

def label_topics(cid, cname, progress=lambda s: None, summary=None):
    """Give items without a Classroom topic an AI topic: ONE call per course. Retried on the next sync if it fails."""
    todo = db.q("SELECT id, title FROM items WHERE course_id=? AND topic IS NULL AND status IN ('indexed','partial')", (cid,))
    if not todo: return
    st = store.lectures()
    first = {}
    for m in st.filter({"course_id": cid}):
        first.setdefault(m["lecture_id"], m["text"])
    existing = [r["topic"] for r in db.q("SELECT DISTINCT topic FROM items WHERE course_id=? AND topic IS NOT NULL", (cid,))]
    progress(f"{cname}: grouping {len(todo)} item(s) into topics...")
    try:
        got = {}
        for s in range(0, len(todo), 80):  # keep each prompt a reasonable size
            got.update(pipeline.label_course_topics(cname, [dict(id=t["id"], title=t["title"], snippet=first.get(t["id"], ""))
                                                            for t in todo[s:s + 80]], existing + list(got.values())))
    except llm.RateLimitError as e:
        if summary is not None: summary["note"] = str(e)
        return
    except Exception as e:
        log.warning("Topic labeling failed for %s: %s", cname, e)
        return
    for iid, topic in got.items():
        db.x("UPDATE items SET topic=? WHERE id=?", (topic, iid))
    st.set_topic(got)

# ---------------- queries for the UI ----------------
def courses_overview():
    return db.q("SELECT * FROM courses ORDER BY name")

def items_for(course_id):
    return db.q("SELECT * FROM items WHERE course_id=? ORDER BY created", (course_id,))

def readable_items(course_id):
    return db.q("SELECT * FROM items WHERE course_id=? AND status IN ('indexed','partial') ORDER BY created", (course_id,))

def deadlines(remaining_only=True, course_id=None):
    """Assignments/quizzes with a due date, soonest first, with days left."""
    rows = db.q("SELECT i.*, c.name AS course FROM items i JOIN courses c ON c.id=i.course_id "
                "WHERE i.due IS NOT NULL" + (" AND i.course_id=?" if course_id else "") + " ORDER BY i.due",
                (course_id,) if course_id else ())
    now = _now()
    out = []
    for r in rows:
        r["done"] = (r.get("state") or "") in DONE_STATES
        if remaining_only and r["done"]:
            continue
        r["days_left"] = round((_parse(r["due"]) - now).total_seconds() / 86400, 1)
        out.append(r)
    return out
