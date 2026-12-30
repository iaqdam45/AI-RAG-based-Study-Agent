import re, logging
from pathlib import Path
log = logging.getLogger("studypilot")
logging.getLogger("pypdf").setLevel(logging.ERROR)  # pypdf font warnings are noise

def extract_pdf(path):
    from pypdf import PdfReader
    return [(i + 1, (p.extract_text() or "")) for i, p in enumerate(PdfReader(str(path)).pages)]

def extract_docx(path):
    import docx
    d = docx.Document(str(path))
    text = "\n".join(p.text for p in d.paragraphs if p.text.strip())
    # split into pseudo-pages of ~3000 chars
    return [(i // 3000 + 1, text[i:i + 3000]) for i in range(0, max(len(text), 1), 3000)]

def extract_pptx(path):
    from pptx import Presentation
    out = []
    for i, s in enumerate(Presentation(str(path)).slides, 1):
        t = []
        for sh in s.shapes:
            if sh.has_text_frame:
                t.append(sh.text_frame.text)
        if s.has_notes_slide:
            t.append(s.notes_slide.notes_text_frame.text)
        out.append((i, "\n".join(t)))
    return out

def _clean(s):
    s = re.sub(r"\x13[^\x14\x15]*\x14?", "", s)          # Word field codes
    s = s.replace("\r", "\n").replace("\x0b", "\n")
    return re.sub(r"[\x00-\x08\x0c\x0e-\x1f\x15\x07]", " ", s)

def extract_ppt(path):
    """Legacy PowerPoint 97-2003 (.ppt): reads text atoms from the 'PowerPoint Document' stream, per slide."""
    import olefile, struct
    with olefile.OleFileIO(str(path)) as ole:
        data = ole.openstream("PowerPoint Document").read()
    slwt, boxes = [], []   # pass A: SlideListWithText texts; pass B: texts inside each Slide container

    def walk(start, end, in_slwt, in_slide):
        i = start
        while i + 8 <= end:
            verinst, rtype, rlen = struct.unpack_from("<HHI", data, i)
            body, nxt = i + 8, min(i + 8 + rlen, end)
            if verinst & 0xF == 0xF:                     # container
                if rtype == 0x0FF0:                       # SlideListWithText (instance 0 = slides)
                    walk(body, nxt, (verinst >> 4) == 0, in_slide)
                elif rtype == 0x03EE:                     # Slide
                    boxes.append([]); walk(body, nxt, in_slwt, True)
                elif rtype in (0x03F0, 0x03F8, 0x0FC9):   # Notes, MainMaster, Handout -> skip
                    pass
                else:
                    walk(body, nxt, in_slwt, in_slide)
            else:
                txt = None
                if rtype == 0x0FA0: txt = data[body:nxt].decode("utf-16-le", "ignore")
                elif rtype == 0x0FA8: txt = data[body:nxt].decode("latin-1", "ignore")
                if in_slwt and rtype == 0x03F3: slwt.append([])          # SlidePersistAtom = new slide
                elif txt:
                    if in_slwt and slwt: slwt[-1].append(txt)
                    elif in_slide and boxes: boxes[-1].append(txt)
            i = nxt
    walk(0, len(data), False, False)
    best = slwt if sum(map(len, map("".join, slwt))) >= sum(map(len, map("".join, boxes))) else boxes
    return [(n, _clean("\n".join(t))) for n, t in enumerate(best, 1)]

def extract_doc(path):
    """Legacy Word 97-2003 (.doc): text via the FIB piece table."""
    import olefile, struct
    with olefile.OleFileIO(str(path)) as ole:
        wd = ole.openstream("WordDocument").read()
        flags = struct.unpack_from("<H", wd, 0x0A)[0]
        tbl_name = "1Table" if flags & 0x0200 else "0Table"
        tbl = ole.openstream(tbl_name).read() if ole.exists(tbl_name) else b""
    fc_clx, lcb_clx = struct.unpack_from("<II", wd, 0x01A2)
    clx, i, parts = tbl[fc_clx:fc_clx + lcb_clx], 0, []
    while i < len(clx) and clx[i] == 0x01:              # skip Prc entries
        i += 3 + struct.unpack_from("<H", clx, i + 1)[0]
    if i < len(clx) and clx[i] == 0x02:
        lcb = struct.unpack_from("<I", clx, i + 1)[0]
        plc = clx[i + 5:i + 5 + lcb]
        n = (lcb - 4) // 12
        cps = struct.unpack_from(f"<{n + 1}I", plc, 0)
        for k in range(n):
            fc = struct.unpack_from("<I", plc, 4 * (n + 1) + 8 * k + 2)[0]
            cnt = cps[k + 1] - cps[k]
            if fc & 0x40000000:
                off = (fc & ~0x40000000) // 2
                parts.append(wd[off:off + cnt].decode("cp1252", "ignore"))
            else:
                parts.append(wd[fc:fc + 2 * cnt].decode("utf-16-le", "ignore"))
    text = _clean("".join(parts))
    return [(i // 3000 + 1, text[i:i + 3000]) for i in range(0, max(len(text), 1), 3000)]

TEXT_EXT = (".txt", ".md", ".py", ".java", ".c", ".cpp", ".h", ".cs", ".js", ".ts", ".json", ".csv", ".sql", ".xml", ".r", ".m")

def _paginate(t):
    return [(i // 3000 + 1, t[i:i + 3000]) for i in range(0, max(len(t), 1), 3000)]

def extract_text_file(path):
    return _paginate(Path(path).read_text(encoding="utf-8", errors="ignore"))

def extract_html(path):
    import html
    t = Path(path).read_text(encoding="utf-8", errors="ignore")
    t = re.sub(r"(?is)<(script|style).*?</\1>", " ", t)
    return _paginate(html.unescape(re.sub(r"<[^>]+>", " ", t)))

def extract_ipynb(path):
    """Jupyter notebook: markdown + code cells, one 'page' per cell group."""
    import json
    nb = json.loads(Path(path).read_text(encoding="utf-8", errors="ignore"))
    cells = ["".join(c.get("source", [])) if isinstance(c.get("source"), list) else c.get("source", "")
             for c in nb.get("cells", [])]
    return _paginate("\n\n".join(c for c in cells if c.strip()))

def youtube_id(url):
    m = re.search(r"(?:v=|youtu\.be/|embed/)([\w-]{11})", url)
    return m.group(1) if m else None

def extract_youtube(url):
    vid = youtube_id(url)
    if not vid:
        return []
    from youtube_transcript_api import YouTubeTranscriptApi
    try:
        tr = YouTubeTranscriptApi().fetch(vid)
        snippets = [(s.start, s.text) for s in tr]
    except Exception as e:
        log.warning("YouTube transcript unavailable for %s: %s", vid, e)
        return []
    # group into ~2-minute pages
    pages, cur, start = [], [], 0
    for t, txt in snippets:
        if t - start > 120 and cur:
            pages.append((int(start // 60) + 1, " ".join(cur))); cur, start = [], t
        cur.append(txt)
    if cur:
        pages.append((int(start // 60) + 1, " ".join(cur)))
    return pages

def extract_file(path):
    """Returns list of (page_or_slide, text). Never raises."""
    p = Path(path)
    ext = p.suffix.lower()
    try:
        if ext == ".pdf": return extract_pdf(p)
        if ext == ".docx": return extract_docx(p)
        if ext == ".pptx": return extract_pptx(p)
        if ext in TEXT_EXT: return extract_text_file(p)
        if ext in (".html", ".htm"): return extract_html(p)
        if ext == ".ipynb": return extract_ipynb(p)
        if ext == ".ppt": return extract_ppt(p)
        if ext == ".doc": return extract_doc(p)
    except Exception as e:
        log.warning("Extraction failed for %s: %s", p.name, e)
        return []
    log.info("Skipping unsupported file type: %s", p.name)
    return []

def unit_label(path):
    ext = Path(path).suffix.lower()
    return "slide" if ext == ".pptx" else ("min" if ext == "yt" else "page")
