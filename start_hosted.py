"""Free hosted fictional-data pilot; no demo bypass or biometric collection."""
import os
import sys
from attendance.cloud_postgres import PrivatePostgresStore,MARKER

os.environ["ATTENDANCE_CLOUD"]="1"
os.environ["CLASSPULSE_CLOUD_HOSTED"]="1"
os.environ.pop("ATTENDANCE_DEMO",None)
os.environ.pop("ATTENDANCE_POSTGRES",None)
if not os.environ.get("STREAMLIT_SERVER_COOKIE_SECRET"):
    raise SystemExit("Missing server session secret.")
try:
    with PrivatePostgresStore().connect() as c:
        if c.execute("SELECT marker FROM _classpulse_meta").fetchone()["marker"]!=MARKER:
            raise ValueError("Unexpected pilot database.")
except Exception:
    raise SystemExit("ClassPulse could not verify the dedicated pilot database.") from None
port=str(int(os.environ.get("PORT","10000")))
os.execv(sys.executable,[sys.executable,"-m","streamlit","run","app.py","--server.address","0.0.0.0","--server.port",port,"--server.headless","true","--server.enableXsrfProtection","true","--server.enableCORS","true","--client.showErrorDetails","none","--server.maxUploadSize","10","--server.disconnectedSessionTTL","60"])
