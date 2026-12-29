"""Dedicated private-schema PostgreSQL backend. Never uses the original course database."""
from contextlib import contextmanager
from pathlib import Path
import json
import os
import re

from attendance.core import ROOT, Denied, Store
from attendance.postgres import Adapter, pg_schema

SCHEMA_NAME="classpulse_private"
RUNTIME="classpulse_cloud_runtime"
MARKER="classpulse-v1"
CONFIG=ROOT/".local"/"cloud-identity.json"
CERT=ROOT/".local"/"supabase-ca.cer"

def config_checked(config):
    ref=str(config.get("project_ref",""))
    host=str(config.get("pooler_host",""))
    if not re.fullmatch(r"[a-z0-9]{20}",ref) or not re.fullmatch(r"aws-[0-9]+-[a-z0-9-]+\.pooler\.supabase\.com",host):
        raise Denied("Expected a dedicated Supabase project and session pooler.")
    return ref,host

def config_read():
    if os.environ.get("CLASSPULSE_CLOUD_HOSTED")=="1":
        return {"project_ref":os.environ.get("CLASSPULSE_PROJECT_REF",""),"pooler_host":os.environ.get("CLASSPULSE_POOLER_HOST","")}
    try:
        return json.loads(CONFIG.read_text(encoding="utf-8"))
    except (OSError,ValueError):
        raise Denied("Dedicated ClassPulse cloud configuration is missing.") from None

def credential(role):
    if role not in {"postgres",RUNTIME}:raise Denied("Unexpected database role.")
    if os.environ.get("CLASSPULSE_CLOUD_HOSTED")=="1":
        if role!="postgres" and os.environ.get("CLASSPULSE_RUNTIME_PASSWORD"):
            return os.environ["CLASSPULSE_RUNTIME_PASSWORD"]
        raise Denied("Hosted runtime credential missing or owner access prohibited.")
    from attendance.biometrics import _protect
    try:
        file=ROOT/".local"/("cloud-owner.key" if role=="postgres" else "cloud-runtime.key")
        return _protect(file.read_bytes(),decrypting=True).decode()
    except (OSError,ValueError):
        raise Denied("ClassPulse database credential is unavailable.") from None

def cloud_connect(role=RUNTIME,config=None):
    import psycopg
    from psycopg.rows import dict_row
    if role not in {"postgres",RUNTIME}:raise Denied("Unexpected database role.")
    ref,host=config_checked(config or config_read())
    cert=ROOT/"certs"/"supabase-ca.pem" if os.environ.get("CLASSPULSE_CLOUD_HOSTED")=="1" else CERT
    if not cert.is_file():raise Denied("Dedicated Supabase server CA certificate is required.")
    try:
        return psycopg.connect(host=host,port=5432,dbname="postgres",user=role+"."+ref,password=credential(role),sslmode="verify-full",sslrootcert=str(cert),connect_timeout=8,row_factory=dict_row)
    except psycopg.Error:
        raise Denied("Secure ClassPulse cloud connection unavailable; check dedicated credentials and CA.") from None

def private_migrate(conn,role=RUNTIME):
    """Only provision our own schema, never grant browser/Data API roles."""
    from psycopg import sql
    if role!=RUNTIME:raise Denied("Unexpected private application role.")
    existing=conn.execute("SELECT 1 FROM pg_namespace WHERE nspname=%s",(SCHEMA_NAME,)).fetchone()
    if existing:
        marker=conn.execute("SELECT to_regclass(%s) AS table_name",(SCHEMA_NAME+"._classpulse_meta",)).fetchone()
        if not marker or not marker["table_name"]:raise Denied("Existing unrecognized private schema; refusing migration.")
        marker_row=conn.execute(f"SELECT marker FROM {SCHEMA_NAME}._classpulse_meta").fetchone()
        if not marker_row or marker_row["marker"]!=MARKER:
            raise Denied("Existing schema marker mismatch.")
    else:
        conn.execute(sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(SCHEMA_NAME)))
        conn.execute(f"CREATE TABLE {SCHEMA_NAME}._classpulse_meta(marker text PRIMARY KEY)")
        conn.execute(f"INSERT INTO {SCHEMA_NAME}._classpulse_meta VALUES (%s)",(MARKER,))
    conn.execute(sql.SQL("SET LOCAL search_path TO {}, pg_catalog").format(sql.Identifier(SCHEMA_NAME)))
    for statement in pg_schema().split(";"):
        if statement.strip():conn.execute(statement)
    schema=sql.Identifier(SCHEMA_NAME)
    runtime=sql.Identifier(role)
    conn.execute(sql.SQL("REVOKE ALL ON SCHEMA {} FROM PUBLIC").format(schema))
    conn.execute(sql.SQL("REVOKE ALL ON ALL TABLES IN SCHEMA {} FROM PUBLIC").format(schema))
    conn.execute(sql.SQL("REVOKE ALL ON ALL SEQUENCES IN SCHEMA {} FROM PUBLIC").format(schema))
    for browser_role in ("anon","authenticated","service_role"):
        if conn.execute("SELECT 1 FROM pg_roles WHERE rolname=%s",(browser_role,)).fetchone():
            r=sql.Identifier(browser_role)
            conn.execute(sql.SQL("REVOKE ALL ON SCHEMA {} FROM {}").format(schema,r))
            conn.execute(sql.SQL("REVOKE ALL ON ALL TABLES IN SCHEMA {} FROM {}").format(schema,r))
            conn.execute(sql.SQL("REVOKE ALL ON ALL SEQUENCES IN SCHEMA {} FROM {}").format(schema,r))
    conn.execute(sql.SQL("GRANT USAGE ON SCHEMA {} TO {}").format(schema,runtime))
    conn.execute(sql.SQL("GRANT SELECT,INSERT,UPDATE,DELETE ON ALL TABLES IN SCHEMA {} TO {}").format(schema,runtime))
    conn.execute(sql.SQL("GRANT USAGE,SELECT ON ALL SEQUENCES IN SCHEMA {} TO {}").format(schema,runtime))
    for row in conn.execute("SELECT tablename FROM pg_tables WHERE schemaname=%s",(SCHEMA_NAME,)):
        table=sql.Identifier(SCHEMA_NAME,row["tablename"])
        conn.execute(sql.SQL("ALTER TABLE {} ENABLE ROW LEVEL SECURITY").format(table))
        conn.execute(sql.SQL("ALTER TABLE {} FORCE ROW LEVEL SECURITY").format(table))
        conn.execute(sql.SQL("DROP POLICY IF EXISTS classpulse_service ON {}").format(table))
        conn.execute(sql.SQL("CREATE POLICY classpulse_service ON {} FOR ALL TO {} USING (true) WITH CHECK (true)").format(table,runtime))
        if row["tablename"]=="_classpulse_meta":
            conn.execute(sql.SQL("DROP POLICY IF EXISTS classpulse_owner_marker ON {}").format(table))
            conn.execute(sql.SQL("CREATE POLICY classpulse_owner_marker ON {} FOR SELECT TO CURRENT_USER USING (true)").format(table))
    conn.execute(sql.SQL("REVOKE INSERT,UPDATE,DELETE ON {} FROM {}").format(sql.Identifier(SCHEMA_NAME,"_classpulse_meta"),runtime))
    conn.execute(sql.SQL("REVOKE UPDATE,DELETE ON {} FROM {}").format(sql.Identifier(SCHEMA_NAME,"audit"),runtime))
    # Cloud pilot explicitly forbids collection of real biometric data until evaluated.
    for name in ("face_templates","voice_templates","biometric_consents","voice_consents"):
        table=sql.Identifier(SCHEMA_NAME,name)
        conn.execute(sql.SQL("REVOKE ALL ON {} FROM {}").format(table,runtime))
        # Account deactivation can delete old templates and revoke old consent, but
        # runtime cannot collect or read any biometric embedding on the cloud pilot.
        conn.execute(sql.SQL("GRANT SELECT(user_id) ON {} TO {}").format(table,runtime))
        if name.endswith("_templates"):
            conn.execute(sql.SQL("GRANT DELETE ON {} TO {}").format(table,runtime))
        else:
            conn.execute(sql.SQL("GRANT UPDATE(revoked_at) ON {} TO {}").format(table,runtime))

class PrivatePostgresStore(Store):
    """Single-institution trusted service role. End-user RBAC remains in Store."""
    def __init__(self,connector=None):
        self.connector=connector or cloud_connect

    @contextmanager
    def connect(self,write=False):
        import psycopg
        from psycopg import sql
        try:
            with self.connector() as conn:
                conn.execute("SET TRANSACTION ISOLATION LEVEL SERIALIZABLE" if write else "SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
                conn.execute(sql.SQL("SET LOCAL search_path TO {}, pg_catalog").format(sql.Identifier(SCHEMA_NAME)))
                row=conn.execute("SELECT current_user AS role, NOT rolsuper AND NOT rolcreatedb AND NOT rolcreaterole AND NOT rolbypassrls AS restricted FROM pg_roles WHERE rolname=current_user").fetchone()
                if not row or row["role"]!=RUNTIME or not row["restricted"]:raise Denied("Unexpected cloud runtime role.")
                if conn.execute("SELECT marker FROM _classpulse_meta").fetchone()["marker"]!=MARKER:raise Denied("Wrong ClassPulse database.")
                yield Adapter(conn)
        except psycopg.errors.SerializationFailure:
            raise Denied("Attendance changed concurrently; reload and retry.") from None
        except psycopg.Error:
            raise Denied("Secure ClassPulse database operation failed.") from None
