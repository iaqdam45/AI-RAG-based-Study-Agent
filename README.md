# StudyPilot

A 2-agent study assistant (Tutor + Coach) that reads your Google Classroom lectures, makes cited notes and quizzes, grades you, remembers your mistakes and plans what to study next. Powered by the Gemini API with RAG over your own lecture material.

## Run the .exe
1. Unzip `StudyPilot_Windows.zip` anywhere (keep the folder together).
2. Double-click `StudyPilot\StudyPilot.exe`. A console window opens and your browser opens the app (keep the console open; close it to quit).
3. First run: open **Settings**, paste your Gemini API key (get one free at https://aistudio.google.com/apikey) and click Save. It is stored in `.env` next to the .exe.
4. Open **Connect & Sync**. Demo mode loads a sample Biology course so you can try everything with no Google account.

## Google Classroom (optional)
- Put your Google OAuth *desktop* client file named `credentials.json` **in the same folder as StudyPilot.exe**.
- Turn off Demo mode on Connect & Sync and click "Sign in with Google & sync". Access is read-only. A `token.json` is saved next to the .exe.
- In Google Cloud Console enable the Classroom API and Drive API, and add your account as a test user.

## Run from source
`py -3.12 -m venv .venv`, install the packages in `requirements.txt`, then `.venv\Scripts\python launcher.py` (or `StudyPilot.bat`). Rebuild the exe with `build_exe.ps1`.

## Known limitations
- After a sync, notes and quizzes work immediately. The meaning-based search index (Ask My Lectures) is built in the background at the Gemini free-tier pace (about 45 chunks/minute, with a daily cap), so for many courses it can take more than one session; keyword search covers everything meanwhile. Use 'Finish search index' on Ask My Lectures or just sync again.
- Gemini free tier has rate limits; if hit, the app shows a friendly "wait a minute" message. Newest Gemini models can be overloaded; the app falls back to a Flash-Lite model.
- Scanned pages (no text) are flagged `needs_ocr` and skipped; videos without captions are skipped (no speech-to-text).
- Only PDF, DOCX, PPTX, TXT, Google Docs/Slides and YouTube (with captions) are read. Old .doc/.ppt files, Google Forms/Sheets, images and plain links are listed as 'unsupported' on the Connect & Sync page (the 'Read?' and 'Details' columns say why). Files whose owner disabled downloading cannot be read.
- The Deadlines page shows assignments/quizzes with a due date and whether you turned them in (from Classroom).
- The .exe is unsigned, so Windows SmartScreen may warn. The real Google sign-in has not been tested by the author (see MORNING_TODO.md).


