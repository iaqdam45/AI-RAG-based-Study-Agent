import sys; sys.path.insert(0,".")
from classroom import sync
from googleapiclient.discovery import build
creds = sync.get_credentials()
print("granted:", [s.split("/")[-1] for s in (getattr(creds,"granted_scopes",None) or creds.scopes or [])])
cr = build("classroom","v1",credentials=creds,cache_discovery=False)
drive = build("drive","v3",credentials=creds,cache_discovery=False)
cs = sync._paged(cr.courses().list,"courses",courseStates=["ACTIVE"])
print(len(cs),"active courses")
found=0
for c in cs:
    for it in sync._paged(cr.courses().courseWorkMaterials().list,"courseWorkMaterial",courseId=c["id"]):
        for m in it.get("materials",[]):
            if "driveFile" in m:
                df=m["driveFile"]["driveFile"]; print("driveFile keys:", list(df.keys()))
                try:
                    meta=drive.files().get(fileId=df["id"],fields="name,mimeType,size,capabilities/canDownload",supportsAllDrives=True).execute()
                    print("drive meta ok:", meta.get("mimeType"), "canDownload:", meta.get("capabilities"))
                except Exception as e: print("drive meta ERR", str(e)[:150])
                found+=1
            if found>=2: break
        if found>=2: break
    if found>=2: break
