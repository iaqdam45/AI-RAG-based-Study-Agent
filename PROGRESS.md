# Progress
All phases done; stretch goals not started (notes caching in SQLite is already implemented).

- Phases 1-6: done and tested in demo mode (sync -> ingest -> notes -> quiz -> grade -> mastery -> recommended quiz -> weekly report).
- Phase 7: done. dist\StudyPilot\StudyPilot.exe (onedir) serves HTTP 200 / health ok, and `StudyPilot.exe --selftest` imports every module cleanly. Zip: StudyPilot_Windows.zip.
- Not verified: real Google sign-in, and a full keyed UI session inside the exe (key deliberately not in dist).
- Models: main gemini-3.5-flash, fast gemini-3.5-flash-lite, embed gemini-embedding-001 (3.6-3.8 flash were overloaded).
- Fallback StudyPilot.bat exists.

Final summary:
1. StudyPilot (Tutor + Coach agents, numpy+BM25 RAG, Gemini) is built; run dist\StudyPilot\StudyPilot.exe.
2. Demo mode (3 sample Biology lectures) passes the full end-to-end loop.
3. Weak topics and deadlines drive the "Recommended for me" quiz.
4. README.md covers running, credentials.json and the API key.
5. MORNING_TODO.md lists what only you can test.

## Update 2026-12-20 (Classroom fixes)
- Fixed: lecture attachments (PDF/DOCX/PPTX/Google Docs/Slides) were all skipped because Classroom gives no file type; now looked up in Drive. Real account: 175 of 229 items readable (was 8).
- Added: legacy .ppt/.doc, code/notebook/html/csv files; per-item "Read?" + reason; item types; Deadlines page with turned-in status (73 deadlines, 14 upcoming not turned in); per-lecture notes verified on a 23-page PDF (37 page citations).
- Changed: sync no longer spends Gemini quota; embeddings back-filled at free-tier pace (400/5070 done; continues on next sync or via 'Finish search index').
- Exe rebuilt + selftest OK. Data synced from source lives in C:\studypilot\data (the exe uses dist\StudyPilot\data).
