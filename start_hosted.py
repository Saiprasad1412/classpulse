"""Free hosted fictional-data pilot; no demo bypass or biometric collection."""
import os
import sys
from attendance.cloud_postgres import PrivatePostgresStore,MARKER
from attendance.core import Denied

project=os.environ.get("CLASSPULSE_PROJECT_HOSTED")=="1"
if project:
    os.environ["ATTENDANCE_PROJECT_PILOT"]="1"
    os.environ.pop("ATTENDANCE_CLOUD",None)
else:
    os.environ["ATTENDANCE_CLOUD"]="1"
    os.environ.pop("ATTENDANCE_PROJECT_PILOT",None)
os.environ["CLASSPULSE_CLOUD_HOSTED"]="1"
os.environ.pop("ATTENDANCE_DEMO",None)
os.environ.pop("ATTENDANCE_POSTGRES",None)
if not os.environ.get("STREAMLIT_SERVER_COOKIE_SECRET"):
    raise SystemExit("Missing server session secret.")
try:
    if project:
        from attendance.project_cloud import HostedProjectStore
        with HostedProjectStore().connect() as c:
            if not c.execute("SELECT 1 FROM users LIMIT 1").fetchone():raise ValueError("Uninitialized private project workspace.")
    else:
        with PrivatePostgresStore().connect() as c:
            if c.execute("SELECT marker FROM _classpulse_meta").fetchone()["marker"]!=MARKER:
                raise ValueError("Unexpected pilot database.")
except ModuleNotFoundError as exc:
    raise SystemExit("Required runtime dependency missing: "+str(exc.name)) from None
except Denied as exc:
    raise SystemExit("ClassPulse startup rejected: "+str(exc)) from None
except Exception as exc:
    raise SystemExit("ClassPulse could not verify the dedicated pilot database: "+type(exc).__name__) from None
port=str(int(os.environ.get("PORT","10000")))
os.execv(sys.executable,[sys.executable,"-m","streamlit","run","app.py","--server.address","0.0.0.0","--server.port",port,"--server.headless","true","--server.enableXsrfProtection","true","--server.enableCORS","true","--client.showErrorDetails","none","--server.maxUploadSize","10","--server.disconnectedSessionTTL","60"])
