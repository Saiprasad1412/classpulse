"""Independent hosted project workspace; no access to the existing ClassPulse schema."""
import os
import json
from contextlib import contextmanager
from attendance.core import ROOT,Denied
from attendance.project_pilot import ProjectPilotStore
from attendance import biometrics,voice
from attendance.cloud_postgres import config_checked,config_read,cloud_connect,SCHEMA_NAME
from attendance.postgres import Adapter,pg_schema

SCHEMA="classpulse_project_pilot"
ROLE="classpulse_project_runtime"
MARKER="classpulse-project-only-v1"

def connect_project():
    import psycopg
    from psycopg.rows import dict_row
    ref,host=config_checked(config_read())
    cert=ROOT/"certs"/"supabase-ca.pem" if os.environ.get("CLASSPULSE_CLOUD_HOSTED")=="1" else ROOT/".local"/"supabase-ca.cer"
    password=os.environ.get("CLASSPULSE_PROJECT_DB_PASSWORD")
    if not password or not cert.is_file():raise Denied("Project workspace database configuration is incomplete.")
    return psycopg.connect(host=host,port=5432,dbname="postgres",user=ROLE+"."+ref,password=password,sslmode="verify-full",sslrootcert=str(cert),connect_timeout=8,row_factory=dict_row)

class HostedProjectStore(ProjectPilotStore):
    def __init__(self,connector=None):
        from cryptography.fernet import Fernet
        self.connector=connector or connect_project
        try:self.cipher=Fernet(os.environ["CLASSPULSE_PROJECT_TEMPLATE_KEY"].encode())
        except (KeyError,ValueError):raise Denied("Project encryption key missing or invalid.") from None

    def bootstrap(self,*args):raise Denied("Hosted setup is managed privately.")

    @contextmanager
    def connect(self,write=False):
        import psycopg
        from psycopg import sql
        try:
            with self.connector() as conn:
                conn.execute("SET TRANSACTION ISOLATION LEVEL SERIALIZABLE" if write else "SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
                conn.execute(sql.SQL("SET LOCAL search_path TO {}, pg_catalog").format(sql.Identifier(SCHEMA)))
                r=conn.execute("SELECT current_user AS role, NOT rolsuper AND NOT rolcreatedb AND NOT rolcreaterole AND NOT rolbypassrls AS restricted FROM pg_roles WHERE rolname=current_user").fetchone()
                if not r or r["role"]!=ROLE or not r["restricted"]:raise Denied("Incorrect restricted project role.")
                if conn.execute("SELECT has_schema_privilege(current_user,%s,'USAGE') AS allowed",(SCHEMA_NAME,)).fetchone()["allowed"]:raise Denied("Project role can access the regular workspace.")
                row=conn.execute("SELECT marker FROM _classpulse_meta").fetchone()
                if not row or row["marker"]!=MARKER:raise Denied("Incorrect project workspace.")
                yield Adapter(conn)
        except psycopg.errors.SerializationFailure:raise Denied("Session changed concurrently; retry.") from None
        except psycopg.Error:raise Denied("Secure project workspace operation failed.") from None

    def encode(self,kind,values):
        v=biometrics.vector(values) if kind=="face" else voice.vector(values)
        model="dlib-5point-resnet128-v1" if kind=="face" else voice.MODEL_ID
        return self.cipher.encrypt(json.dumps({"model":model,"embedding":v},separators=(",",":")).encode())

    def decode(self,kind,template):
        from cryptography.fernet import InvalidToken
        model="dlib-5point-resnet128-v1" if kind=="face" else voice.MODEL_ID
        try:
            obj=json.loads(self.cipher.decrypt(template))
            if obj["model"]!=model:raise Denied("Enrollment uses a different model; re-enroll.")
            return biometrics.vector(obj["embedding"]) if kind=="face" else voice.vector(obj["embedding"])
        except (InvalidToken,ValueError,KeyError,TypeError):raise Denied("Invalid project template; re-enroll.") from None

def migrate(conn):
    from psycopg import sql
    schema=sql.Identifier(SCHEMA);role=sql.Identifier(ROLE)
    existing=conn.execute("SELECT to_regclass(%s) AS marker",(SCHEMA+"._classpulse_meta",)).fetchone()
    if existing["marker"]:
        row=conn.execute(sql.SQL("SELECT marker FROM {}._classpulse_meta").format(schema)).fetchone()
        if not row or row["marker"]!=MARKER:raise Denied("Project schema marker mismatch.")
    else:
        if conn.execute("SELECT 1 FROM pg_namespace WHERE nspname=%s",(SCHEMA,)).fetchone():raise Denied("Unrecognized project schema.")
        conn.execute(sql.SQL("CREATE SCHEMA {}").format(schema));conn.execute(sql.SQL("CREATE TABLE {}._classpulse_meta(marker text PRIMARY KEY)").format(schema));conn.execute(sql.SQL("INSERT INTO {}._classpulse_meta VALUES (%s)").format(schema),(MARKER,))
    conn.execute(sql.SQL("SET LOCAL search_path TO {}, pg_catalog").format(schema))
    for statement in pg_schema().split(";"):
        if statement.strip():conn.execute(statement)
    conn.execute("CREATE TABLE IF NOT EXISTS project_invites(digest TEXT PRIMARY KEY, expires TEXT NOT NULL, issuer BIGINT NOT NULL REFERENCES users(id))")
    conn.execute(sql.SQL("REVOKE ALL ON SCHEMA {} FROM PUBLIC").format(schema))
    conn.execute(sql.SQL("REVOKE ALL ON ALL TABLES IN SCHEMA {} FROM PUBLIC").format(schema))
    conn.execute(sql.SQL("REVOKE ALL ON ALL SEQUENCES IN SCHEMA {} FROM PUBLIC").format(schema))
    for name in ("anon","authenticated","service_role","classpulse_cloud_runtime"):
        if conn.execute("SELECT 1 FROM pg_roles WHERE rolname=%s",(name,)).fetchone():
            r=sql.Identifier(name);conn.execute(sql.SQL("REVOKE ALL ON SCHEMA {} FROM {}").format(schema,r));conn.execute(sql.SQL("REVOKE ALL ON ALL TABLES IN SCHEMA {} FROM {}").format(schema,r));conn.execute(sql.SQL("REVOKE ALL ON ALL SEQUENCES IN SCHEMA {} FROM {}").format(schema,r))
    conn.execute(sql.SQL("GRANT USAGE ON SCHEMA {} TO {}").format(schema,role))
    conn.execute(sql.SQL("GRANT SELECT,INSERT,UPDATE,DELETE ON ALL TABLES IN SCHEMA {} TO {}").format(schema,role))
    conn.execute(sql.SQL("GRANT USAGE,SELECT ON ALL SEQUENCES IN SCHEMA {} TO {}").format(schema,role))
    for row in conn.execute("SELECT tablename FROM pg_tables WHERE schemaname=%s",(SCHEMA,)):
        table=sql.Identifier(SCHEMA,row["tablename"])
        conn.execute(sql.SQL("ALTER TABLE {} ENABLE ROW LEVEL SECURITY").format(table));conn.execute(sql.SQL("ALTER TABLE {} FORCE ROW LEVEL SECURITY").format(table))
        conn.execute(sql.SQL("DROP POLICY IF EXISTS project_service ON {}").format(table));conn.execute(sql.SQL("CREATE POLICY project_service ON {} FOR ALL TO {} USING (true) WITH CHECK (true)").format(table,role))
        if row["tablename"]=="_classpulse_meta":
            conn.execute(sql.SQL("DROP POLICY IF EXISTS project_owner_marker ON {}").format(table));conn.execute(sql.SQL("CREATE POLICY project_owner_marker ON {} FOR SELECT TO CURRENT_USER USING (true)").format(table))
    conn.execute(sql.SQL("REVOKE INSERT,UPDATE,DELETE ON {} FROM {}").format(sql.Identifier(SCHEMA,"_classpulse_meta"),role))
    conn.execute(sql.SQL("REVOKE UPDATE,DELETE ON {} FROM {}").format(sql.Identifier(SCHEMA,"audit"),role))
