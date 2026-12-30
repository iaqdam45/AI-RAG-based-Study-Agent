import sys, os
from pathlib import Path

def app_dir() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).parent
    return Path(__file__).resolve().parent

APP_DIR = app_dir()
DATA_DIR = APP_DIR / "data"
DATA_DIR.mkdir(exist_ok=True)
DB_PATH = DATA_DIR / "studypilot.db"
ENV_PATH = APP_DIR / ".env"
CREDS_PATH = APP_DIR / "credentials.json"
TOKEN_PATH = APP_DIR / "token.json"
DEMO_DIR = APP_DIR / "demo_data"
if not DEMO_DIR.exists() and getattr(sys, "frozen", False):
    _alt = Path(getattr(sys, "_MEIPASS", APP_DIR)) / "demo_data"
    if _alt.exists():
        DEMO_DIR = _alt

# Models (chosen from client.models.list(); overridable in Settings via data/settings.json)
MODEL_MAIN = "gemini-3.5-flash"
MODEL_FAST = "gemini-3.5-flash-lite"
MODEL_EMBED = "gemini-embedding-001"

import json as _json
_S = DATA_DIR / "settings.json"
def load_settings() -> dict:
    try:
        return _json.loads(_S.read_text())
    except Exception:
        return {}
def save_settings(d: dict):
    s = load_settings(); s.update(d); _S.write_text(_json.dumps(s))
_s = load_settings()
MODEL_MAIN = _s.get("MODEL_MAIN", MODEL_MAIN)
MODEL_FAST = _s.get("MODEL_FAST", MODEL_FAST)
MODEL_EMBED = _s.get("MODEL_EMBED", MODEL_EMBED)

def get_api_key() -> str | None:
    k = os.environ.get("GEMINI_API_KEY")
    if k:
        return k
    if ENV_PATH.exists():
        for line in ENV_PATH.read_text(encoding="utf-8", errors="ignore").splitlines():
            if line.strip().startswith("GEMINI_API_KEY"):
                v = line.split("=", 1)[1].strip().strip('"').strip("'")
                if v:
                    return v
    return None

def set_api_key(key: str):
    lines = []
    if ENV_PATH.exists():
        lines = [l for l in ENV_PATH.read_text(encoding="utf-8", errors="ignore").splitlines() if not l.startswith("GEMINI_API_KEY")]
    lines.append(f"GEMINI_API_KEY={key.strip()}")
    ENV_PATH.write_text("\n".join(lines) + "\n", encoding="utf-8")
    os.environ["GEMINI_API_KEY"] = key.strip()

EMBED_DIM = 768   # gemini-embedding-001 supports reduced dimensions; 4x smaller than the 3072 default
CHUNK_TOKENS = 500
CHUNK_OVERLAP = 50

