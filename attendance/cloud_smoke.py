"""Rollback-only synthetic cloud smoke test. Never stores real student or biometric data."""
from contextlib import contextmanager
from uuid import uuid4
from attendance.cloud_postgres import cloud_connect,PrivatePostgresStore,SCHEMA_NAME,RUNTIME,MARKER
from attendance.postgres import Adapter
from attendance.core import Store,Denied,password_hash

def smoke():
    conn=cloud_connect()
    try:
        conn.execute("SET TRANSACTION ISOLATION LEVEL SERIALIZABLE")
        conn.execute("SET LOCAL search_path TO classpulse_private, pg_catalog")
        row=conn.execute("""SELECT current_user AS actor, NOT rolsuper AND NOT rolcreatedb AND NOT rolcreaterole AND NOT rolbypassrls AS restricted,
            NOT has_schema_privilege(current_user,'classpulse_private','CREATE') AS no_ddl,
            NOT has_table_privilege(current_user,'classpulse_private.audit','UPDATE') AS audit_immutable,
            NOT has_table_privilege(current_user,'classpulse_private.face_templates','INSERT') AS no_face,
            NOT has_table_privilege(current_user,'classpulse_private.voice_templates','INSERT') AS no_voice
            FROM pg_roles WHERE rolname=current_user""").fetchone()
        assert row["actor"]==RUNTIME and all(row[k] for k in ("restricted","no_ddl","audit_immutable","no_face","no_voice"))
        assert conn.execute("SELECT marker FROM _classpulse_meta").fetchone()["marker"]==MARKER
        assert conn.execute("SELECT bool_and(relrowsecurity AND relforcerowsecurity) AS active FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace WHERE n.nspname=%s AND c.relkind='r'",(SCHEMA_NAME,)).fetchone()["active"]
        for role in ("anon","authenticated","service_role"):
            r=conn.execute("SELECT has_schema_privilege(rolname,%s,'USAGE') AS allowed FROM pg_roles WHERE rolname=%s",(SCHEMA_NAME,role)).fetchone()
            assert not r or not r["allowed"]
        assert conn.execute("SELECT ssl FROM pg_stat_ssl WHERE pid=pg_backend_pid()").fetchone()["ssl"]
        # One outer transaction and nested savepoints: every synthetic change is rolled back.
        class RollbackStore(Store):
            def __init__(self):pass
            @contextmanager
            def connect(self,write=False):
                with conn.transaction():
                    yield Adapter(conn)
        store=RollbackStore()
        tag=uuid4().hex
        p="fictional-cloud-smoke-password"
        addr=lambda role:f"{role}-{tag}@example.test"
        admin=conn.execute("INSERT INTO users(email,name,role,pw) VALUES(%s,%s,'admin',%s) RETURNING id",(addr("admin"),"Fictional Cloud QA Admin",password_hash(p))).fetchone()["id"]
        teacher=store.user_create(admin,addr("teacher"),"Fictional Cloud QA Teacher","teacher",p)
        other=store.user_create(admin,addr("other"),"Fictional Cloud QA Other","teacher",p)
        student=store.user_create(admin,addr("student"),"Fictional Cloud QA Student","student",p)
        assert store.login(addr("student"),p)["id"]==student
        cls=store.create_class(teacher,"Fictional Cloud QA Class","A")
        store.enroll(student,store.classes(teacher)[0]["code"])
        sid=store.open_session(teacher,cls)
        try:store.mark(other,sid,student,"present")
        except Denied:pass
        else:raise AssertionError("Unauthorised teacher was not denied.")
        store.mark(teacher,sid,student,"late")
        store.close_session(teacher,sid)
        assert store.history(student)[0]["status"]=="late"
        assert store.analytics(other)==[]
        store.request_correction(student,sid,"present","Fictional QA correction")
        request=store.corrections(teacher,cls)[0]["id"]
        store.decide(teacher,request,True)
        assert store.history(student)[0]["status"]=="present"
        assert store.report_rows(student)
        store.deactivate(admin,student)
        try:store.login(addr("student"),p)
        except Denied:pass
        else:raise AssertionError("Deactivated account logged in.")
    finally:
        conn.rollback()
        conn.close()
    with PrivatePostgresStore().connect() as c:
        assert not c.execute("SELECT 1 FROM users WHERE email=?",(addr("admin"),)).fetchone()
    print("Cloud TLS, restricted role, forced RLS, synthetic login/attendance/correction/report and deactivation passed. All synthetic changes rolled back.")

if __name__=="__main__":
    try:smoke()
    except Exception:
        print("Cloud smoke did not pass. No credentials printed; synthetic transaction rolled back.")
        raise SystemExit(1)
