# Morning TODO
- [ ] Test real Google Classroom sign-in (Connect & Sync page -> "Sign in with Google"). Click Allow on the consent screen. If Google blocks the app as unverified, add your account as a test user in the Cloud Console OAuth consent screen and enable the Classroom + Drive APIs.
- [ ] Test the Gemini free-tier limits with a bigger course.
- [ ] Run dist\StudyPilot\StudyPilot.exe on a machine without Python to confirm it starts.
- [ ] Open the .exe, paste your Gemini key in Settings, run demo sync + a quiz in the real exe (I verified startup and imports only).
- [ ] Console window is kept visible for debugging; use --noconsole in build_exe.ps1 to hide it.
- [ ] After the attachment fix: run a sync, open the Connect & Sync page, and check the 'Read?' column of each course. Anything marked unsupported/no access lists the reason in 'Details'.
