import sys; sys.path.insert(0, ".")
import llm, config
for name, fn in [("embed", lambda: llm.client().models.embed_content(model=config.MODEL_EMBED, contents=["test"])),
                 ("fast", lambda: llm.client().models.generate_content(model=config.MODEL_FAST, contents="hi"))]:
    try:
        fn(); print(name, "OK")
    except Exception as e:
        s = str(e); import re
        print(name, "ERR", s[:60].replace("\n", " "))
        print("   ", re.findall(r"quotaMetric['\"]: ['\"]([^'\"]+)|quotaId['\"]: ['\"]([^'\"]+)|quotaValue['\"]: ['\"]([^'\"]+)|retryDelay['\"]: ['\"]([^'\"]+)", s)[:6])
