import logging, time
import datetime as dt
import streamlit as st
import pandas as pd
import config, llm
from db import models as db
from rag import store
from classroom import sync
from agents import agent1_tutor as tutor, agent2_coach as coach
from agents.prompts import ASK_SYSTEM

logging.basicConfig(level=logging.INFO)
st.set_page_config(page_title="StudyPilot", page_icon="🧭", layout="wide")

# ============================================================ look & feel
st.markdown("""
<style>
footer, [data-testid="stAppDeployButton"] {display: none;}
.block-container {padding-top: 2rem; max-width: 1180px;}
h1, h2, h3, h4 {letter-spacing: -0.01em;}
.sp-hero {padding: 0.2rem 0 1.1rem 0; margin-bottom: 1rem; border-bottom: 1px solid #E7E8F2;}
.sp-hero h1 {font-size: 1.9rem; margin: 0; padding: 0;}
.sp-hero p {color: #6B7280; margin: 0.25rem 0 0 0; font-size: 1rem;}
.sp-logo {font-size: 1.45rem; font-weight: 700; margin-bottom: 0.1rem;}
.sp-logo span {color: #4F46E5;}
.sp-tag {color: #6B7280; font-size: 0.85rem; margin-bottom: 1rem;}
.sp-score {font-size: 3.2rem; font-weight: 800; line-height: 1; margin: 0.2rem 0;}
.sp-muted {color: #6B7280; font-size: 0.9rem;}
.sp-q {font-size: 1.08rem; font-weight: 600; margin: 0.35rem 0 0.6rem 0; line-height: 1.45;}
.sp-step {font-weight: 700; font-size: 1.02rem; margin-bottom: 0.4rem;}
.sp-step b {display: inline-block; width: 1.6rem; height: 1.6rem; border-radius: 50%; background: #4F46E5; color: white;
            text-align: center; line-height: 1.6rem; margin-right: 0.5rem; font-size: 0.85rem;}
[data-testid="stMetric"] {background: #F7F7FC; border: 1px solid #ECECF5; border-radius: 12px; padding: 0.8rem 1rem;}
[data-testid="stVerticalBlockBorderWrapper"] {border-radius: 14px;}
.stButton > button, .stDownloadButton > button {border-radius: 10px; font-weight: 600;}
[data-testid="stSidebar"] {background: #F7F7FC;}
[data-testid="stSidebar"] [role="radiogroup"] label {padding: 0.35rem 0.4rem; border-radius: 8px;}
[data-testid="stSidebar"] [role="radiogroup"] label:hover {background: #ECECF7;}
</style>
""", unsafe_allow_html=True)

def hero(title, subtitle=""):
    st.markdown(f'<div class="sp-hero"><h1>{title}</h1><p>{subtitle}</p></div>', unsafe_allow_html=True)

def step(n, text):
    st.markdown(f'<div class="sp-step"><b>{n}</b>{text}</div>', unsafe_allow_html=True)

def guard(fn, *a, **kw):
    """Run fn; show a friendly message instead of crashing."""
    try:
        return fn(*a, **kw)
    except llm.RateLimitError as e:
        st.warning(f"⏳ {e}")
    except RuntimeError as e:
        if "GEMINI_API_KEY" in str(e): st.error("Add your Gemini API key in Settings first.")
        else: st.error(f"Something went wrong: {e}")
    except Exception as e:
        st.error(f"Something went wrong: {type(e).__name__}: {str(e)[:300]}")
    return None

# ============================================================ labels
KIND_ICON = {"material": "📘 Material", "assignment": "📝 Assignment", "quiz": "❓ Quiz", "announcement": "📢 Announcement"}
STATUS_LABEL = {"indexed": "✅ read", "partial": "🟡 partly read", "needs_ocr": "🖼️ scanned (no text)", "blocked": "🔒 no access",
                "unsupported": "⚪ unsupported", "no_text": "⚪ no content", "error": "❌ error", "pending": "⏳ pending",
                "processing": "⏳ pending", "new": "⏳ pending"}
STATE_LABEL = {"TURNED_IN": "✅ Turned in", "RETURNED": "✅ Returned", "RECLAIMED_BY_STUDENT": "↩️ Unsubmitted",
               "CREATED": "Not submitted", "NEW": "Not submitted"}
TYPE_LABEL = {"mcq": "Multiple choice", "true_false": "True / False", "fill_blank": "Fill in the blank",
              "short_answer": "Short answer", "case_based": "Case study"}
DIFF_COLOR = {"easy": "green", "medium": "orange", "hard": "red"}

def demo_mode():
    return config.load_settings().get("demo", True)

def mode_courses():
    return {c["id"]: c["name"] for c in db.q("SELECT * FROM courses WHERE demo=? ORDER BY name", (1 if demo_mode() else 0,))}

def course_picker(key, label="Course"):
    cs = mode_courses()
    if not cs:
        st.info("No courses yet — go to **Connect & Sync** first."); return None
    return st.selectbox(label, list(cs), format_func=cs.get, key=key)

def fmt_due(iso):
    if not iso: return ""
    return dt.datetime.fromisoformat(iso).astimezone().strftime("%a %d %b, %H:%M")

def submission_status(r):
    if r["done"]: return STATE_LABEL.get(r["state"], "✅ Done")
    if r["days_left"] < 0: return "⚠️ Overdue"
    return STATE_LABEL.get(r.get("state") or "", "Not submitted")

def deadline_table(rows):
    if not rows:
        st.success("Nothing due. 🎉"); return
    df = pd.DataFrame([{
        "Course": r["course"], "Title": r["title"], "Type": KIND_ICON.get(r.get("kind"), r.get("kind") or ""),
        "Due": fmt_due(r["due"]), "Days left": r["days_left"], "Status": submission_status(r),
        "Open": r.get("link") or None} for r in rows])
    st.dataframe(df, hide_index=True, width="stretch",
                 column_config={"Open": st.column_config.LinkColumn("Open", display_text="Classroom ↗"),
                                "Days left": st.column_config.NumberColumn(format="%.1f")})

def lecture_label(i):
    return i["title"] + (f"  ·  {i['topic']}" if i["topic"] else "") + ("  (partly read)" if i["status"] == "partial" else "")

# ============================================================ sidebar
NAV = {"connect": "🔗  Connect & Sync", "notes": "📝  Notes", "quiz": "🧠  Quiz", "deadlines": "📅  Deadlines",
       "dashboard": "📊  Dashboard", "ask": "💬  Ask My Lectures", "settings": "⚙️  Settings"}
with st.sidebar:
    st.markdown('<div class="sp-logo">🧭 Study<span>Pilot</span></div><div class="sp-tag">Your AI tutor & coach</div>',
                unsafe_allow_html=True)
    keys = list(NAV)
    default = keys.index("settings") if not config.get_api_key() else 0
    page = st.radio("Navigate", keys, index=default, format_func=NAV.get, label_visibility="collapsed")
    st.divider()
    if not config.get_api_key():
        st.error("No Gemini key yet — add it in Settings.")
    _lst = store.lectures()
    _mc = mode_courses()
    st.caption(f"{'🧪 Demo mode' if demo_mode() else '🎓 Google Classroom'} · {len(_mc)} course(s)")
    if _lst.meta:
        pct = 100 * (len(_lst.meta) - _lst.pending_count()) / len(_lst.meta)
        st.caption(f"Search index {pct:.0f}% built")

# ============================================================ Connect & Sync
if page == "connect":
    hero("Connect & Sync", "Bring in your Google Classroom lectures, assignments and deadlines (read-only).")
    with st.container(border=True):
        demo = st.toggle("Demo mode (sample Biology course)", value=demo_mode())
        config.save_settings({"demo": demo})
        prog = st.empty()
        if demo:
            st.caption("Try everything with three sample lectures — no Google account needed.")
            if st.button("Load / sync demo course", type="primary"):
                n = guard(sync.sync_demo, lambda s: prog.info(s))
                if n is not None:
                    store.reload_all(); prog.success(f"Done. {n['processed']} new lecture(s) indexed.")
        else:
            st.caption("Reads PDF, Word, PowerPoint (incl. old .ppt), Google Docs/Slides, code files and YouTube captions.")
            if not config.CREDS_PATH.exists():
                st.warning(f"credentials.json not found. Put it here: {config.CREDS_PATH}")
            else:
                force = st.checkbox("Re-read everything (slow; normally only new/changed items are read)")
                if st.button("Sign in with Google & sync", type="primary"):
                    n = guard(sync.sync_classroom, lambda s: prog.info(s), force)
                    store.reload_all()
                    if n is not None:
                        prog.success(f"Done. {n['courses']} courses · {n['processed']} new/changed item(s) processed · "
                                     f"{n['indexed']} read · {n['problems']} could not be read (see 'Read?' below).")
                        if n.get("search_pending"):
                            st.info(f"Notes and quizzes are ready now. The search index still has {n['search_pending']} "
                                    "chunks to go (Gemini free-tier pacing); keyword search works meanwhile. "
                                    "It continues on the next sync or with the button on Ask My Lectures.")
                        if n.get("note"): st.caption(n["note"])
                    else:
                        st.info("Everything finished so far is saved. Click sync again to continue.")
    st.subheader("Your courses")
    for cid, cname in mode_courses().items():
        items = sync.items_for(cid)
        readable = sum(i["status"] in sync.READABLE for i in items)
        due = sum(1 for r in sync.deadlines(course_id=cid) if r["days_left"] >= 0)
        with st.expander(f"**{cname}**  —  {len(items)} items · {readable} readable · {due} upcoming deadline(s)"):
            if items:
                df = pd.DataFrame([{"Type": KIND_ICON.get(i.get("kind"), i.get("kind") or ""), "Title": i["title"],
                                    "Topic": i["topic"] or "", "Due": fmt_due(i["due"]),
                                    "Read?": STATUS_LABEL.get(i["status"], i["status"]),
                                    "Details": i.get("detail") or ""} for i in items])
                st.dataframe(df, hide_index=True, width="stretch")

# ============================================================ Notes
elif page == "notes":
    hero("Notes", "Study notes for one lecture at a time — every key point cites its page or slide.")
    left, right = st.columns([1, 2.2], gap="large")
    with left:
        cid = course_picker("nc")
        lid = None
        if cid:
            all_items = sync.items_for(cid)
            kinds = {"Lectures": ("material",), "Assignments": ("assignment", "quiz"), "All": tuple(KIND_ICON)}
            kf = st.segmented_control("Show", list(kinds), default="Lectures", key="nk") or "Lectures"
            items = [i for i in all_items if i["status"] in sync.READABLE and (i.get("kind") or "material") in kinds[kf]]
            if not items:
                st.info("No readable items of this type yet. Sync on **Connect & Sync**, or check its 'Read?' column.")
            else:
                byid = {i["id"]: i for i in items}
                lid = st.selectbox(f"Lecture ({len(items)})", list(byid), format_func=lambda k: lecture_label(byid[k]))
                if byid[lid].get("detail"): st.caption("📄 " + byid[lid]["detail"])
                go = st.button("✨ Make notes", type="primary", width="stretch")
            bad = [i for i in all_items if i["status"] not in sync.READABLE + ("no_text",)]
            if bad:
                with st.expander(f"{len(bad)} item(s) couldn't be read"):
                    for i in bad:
                        st.caption(f"**{i['title']}** — {STATUS_LABEL.get(i['status'], i['status'])}: {i.get('detail') or ''}")
    with right:
        notes = st.session_state.setdefault("notes", {})
        if lid and go:
            with st.spinner("Writing notes from this lecture..."):
                txt = guard(tutor.make_notes, lecture_id=lid)
            if txt: notes[lid] = txt
        if lid and notes.get(lid):
            with st.container(border=True):
                st.markdown(notes[lid])
            st.download_button("⬇️ Download notes (.md)", notes[lid], file_name=f"{byid[lid]['title'][:60]}.md")
        elif cid:
            st.markdown('<div class="sp-muted" style="padding-top:2.2rem">Pick a lecture on the left and click '
                        '<b>Make notes</b>. Notes are cached, so opening them again is instant.</div>', unsafe_allow_html=True)

# ============================================================ Quiz
elif page == "quiz":
    ss = st.session_state

    def start_quiz(params):
        ss.pop("results", None); ss.pop("mastery_before", None)
        p = params
        with st.spinner("The Tutor is writing your quiz..."):
            if p["source"] == "recommended":
                r = guard(coach.recommended_quiz, p["n"], p["cid"], 2, p["difficulty"], p["types"])
                if r is None: return
                qs, why = r
            else:
                qs = guard(tutor.make_quiz, p.get("topics"), p["n"], p["difficulty"], p["types"], True, p["cid"],
                           p.get("lecture_ids"))
                if qs is None: return
                why = []
        if not qs:
            st.warning("Couldn't build questions from that selection — try other lectures."); return
        ss["quiz"], ss["why"], ss["quiz_params"] = qs, why, p
        st.rerun()

    quiz, results = ss.get("quiz"), ss.get("results")

    # ---------------- step 1: build
    if not quiz:
        hero("Quiz", "Quiz yourself on the lectures you choose — or let the Coach target your weak spots.")
        cid = course_picker("qc")
        if cid:
            with st.container(border=True):
                step(1, "What should the quiz cover?")
                src = st.segmented_control("Source", ["📚 Choose lectures", "🎯 Recommended for me", "🏷️ By topic"],
                                           default="📚 Choose lectures", key="qsrc", label_visibility="collapsed") or "📚 Choose lectures"
                params = dict(cid=cid)
                ready = False
                if src.startswith("📚"):
                    params["source"] = "lectures"
                    readable = sync.readable_items(cid)
                    kinds = {"Lectures": ("material",), "Assignments": ("assignment", "quiz"), "All": tuple(KIND_ICON)}
                    kf = st.segmented_control("Show", list(kinds), default="Lectures", key="qk") or "Lectures"
                    items = [i for i in readable if (i.get("kind") or "material") in kinds[kf]]
                    byid = {i["id"]: i for i in items}
                    if not items:
                        st.info("No readable items of this type in this course yet.")
                    else:
                        allsel = st.checkbox(f"All {len(items)} in this list", key=f"qall_{cid}_{kf}")
                        chosen = list(byid) if allsel else st.multiselect(
                            "Lectures", list(byid), format_func=lambda k: lecture_label(byid[k]), key=f"ql_{cid}_{kf}",
                            placeholder="Pick one or more lectures…", label_visibility="collapsed")
                        params["lecture_ids"] = chosen
                        params["scope"] = (byid[chosen[0]]["title"] if len(chosen) == 1 else f"{len(chosen)} lectures") if chosen else ""
                        ready = bool(chosen)
                elif src.startswith("🎯"):
                    params["source"] = "recommended"
                    plan = [p for p in coach.plan(cid) if p["topic"] != "Course admin"][:2]
                    if plan:
                        st.markdown("The Coach will focus on:")
                        for p in plan:
                            st.markdown(f"- **{p['topic']}** — mastery {p['mastery']:.0f}/100 · {', '.join(p['reasons'])}")
                        params["scope"] = " & ".join(p["topic"] for p in plan)
                        ready = True
                    else:
                        st.info("Nothing to recommend yet — sync some lectures first.")
                else:
                    params["source"] = "topics"
                    topics = [t for t in tutor.topics_for(cid) if t != "Course admin"]
                    chosen = st.multiselect("Topics", topics, placeholder="Pick one or more topics…", label_visibility="collapsed")
                    params["topics"], params["scope"] = chosen, ", ".join(chosen)
                    ready = bool(chosen)

                st.write("")
                step(2, "Settings")
                c1, c2 = st.columns([1, 1], gap="large")
                params["n"] = c1.slider("Number of questions", 3, 15, 5)
                diff = c2.segmented_control("Difficulty", ["Easy", "Medium", "Hard"], default="Medium") or "Medium"
                params["difficulty"] = diff.lower()
                types = st.pills("Question types", list(TYPE_LABEL), default=["mcq", "true_false", "fill_blank", "short_answer"],
                                 format_func=TYPE_LABEL.get, selection_mode="multi")
                params["types"] = types or ["mcq", "true_false"]
                st.write("")
                if st.button("Start quiz →", type="primary", width="stretch", disabled=not ready):
                    start_quiz(params)

    # ---------------- step 2: answer
    elif not results:
        p = ss["quiz_params"]
        top_l, top_r = st.columns([4, 1])
        top_l.markdown(f"## 🧠 {p.get('scope') or 'Quiz'}")
        if top_r.button("✕ Discard quiz", width="stretch"):
            ss.pop("quiz"); st.rerun()
        if ss.get("why"):
            st.caption("Coach's focus: " + "; ".join(f"**{w['topic']}** ({', '.join(w['reasons'])})" for w in ss["why"]))
        answered = sum(bool(str(ss.get(f"a{q['id']}") or "").strip()) for q in quiz)
        st.progress(answered / len(quiz), text=f"{answered} of {len(quiz)} answered")
        for i, q in enumerate(quiz, 1):
            with st.container(border=True):
                h1, h2 = st.columns([5, 1.3])
                with h1:
                    st.markdown(f"<span class='sp-muted'>Question {i} of {len(quiz)}</span>", unsafe_allow_html=True)
                    b = st.columns([1, 1, 3])
                    b[0].badge(TYPE_LABEL.get(q["type"], q["type"]), color="blue")
                    b[1].badge(q.get("difficulty", "").capitalize() or "—", color=DIFF_COLOR.get(q.get("difficulty"), "gray"))
                    if q.get("lecture_title"): b[2].caption(f"📘 {q['lecture_title']}")
                with h2.popover("⚑ Report", width="stretch"):
                    why = st.text_input("What's wrong with this question?", key=f"rw{q['id']}")
                    if st.button("Send report", key=f"r{q['id']}"):
                        db.x("INSERT INTO feedback(question_id, note, ts) VALUES(?,?,?)", (q["id"], why or "reported", time.time()))
                        db.x("UPDATE questions SET reported=1 WHERE id=?", (q["id"],))
                        st.success("Thanks — it won't be reused.")
                st.markdown(f"<div class='sp-q'>{q['question']}</div>", unsafe_allow_html=True)
                if q["options"]:
                    st.radio("Answer", q["options"], index=None, key=f"a{q['id']}", label_visibility="collapsed")
                elif q["type"] == "fill_blank":
                    st.text_input("Answer", key=f"a{q['id']}", placeholder="Type the missing word(s)…", label_visibility="collapsed")
                else:
                    st.text_area("Answer", key=f"a{q['id']}", placeholder="Write your answer in your own words…",
                                 label_visibility="collapsed", height=90)
        left = len(quiz) - answered
        if left:
            st.caption(f"{left} question(s) unanswered — they'll count as wrong.")
        if st.button("Submit answers ✓", type="primary", width="stretch"):
            topics = {(q["topic"], c) for q in quiz for c in [p["cid"]]}
            ss["mastery_before"] = {t: (db.q("SELECT score FROM topic_mastery WHERE topic=? AND course_id=?", t) or [{"score": 50.0}])[0]["score"]
                                    for t in topics}
            answers = [dict(question_id=q["id"], answer=str(ss.get(f"a{q['id']}") or "")) for q in quiz]
            with st.spinner("The Coach is grading your answers..."):
                r = guard(coach.grade_attempt, answers)
            if r:
                ss["results"] = r; st.rerun()

    # ---------------- step 3: results
    else:
        p = ss["quiz_params"]
        res = results
        ok = sum(r["verdict"] == "correct" for r in res)
        part = sum(r["verdict"] == "partial" for r in res)
        bad = len(res) - ok - part
        pct = round(100 * (ok + 0.5 * part) / len(res))
        msg = "Excellent work! 🎉" if pct >= 80 else ("Good effort — a few things to review." if pct >= 50 else "Keep going — let's fix these gaps.")
        st.markdown(f"## Results · {p.get('scope') or 'Quiz'}")
        with st.container(border=True):
            c0, c1, c2, c3 = st.columns([1.4, 1, 1, 1])
            c0.markdown(f"<div class='sp-muted'>Your score</div><div class='sp-score'>{pct}%</div><div class='sp-muted'>{msg}</div>",
                        unsafe_allow_html=True)
            c1.metric("✅ Correct", ok)
            c2.metric("🟡 Partly right", part)
            c3.metric("❌ Wrong", bad)
            before = ss.get("mastery_before") or {}
            changes = []
            for (topic, c), old in before.items():
                new = (db.q("SELECT score FROM topic_mastery WHERE topic=? AND course_id=?", (topic, c)) or [{"score": old}])[0]["score"]
                changes.append(f"**{topic}** {old:.0f} → {new:.0f} {'📈' if new > old else ('📉' if new < old else '')}")
            if changes:
                st.caption("Mastery: " + " · ".join(changes))

        view = st.segmented_control("Show", ["All questions", "Mistakes only"], default="All questions", key="rv") or "All questions"
        for i, r in enumerate(res, 1):
            if view == "Mistakes only" and r["verdict"] == "correct":
                continue
            q = r["question"]
            icon = {"correct": "✅", "partial": "🟡", "incorrect": "❌"}[r["verdict"]]
            with st.expander(f"{icon}  Q{i}. {q['question'][:110]}{'…' if len(q['question']) > 110 else ''}",
                             expanded=r["verdict"] != "correct"):
                if len(q["question"]) > 110:
                    st.markdown(f"**{q['question']}**")
                a, b = st.columns(2)
                a.markdown(f"<div class='sp-muted'>Your answer</div>{r['answer'] or '—'}", unsafe_allow_html=True)
                if r["verdict"] != "correct":
                    b.markdown(f"<div class='sp-muted'>Correct answer</div><b>{q['correct_answer']}</b>", unsafe_allow_html=True)
                if r.get("repeated"):
                    st.warning(f"🔁 You've made this kind of mistake before: {r['repeated']}")
                expl = r.get("explanation") or q.get("explanation")
                if r["verdict"] != "correct" or expl:
                    st.info(expl or r["reason"])
                if r["verdict"] == "partial":
                    st.caption(r["reason"])
                if q.get("citations"):
                    st.caption("📖 Source: " + " ".join(q["citations"]))
        st.write("")
        b1, b2, b3 = st.columns(3)
        if b1.button("🎯 Practise my weak spots", type="primary", width="stretch"):
            start_quiz(dict(p, source="recommended"))
        if b2.button("↻ New questions, same selection", width="stretch"):
            start_quiz(p)
        if b3.button("📚 Build a different quiz", width="stretch"):
            ss.pop("quiz"); ss.pop("results"); st.rerun()

# ============================================================ Deadlines
elif page == "deadlines":
    hero("Deadlines", "Assignments and quizzes with a due date, and whether you've turned them in.")
    mc = mode_courses()
    remaining = st.toggle("Only show work I haven't turned in", value=True)
    rows = [r for r in sync.deadlines(remaining_only=remaining) if r["course_id"] in mc]
    upcoming = [r for r in rows if r["days_left"] >= 0]
    overdue = [r for r in rows if r["days_left"] < 0 and not r["done"]]
    c1, c2, c3 = st.columns(3)
    c1.metric("Due in 7 days", sum(r["days_left"] <= 7 for r in upcoming if not r["done"]))
    c2.metric("Upcoming (not turned in)", sum(not r["done"] for r in upcoming))
    c3.metric("Overdue", len(overdue))
    st.subheader("Upcoming")
    deadline_table(upcoming)
    if overdue or not remaining:
        st.subheader("Past due date")
        deadline_table([r for r in rows if r["days_left"] < 0])
    st.caption("Status comes from your Classroom submissions. Work without a due date isn't listed.")

# ============================================================ Dashboard
elif page == "dashboard":
    hero("Dashboard", "How you're doing, what's due, and what to study next.")
    mc = mode_courses()
    pick = st.selectbox("Course", [None] + list(mc), format_func=lambda k: "All courses" if k is None else mc[k])
    soon = [r for r in sync.deadlines() if r["course_id"] in mc and 0 <= r["days_left"] <= 7 and (pick is None or r["course_id"] == pick)]
    m = [r for r in db.q("SELECT * FROM topic_mastery") if r["course_id"] in mc and (pick is None or r["course_id"] == pick)]
    att = db.q("SELECT a.correct FROM attempts a JOIN questions q ON q.id=a.question_id WHERE q.course_id IN (%s)"
               % ",".join("?" * len(mc)), tuple(mc)) if mc else []
    k1, k2, k3, k4 = st.columns(4)
    k1.metric("Questions answered", len(att))
    k2.metric("Accuracy", f"{100 * sum(a['correct'] == 'correct' for a in att) / len(att):.0f}%" if att else "—")
    k3.metric("Topics tracked", len(m))
    k4.metric("Due this week", len(soon))
    st.write("")
    left, right = st.columns([1.5, 1], gap="large")
    with left:
        st.subheader("Mastery by topic")
        if m:
            st.bar_chart(pd.DataFrame(m).set_index("topic")[["score"]], y_label="mastery (0-100)", height=300)
        else:
            st.info("Take a quiz to see your mastery here.")
    with right:
        st.subheader("Study next")
        plan = [p for p in coach.plan(pick) if p["course_id"] in mc and p["topic"] != "Course admin"][:5]
        for p in plan:
            with st.container(border=True):
                st.markdown(f"**{p['topic']}**  \n<span class='sp-muted'>{mc[p['course_id']]}</span>", unsafe_allow_html=True)
                st.progress(p["mastery"] / 100, text=f"Mastery {p['mastery']:.0f} · {', '.join(p['reasons'])}")
        if not plan: st.caption("Nothing yet.")
    st.subheader(f"Due in the next 7 days ({len(soon)})")
    deadline_table(soon)
    c1, c2 = st.columns(2, gap="large")
    with c1:
        st.subheader("Weekly report")
        if st.button("Generate weekly report"):
            with st.spinner("The Coach is writing your report..."):
                r = guard(coach.weekly_report)
            if r: st.session_state["report"] = r
            elif r is None: st.caption("No quiz activity in the last 7 days yet.")
        rep = st.session_state.get("report")
        if rep:
            with st.container(border=True):
                st.markdown(f"**{rep.headline}**")
                st.markdown("**Strengths**\n" + "\n".join(f"- {x}" for x in rep.strengths))
                st.markdown("**Needs work**\n" + "\n".join(f"- {x}" for x in rep.weaknesses))
                st.markdown("**Next week**\n" + "\n".join(f"- {x}" for x in rep.next_week_plan))
    with c2:
        st.subheader("Exam prep")
        days = st.number_input("Days until the exam", 1, 60, 7)
        if st.button("Build schedule"):
            for d in coach.exam_plan(int(days), pick):
                st.markdown(f"**Day {d['day']}** — " + "; ".join(d["tasks"]))

# ============================================================ Ask
elif page == "ask":
    hero("Ask My Lectures", "Answers come only from your own lecture material, with citations.")
    mc = mode_courses()
    c1, c2 = st.columns([2, 1])
    ask_cid = c1.selectbox("Search in", [None] + list(mc), format_func=lambda k: "All my courses" if k is None else mc[k])
    pend = store.lectures().pending_count()
    if pend:
        if c2.button("Finish search index", width="stretch"):
            bar = st.empty()
            with st.spinner("Indexing (paced for the Gemini free tier, may take a few minutes)..."):
                done, left, why = store.lectures().embed_pending(lambda s: bar.caption(s))
            (st.warning(f"Paused with {left} left: {why}") if why else st.success("Search index complete."))
        st.caption(f"{pend} chunks aren't in the meaning-based index yet — keyword search still covers them.")
    hist = st.session_state.setdefault("chat", [])
    for role, txt in hist:
        st.chat_message(role).markdown(txt)
    qn = st.chat_input("Ask a question about your lectures")
    if qn:
        st.chat_message("user").markdown(qn); hist.append(("user", qn))
        def ask():
            hits = store.lectures().hybrid_search(qn, {"course_id": ask_cid}, k=12)
            hits = [h for h in hits if h["course_id"] in mc][:6]
            # nothing relevant: no hits, or only weak meaning-matches and no keyword match
            if not hits or (max(h["cosine"] for h in hits) < 0.5 and max(h["bm25"] for h in hits) < 1.0):
                return "Not found in your lectures."
            return llm.llm_call(f"<context>\n{store.context_block(hits)}\n</context>\n\nQuestion: {qn}", system=ASK_SYSTEM, model=config.MODEL_MAIN)
        with st.spinner("Searching your lectures..."):
            a = guard(ask)
        if a:
            st.chat_message("assistant").markdown(a); hist.append(("assistant", a))

# ============================================================ Settings
else:
    hero("Settings", f"Data folder: {config.APP_DIR}")
    with st.container(border=True):
        st.markdown("**Gemini API key** — " + ("✅ set" if config.get_api_key() else "❌ missing"))
        k = st.text_input("Gemini API key", type="password", placeholder="Paste key (saved to .env next to the app)",
                          label_visibility="collapsed")
        if st.button("Save key") and k.strip():
            config.set_api_key(k); llm.reset_client(); st.success("Saved.")
    with st.container(border=True):
        st.markdown("**Models**")
        c1, c2, c3 = st.columns(3)
        mm = c1.text_input("Main model", config.MODEL_MAIN)
        mf = c2.text_input("Fast model", config.MODEL_FAST)
        me = c3.text_input("Embedding model", config.MODEL_EMBED)
        if st.button("Save models"):
            config.save_settings(dict(MODEL_MAIN=mm, MODEL_FAST=mf, MODEL_EMBED=me))
            config.MODEL_MAIN, config.MODEL_FAST, config.MODEL_EMBED = mm, mf, me; st.success("Saved.")
    with st.expander("Danger zone"):
        st.caption("Deletes all synced lectures, quizzes, mastery and the search index. Google sign-in and your key are kept.")
        if st.button("Reset all study data"):
            db.reset_all()
            for f in ("vectors.npy", "chunks.json", "mistakes_vectors.npy", "mistakes.json"):
                (config.DATA_DIR / f).unlink(missing_ok=True)
            store.reload_all(); st.success("Cleared.")
