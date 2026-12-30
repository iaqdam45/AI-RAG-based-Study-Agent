import time, re, random, logging, collections
import numpy as np
from google import genai
from google.genai import types
import config

log = logging.getLogger("studypilot")

class RateLimitError(Exception):
    """Gemini quota/overload. .daily is True when the per-day quota is used up."""
    def __init__(self, msg, daily=False):
        super().__init__(msg)
        self.daily = daily

_client = None
def client():
    global _client
    if _client is None:
        key = config.get_api_key()
        if not key:
            raise RuntimeError("GEMINI_API_KEY missing. Add it in Settings.")
        _client = genai.Client(api_key=key, http_options=types.HttpOptions(timeout=60000))
    return _client

def reset_client():
    global _client
    _client = None

RETRYABLE = ("429", "503", "500", "504", "RESOURCE_EXHAUSTED", "UNAVAILABLE", "timed out", "Timeout", "DEADLINE")
_last = 0.0

def _retry(fn, tries=5, max_wait=65):
    global _last
    delay = 2.0
    for attempt in range(tries):
        wait = 0.5 - (time.time() - _last)
        if wait > 0:
            time.sleep(wait)
        try:
            r = fn()
            _last = time.time()
            return r
        except Exception as e:
            _last = time.time()
            s = str(e)
            if not any(c in s for c in RETRYABLE):
                raise
            log.warning("gemini retry %s: %s", attempt, s[:100].replace("\n", " "))
            if "PerDay" in s:  # daily quota: retrying today is pointless
                raise RateLimitError("Gemini free-tier DAILY limit reached. Everything done so far is saved; "
                                     "continue tomorrow (or use a paid key).", daily=True) from e
            if attempt == tries - 1:
                raise RateLimitError("Gemini free-tier limit reached. Please wait a minute and try again.") from e
            m = re.search(r"retryDelay['\"]?:\s*['\"](\d+(?:\.\d+)?)s", s)   # Google tells us how long to wait
            time.sleep(min(max_wait, float(m.group(1)) + 1) if m else delay + random.random())
            delay *= 2

def llm_call(prompt, system=None, model=None, schema=None, temperature=0.4):
    """Text call; if schema (pydantic class) given -> JSON mode, returns parsed object.
    Falls back to the fast model if the main model stays overloaded (503/504)."""
    cfg = dict(system_instruction=system, temperature=temperature)
    if schema is not None:
        cfg.update(response_mime_type="application/json", response_schema=schema)
    conf = types.GenerateContentConfig(**cfg)
    chain = [model or config.MODEL_MAIN]
    for m in (config.MODEL_FAST, "gemini-3.1-flash-lite"):
        if m not in chain: chain.append(m)
    last = None
    for i, m in enumerate(chain):
        try:
            r = _retry(lambda: client().models.generate_content(model=m, contents=prompt, config=conf),
                       tries=5 if i == len(chain) - 1 else 2)
            break
        except RateLimitError as e:
            if e.daily and i == len(chain) - 1: raise
            last = e
    else:
        raise last
    if schema is None:
        return r.text or ""
    if getattr(r, "parsed", None) is not None:
        return r.parsed
    return schema.model_validate_json(r.text)

# ---- embeddings: free tier allows ~30k tokens/minute, so we pace ourselves ----
EMBED_TPM = 24000            # stay safely under the per-minute token limit
_window = collections.deque()  # (time, tokens)

def _pace(tokens):
    while True:
        now = time.time()
        while _window and now - _window[0][0] > 60:
            _window.popleft()
        used = sum(t for _, t in _window)
        if used + tokens <= EMBED_TPM or not _window:
            _window.append((now, tokens)); return
        time.sleep(max(0.5, 60 - (now - _window[0][0]) + 0.2))

def embed(texts, max_tokens_per_batch=8000):
    """Returns L2-normalised float32 array (len(texts), EMBED_DIM). Raises RateLimitError when quota is gone."""
    conf = types.EmbedContentConfig(output_dimensionality=config.EMBED_DIM)
    out, batch, btok = [], [], 0
    def flush():
        nonlocal batch, btok
        if not batch: return
        _pace(btok)
        part = list(batch)
        r = _retry(lambda: client().models.embed_content(model=config.MODEL_EMBED, contents=part, config=conf), tries=6)
        out.extend([e.values for e in r.embeddings])
        batch, btok = [], 0
    for t in texts:
        t = t[:6000]                       # ~1.5k tokens, under the model's input limit
        tok = len(t) // 4 + 1
        if batch and (btok + tok > max_tokens_per_batch or len(batch) >= 100):
            flush()
        batch.append(t); btok += tok
    flush()
    a = np.array(out, dtype="float32").reshape(len(out), -1)
    n = np.linalg.norm(a, axis=1, keepdims=True); n[n == 0] = 1
    return a / n
