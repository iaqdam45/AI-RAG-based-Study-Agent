# -*- mode: python ; coding: utf-8 -*-
from PyInstaller.utils.hooks import collect_data_files
from PyInstaller.utils.hooks import collect_submodules
from PyInstaller.utils.hooks import collect_all
from PyInstaller.utils.hooks import copy_metadata

datas = [('app.py', '.'), ('config.py', '.'), ('llm.py', '.'), ('classroom', 'classroom'), ('ingest', 'ingest'), ('rag', 'rag'), ('agents', 'agents'), ('db', 'db')]
binaries = []
hiddenimports = ['pypdf', 'docx', 'pptx', 'rank_bm25', 'olefile', 'youtube_transcript_api', 'config', 'llm', 'classroom.sync', 'ingest.extract', 'ingest.chunker', 'ingest.pipeline', 'rag.store', 'agents.agent1_tutor', 'agents.agent2_coach', 'agents.prompts', 'db.models']
datas += collect_data_files('docx')
datas += collect_data_files('pptx')
datas += copy_metadata('streamlit')
datas += copy_metadata('google-genai')
datas += copy_metadata('google-api-python-client')
hiddenimports += collect_submodules('google_auth_oauthlib')
tmp_ret = collect_all('streamlit')
datas += tmp_ret[0]; binaries += tmp_ret[1]; hiddenimports += tmp_ret[2]
tmp_ret = collect_all('google.genai')
datas += tmp_ret[0]; binaries += tmp_ret[1]; hiddenimports += tmp_ret[2]
tmp_ret = collect_all('googleapiclient')
datas += tmp_ret[0]; binaries += tmp_ret[1]; hiddenimports += tmp_ret[2]


a = Analysis(
    ['launcher.py'],
    pathex=[],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='StudyPilot',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    console=True,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=True,
    upx_exclude=[],
    name='StudyPilot',
)
