from google import genai
import os
from dotenv import load_dotenv
load_dotenv()
c=genai.Client(api_key=os.environ["GEMINI_API_KEY"])
for m in c.models.list():
    n=m.name
    if "gemini" in n and ("flash" in n or "embedding" in n) and "preview" not in n and "exp" not in n and "image" not in n and "tts" not in n and "live" not in n and "audio" not in n:
        print(n, getattr(m,"supported_actions",None))
