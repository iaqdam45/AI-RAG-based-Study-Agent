import re

def _tok(s): return len(s) // 4  # rough token estimate

def chunk_pages(pages, size=500, overlap=50):
    """pages: list of (page, text) -> list of (page, chunk_text, needs_ocr). Near-empty pages flagged."""
    out = []
    for page, text in pages:
        text = re.sub(r"\s+", " ", text or "").strip()
        if len(text) < 30:
            out.append((page, "", True)); continue
        words = text.split(" ")
        step_w = max(1, int(size * 0.75)); ov_w = int(overlap * 0.75)
        i = 0
        while i < len(words):
            part = " ".join(words[i:i + step_w])
            out.append((page, part, False))
            if i + step_w >= len(words): break
            i += step_w - ov_w
    return out
