"""Generate fictional pilot accounts only in the dedicated ClassPulse cloud workspace."""
import json
import secrets
from attendance.cloud_postgres import PrivatePostgresStore
from attendance.biometrics import _protect
from attendance.core import ROOT,Denied

KEY=ROOT/".local"/"pilot-accounts.key"
def create():
    if KEY.exists():raise Denied("Pilot accounts have already been saved.")
    d=PrivatePostgresStore()
    with d.connect() as c:
        if c.execute("SELECT 1 FROM users LIMIT 1").fetchone():raise Denied("Cloud workspace is not empty. No account changes made.")
    accounts={r:{"email":r+"@classpulse.example","password":secrets.token_urlsafe(18)} for r in ("admin","teacher","student")}
    # Provision using one transaction, and protect the generated credentials before commit.
    from attendance.cloud_postgres import cloud_connect
    from attendance.postgres import Adapter
    from attendance.core import Store
    from contextlib import contextmanager
    conn=cloud_connect()
    try:
        conn.execute("SET TRANSACTION ISOLATION LEVEL SERIALIZABLE")
        conn.execute("SET LOCAL search_path TO classpulse_private, pg_catalog")
        if conn.execute("SELECT 1 FROM users LIMIT 1").fetchone():raise Denied("Cloud workspace is no longer empty.")
        class ProvisionStore(Store):
            def __init__(self):pass
            @contextmanager
            def connect(self,write=False):
                with conn.transaction():yield Adapter(conn)
        store=ProvisionStore()
        a=store.bootstrap(accounts["admin"]["email"],"ClassPulse Pilot Admin",accounts["admin"]["password"])
        t=store.user_create(a,accounts["teacher"]["email"],"Fictional Pilot Teacher","teacher",accounts["teacher"]["password"])
        s=store.user_create(a,accounts["student"]["email"],"Fictional Pilot Student","student",accounts["student"]["password"])
        cls=store.create_class(t,"Data Structures — Fictional Pilot","A")
        store.enroll(s,store.classes(t)[0]["code"])
        sid=store.open_session(t,cls)
        store.mark(t,sid,s,"present")
        store.close_session(t,sid)
        with KEY.open("xb") as f:f.write(_protect(json.dumps(accounts).encode()))
        try:conn.commit()
        except Exception:
            KEY.unlink(missing_ok=True)
            raise
    except Exception:
        conn.rollback()
        raise
    finally:conn.close()
    print("Three fictional login accounts and one fictional attendance session initialized. Credentials are DPAPI-protected on D drive.")
    for role in accounts:
        assert d.login(accounts[role]["email"],accounts[role]["password"])["role"]==role

def show():
    # Intended only for the owner running this command on their own Windows laptop.
    data=json.loads(_protect(KEY.read_bytes(),decrypting=True).decode())
    for role,row in data.items():
        print(role.title(),row["email"],row["password"],sep=" | ")

if __name__=="__main__":
    import sys
    if "--show" in sys.argv:show()
    else:
        try:create()
        except Denied as exc:
            print(str(exc))
            raise SystemExit(1)
