import sys; sys.path.insert(0,".")
import llm, config
from pydantic import BaseModel
class T(BaseModel):
    word: str
    n: int
for m in ["gemini-3.8-flash","gemini-3.7-flash","gemini-3.5-flash","gemini-2.5-flash"]:
    try: print(m, llm.llm_call("Say hi",model=m)[:30].strip()); break
    except Exception as e: print(m,"FAIL",str(e)[:100])
for m in ["gemini-3.5-flash-lite","gemini-3.1-flash-lite","gemini-2.5-flash-lite"]:
    try: print(m, llm.llm_call("Return word=hi n=3",model=m,schema=T)); break
    except Exception as e: print(m,"FAIL",str(e)[:100])
print(llm.embed(["a","b"]).shape)
