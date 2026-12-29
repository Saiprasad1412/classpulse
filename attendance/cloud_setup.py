"""One-time setup of the verified, separately created ClassPulse Supabase project."""
import getpass
import json
import os
import secrets
from pathlib import Path

from attendance.core import ROOT, Denied
from attendance.biometrics import _protect
from attendance.cloud_postgres import CONFIG, CERT, RUNTIME, SCHEMA_NAME, MARKER, config_checked, config_read, private_migrate, cloud_connect, PrivatePostgresStore

def protected_write(path,value):
    path=Path(path)
    if path.exists():raise Denied("Credential already saved; refusing to overwrite.")
    data=_protect(value.encode())
    with path.open("xb") as f:f.write(data)

def provision():
    import psycopg
    from psycopg import sql
    from psycopg.rows import dict_row
    config=config_read()
    ref,host=config_checked(config)
    if os.name!="nt" or not CERT.is_file():raise Denied("Local Windows DPAPI and the dedicated CA are required.")
    owner_key=ROOT/".local"/"cloud-owner.key"
    runtime_key=ROOT/".local"/"cloud-runtime.key"
    if owner_key.exists():
        owner_password=_protect(owner_key.read_bytes(),decrypting=True).decode()
    else:
        owner_password=getpass.getpass("Enter the ClassPulse Supabase database password (input hidden): ")
        if not owner_password:raise Denied("Password not entered.")
    try:
        with psycopg.connect(host=host,port=5432,dbname="postgres",user="postgres."+ref,password=owner_password,sslmode="verify-full",sslrootcert=str(CERT),connect_timeout=10,row_factory=dict_row) as conn:
            if conn.execute("SELECT current_user AS r").fetchone()["r"]!="postgres":raise Denied("Unexpected Supabase owner role.")
            exists=conn.execute("SELECT 1 FROM pg_roles WHERE rolname=%s",(RUNTIME,)).fetchone()
            if exists:
                if not runtime_key.is_file():raise Denied("Existing restricted role without a saved credential. No reset attempted.")
                if not conn.execute("SELECT to_regclass(%s) AS marker",(SCHEMA_NAME+"._classpulse_meta",)).fetchone()["marker"]:
                    raise Denied("Existing role does not have the ClassPulse schema; no change attempted.")
                private_migrate(conn)
            else:
                if runtime_key.exists():raise Denied("Saved runtime key exists without the expected role; no overwrite attempted.")
                if conn.execute("SELECT 1 FROM pg_namespace WHERE nspname=%s",(SCHEMA_NAME,)).fetchone():
                    raise Denied("Unrecognized existing private schema; no change attempted.")
                runtime_password=secrets.token_urlsafe(32)
                # Password stored off-Git under Windows current-user encryption before commit.
                protected_write(runtime_key,runtime_password)
                try:
                    conn.execute(sql.SQL("CREATE ROLE {} LOGIN PASSWORD {} NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT").format(sql.Identifier(RUNTIME),sql.Literal(runtime_password)))
                    private_migrate(conn)
                    conn.commit()
                except Exception:
                    runtime_key.unlink(missing_ok=True)
                    raise
            if not owner_key.exists():protected_write(owner_key,owner_password)
    except psycopg.Error:
        raise Denied("Secure owner connection or private-schema setup failed. No credentials printed.") from None
    with PrivatePostgresStore().connect() as c:
        assert c.execute("SELECT marker FROM _classpulse_meta").fetchone()["marker"]==MARKER
        print("ClassPulse private schema and restricted verified-TLS runtime confirmed.")
        print("Users currently in the new private database:",c.execute("SELECT COUNT(*) AS total FROM users").fetchone()["total"])

if __name__=="__main__":
    try:
        provision()
    except Denied as exc:
        print(str(exc))
        raise SystemExit(1)
