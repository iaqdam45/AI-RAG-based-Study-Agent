import sys; sys.path.insert(0, ".")
from streamlit.testing.v1 import AppTest
def errs(at): return [e.value[:160] for e in at.exception]
at = AppTest.from_file("../app.py", default_timeout=120).run()
for p in ["connect", "notes", "quiz", "deadlines", "dashboard", "ask", "settings"]:
    at.sidebar.radio[0].set_value(p).run()
    print(p, "errors:", errs(at))
