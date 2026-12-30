"""Entry point for the .exe (and for StudyPilot.bat)."""
import os, sys, socket, threading, time, webbrowser
from pathlib import Path

def free_port():
    s = socket.socket(); s.bind(("127.0.0.1", 0)); p = s.getsockname()[1]; s.close(); return p

def base_dir():
    return Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))

def selftest():
    sys.path.insert(0, str(base_dir()))
    import config, llm, pandas, numpy, pypdf, docx, pptx, rank_bm25, youtube_transcript_api, olefile
    import googleapiclient.discovery, google_auth_oauthlib.flow
    from db import models; from rag import store; from ingest import extract, chunker, pipeline
    from classroom import sync; from agents import agent1_tutor, agent2_coach, prompts
    pages = extract.extract_file(config.DEMO_DIR / "Lecture1_Photosynthesis.pptx") + extract.extract_file(config.DEMO_DIR / "Lecture2_Cellular_Respiration.docx")
    print("SELFTEST OK pages:", len(pages), "demo:", config.DEMO_DIR, "data:", config.DATA_DIR)

def main():
    if "--selftest" in sys.argv:
        return selftest()
    import config  # sets up data dir next to exe
    port = free_port()
    app = str(base_dir() / "app.py")
    sys.path.insert(0, str(base_dir()))
    threading.Thread(target=lambda: (time.sleep(3), webbrowser.open(f"http://localhost:{port}")), daemon=True).start()
    from streamlit.web import cli as stcli
    sys.argv = ["streamlit", "run", app, f"--server.port={port}", "--server.headless=true",
                "--global.developmentMode=false", "--browser.gatherUsageStats=false", "--server.fileWatcherType=none",
                "--theme.base=light", "--theme.primaryColor=#4F46E5", "--theme.backgroundColor=#FFFFFF",
                "--theme.secondaryBackgroundColor=#F4F5FB", "--theme.textColor=#1F2937"]
    sys.exit(stcli.main())

if __name__ == "__main__":
    import multiprocessing; multiprocessing.freeze_support()
    main()


