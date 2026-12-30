import sys,time; sys.path.insert(0,".")
import llm, config
for m in [config.MODEL_MAIN,"gemini-3.5-flash","gemini-2.5-flash"]:
    t=time.time()
    try:
        r=llm.llm_call("Write 3 bullet points about enzymes, each 10 words.",model=m); print(m,round(time.time()-t,1),"s",len(r))
    except Exception as e: print(m,"ERR",round(time.time()-t,1),str(e)[:200])
