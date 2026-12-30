$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot
.venv\Scripts\pip install -q pyinstaller
Remove-Item -Recurse -Force build, dist -ErrorAction SilentlyContinue
.venv\Scripts\pyinstaller --noconfirm --onedir --name StudyPilot --console `
  --collect-all streamlit --copy-metadata streamlit `
  --collect-all google.genai --collect-all googleapiclient --collect-submodules google_auth_oauthlib `
  --copy-metadata google-genai --copy-metadata google-api-python-client `
  --hidden-import pypdf --hidden-import docx --hidden-import pptx --hidden-import rank_bm25 --hidden-import olefile --hidden-import youtube_transcript_api `
  --collect-data docx --collect-data pptx `
  --hidden-import config --hidden-import llm --hidden-import classroom.sync --hidden-import ingest.extract --hidden-import ingest.chunker --hidden-import ingest.pipeline `
  --hidden-import rag.store --hidden-import agents.agent1_tutor --hidden-import agents.agent2_coach --hidden-import agents.prompts --hidden-import db.models `
  --add-data "app.py;." --add-data "config.py;." --add-data "llm.py;." `
  --add-data "classroom;classroom" --add-data "ingest;ingest" --add-data "rag;rag" --add-data "agents;agents" --add-data "db;db" `
  launcher.py
Copy-Item -Recurse -Force demo_data dist\StudyPilot\demo_data
Copy-Item -Force README.md dist\StudyPilot\README.md -ErrorAction SilentlyContinue
Remove-Item -Force StudyPilot_Windows.zip -ErrorAction SilentlyContinue
Compress-Archive -Path dist\StudyPilot -DestinationPath StudyPilot_Windows.zip
Write-Host "Built dist\StudyPilot\StudyPilot.exe and StudyPilot_Windows.zip"

