import sys,time; sys.path.insert(0,".")
import llm
from google.genai import types
c=llm.client()
for m in ["gemini-3.7-flash","gemini-3.6-flash","gemini-3.5-flash","gemini-2.5-flash","gemini-3.5-flash-lite"]:
    t=time.time()
    try:
        r=c.models.generate_content(model=m,contents="Write 3 short bullets about enzymes.",config=types.GenerateContentConfig(http_options=types.HttpOptions(timeout=25000)))
        print(m,"OK",round(time.time()-t,1))
    except Exception as e: print(m,"ERR",round(time.time()-t,1),str(e)[:70].replace("\n"," "))
