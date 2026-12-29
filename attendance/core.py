"""Local development attendance service. No remote database or biometric inputs."""
from contextlib import contextmanager
from datetime import date, datetime, timezone, timedelta
import hashlib
import hmac
import json
from pathlib import Path
import re
import secrets
import sqlite3

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_DB = ROOT / ".local" / "attendance.db"
ROLES = {"admin", "teacher", "student"}
STATUSES = {"present", "absent", "late", "excused"}

class Denied(ValueError):
    pass

def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")

def text(value, limit=100):
    value = str(value).strip()
    if not value or len(value) > limit or any(ord(c)<32 for c in value):
        raise Denied("Enter a valid value.")
    return value

def password_hash(password):
    if not 12 <= len(password) <= 128:
        raise Denied("Password must be 12-128 characters.")
    salt=secrets.token_bytes(16)
    key=hashlib.scrypt(password.encode(),salt=salt,n=16384,r=8,p=1)
    return salt.hex()+":"+key.hex()

def verify(password, stored):
    try:
        if not 12<=len(password)<=128:return False
        salt,key=stored.split(":")
        return hmac.compare_digest(hashlib.scrypt(password.encode(),salt=bytes.fromhex(salt),n=16384,r=8,p=1),bytes.fromhex(key))
    except (ValueError,AttributeError):
        return False

SCHEMA = """
CREATE TABLE IF NOT EXISTS users(
 id INTEGER PRIMARY KEY, email TEXT UNIQUE NOT NULL, name TEXT NOT NULL,
 role TEXT NOT NULL CHECK(role IN ('admin','teacher','student')), pw TEXT NOT NULL,
 active INTEGER NOT NULL DEFAULT 1 CHECK(active IN (0,1)));
CREATE TABLE IF NOT EXISTS session_epochs(user_id INTEGER PRIMARY KEY REFERENCES users(id),epoch INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS recovery_tokens(
 digest TEXT PRIMARY KEY,user_id INTEGER NOT NULL UNIQUE REFERENCES users(id),
 expires TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS classes(
 id INTEGER PRIMARY KEY, title TEXT NOT NULL, section TEXT NOT NULL,
 teacher_id INTEGER NOT NULL REFERENCES users(id), code TEXT UNIQUE NOT NULL,
 threshold INTEGER NOT NULL DEFAULT 75 CHECK(threshold BETWEEN 1 AND 100));
CREATE TABLE IF NOT EXISTS enrollments(
 class_id INTEGER NOT NULL REFERENCES classes(id), student_id INTEGER NOT NULL REFERENCES users(id),
 joined TEXT NOT NULL, PRIMARY KEY(class_id,student_id));
CREATE TABLE IF NOT EXISTS sessions(
 id INTEGER PRIMARY KEY,class_id INTEGER NOT NULL REFERENCES classes(id),
 opened TEXT NOT NULL,closed TEXT, state TEXT NOT NULL DEFAULT 'open' CHECK(state IN ('open','closed')),
 CHECK((state='open' AND closed IS NULL) OR (state='closed' AND closed IS NOT NULL)));
CREATE UNIQUE INDEX IF NOT EXISTS one_open ON sessions(class_id) WHERE state='open';
CREATE TABLE IF NOT EXISTS attendance(
 session_id INTEGER NOT NULL REFERENCES sessions(id),student_id INTEGER NOT NULL REFERENCES users(id),
 status TEXT NOT NULL CHECK(status IN ('present','absent','late','excused')),marked TEXT NOT NULL,
 source TEXT NOT NULL DEFAULT 'manual', PRIMARY KEY(session_id,student_id));
CREATE TABLE IF NOT EXISTS corrections(
 id INTEGER PRIMARY KEY,session_id INTEGER NOT NULL,student_id INTEGER NOT NULL,
 reason TEXT NOT NULL, requested TEXT NOT NULL CHECK(requested IN ('present','absent','late','excused')),
 state TEXT NOT NULL DEFAULT 'pending' CHECK(state IN ('pending','approved','rejected')),
 created TEXT NOT NULL,decided TEXT,
 FOREIGN KEY(session_id,student_id) REFERENCES attendance(session_id,student_id));
CREATE UNIQUE INDEX IF NOT EXISTS one_pending ON corrections(session_id,student_id) WHERE state='pending';
CREATE TABLE IF NOT EXISTS audit(
 id INTEGER PRIMARY KEY,actor INTEGER REFERENCES users(id), action TEXT NOT NULL,
 target TEXT NOT NULL, detail TEXT NOT NULL, at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS institutions(id INTEGER PRIMARY KEY,name TEXT UNIQUE NOT NULL);
CREATE TABLE IF NOT EXISTS departments(id INTEGER PRIMARY KEY,institution_id INTEGER NOT NULL REFERENCES institutions(id),name TEXT NOT NULL,UNIQUE(institution_id,name));
CREATE TABLE IF NOT EXISTS academic_periods(id INTEGER PRIMARY KEY,institution_id INTEGER NOT NULL REFERENCES institutions(id),label TEXT NOT NULL,starts TEXT NOT NULL,ends TEXT NOT NULL,CHECK(starts<=ends),UNIQUE(institution_id,label));
CREATE TABLE IF NOT EXISTS class_context(class_id INTEGER PRIMARY KEY REFERENCES classes(id),department_id INTEGER NOT NULL REFERENCES departments(id),period_id INTEGER NOT NULL REFERENCES academic_periods(id));
CREATE TABLE IF NOT EXISTS holidays(institution_id INTEGER NOT NULL REFERENCES institutions(id),day TEXT NOT NULL,label TEXT NOT NULL,PRIMARY KEY(institution_id,day));
CREATE TABLE IF NOT EXISTS class_schedule(
 id INTEGER PRIMARY KEY,class_id INTEGER NOT NULL REFERENCES classes(id), starts TEXT NOT NULL,
 title TEXT NOT NULL, UNIQUE(class_id,starts));
CREATE TABLE IF NOT EXISTS biometric_consents(
 user_id INTEGER PRIMARY KEY REFERENCES users(id),granted_at TEXT NOT NULL,revoked_at TEXT,
 notice_version TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS voice_consents(
 user_id INTEGER PRIMARY KEY REFERENCES users(id),granted_at TEXT NOT NULL,revoked_at TEXT);
CREATE TABLE IF NOT EXISTS voice_templates(
 user_id INTEGER PRIMARY KEY REFERENCES users(id),encrypted BLOB NOT NULL,created TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS face_templates(
 user_id INTEGER PRIMARY KEY REFERENCES users(id),encrypted BLOB NOT NULL,created TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS notifications(
 id INTEGER PRIMARY KEY,owner INTEGER NOT NULL REFERENCES users(id),title TEXT NOT NULL,
 message TEXT NOT NULL,created TEXT NOT NULL,read_at TEXT);
"""

class Store:
    def __init__(self, path=DEFAULT_DB):
        self.path=Path(path)
        self.path.parent.mkdir(parents=True,exist_ok=True)
        with self.connect() as c:c.executescript(SCHEMA)

    @contextmanager
    def connect(self,write=False):
        c=sqlite3.connect(self.path,timeout=10,isolation_level=None)
        c.row_factory=sqlite3.Row
        c.execute("PRAGMA foreign_keys=ON")
        try:
            c.execute("BEGIN IMMEDIATE" if write else "BEGIN")
            yield c
            if c.in_transaction:c.commit()
        except Exception:
            if c.in_transaction:c.rollback()
            raise
        finally:
            c.close()

    def _actor(self,c,actor,roles):
        row=c.execute("SELECT id,email,name,role FROM users WHERE id=? AND active=1",(actor,)).fetchone()
        if not row or row["role"] not in roles:raise Denied("Access denied.")
        return row

    def _audit(self,c,actor,action,target,detail=None):
        c.execute("INSERT INTO audit(actor,action,target,detail,at) VALUES(?,?,?,?,?)",(actor,action,str(target),json.dumps(detail or {},sort_keys=True),now()))

    def _notify(self,c,owner,title,message):
        c.execute("INSERT INTO notifications(owner,title,message,created) VALUES(?,?,?,?)",(owner,title,message,now()))

    def bootstrap(self,email,name,password):
        with self.connect(True) as c:
            if c.execute("SELECT 1 FROM users LIMIT 1").fetchone():raise Denied("Setup is already complete.")
            return self._user(c,None,email,name,"admin",password)

    def _user(self,c,actor,email,name,role,password):
        email=text(email,254).lower()
        if not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+",email) or role not in ROLES:raise Denied("Invalid account.")
        try:
            uid=c.execute("INSERT INTO users(email,name,role,pw) VALUES(?,?,?,?)",(email,text(name),role,password_hash(password))).lastrowid
        except sqlite3.IntegrityError:raise Denied("Account already exists.") from None
        self._audit(c,actor,"create_user",uid,{"role":role})
        return uid

    def user_create(self,actor,email,name,role,password):
        with self.connect(True) as c:
            self._actor(c,actor,{"admin"})
            return self._user(c,actor,email,name,role,password)

    def login(self,email,password):
        with self.connect() as c:
            row=c.execute("SELECT u.*,COALESCE(e.epoch,0) AS epoch FROM users u LEFT JOIN session_epochs e ON e.user_id=u.id WHERE email=? AND active=1",(str(email).strip().lower(),)).fetchone()
        if not row or not verify(password,row["pw"]):raise Denied("Invalid credentials.")
        return {k:row[k] for k in ("id","email","name","role","epoch")}

    def epoch(self,actor):
        with self.connect() as c:
            self._actor(c,actor,ROLES)
            r=c.execute("SELECT epoch FROM session_epochs WHERE user_id=?",(actor,)).fetchone()
            return r[0] if r else 0

    def account(self,actor,epoch=None):
        with self.connect() as c:
            row=dict(self._actor(c,actor,ROLES))
            r=c.execute("SELECT epoch FROM session_epochs WHERE user_id=?",(actor,)).fetchone()
            if epoch is not None and epoch!=(r[0] if r else 0):raise Denied("Session expired. Sign in again.")
            return row

    def _revoke_sessions(self,c,actor):
        c.execute("INSERT INTO session_epochs(user_id,epoch) VALUES(?,1) ON CONFLICT(user_id) DO UPDATE SET epoch=session_epochs.epoch+1",(actor,))


    def users(self,actor):
        with self.connect() as c:
            self._actor(c,actor,{"admin"})
            return [dict(r) for r in c.execute("SELECT id,email,name,role,active FROM users ORDER BY id")]

    def _class(self,c,actor,cls,teacher_only=False):
        u=self._actor(c,actor,{"teacher","admin"} if teacher_only else ROLES)
        row=c.execute("SELECT * FROM classes WHERE id=?",(cls,)).fetchone()
        if not row:raise Denied("Class unavailable.")
        if u["role"]=="teacher" and row["teacher_id"]!=actor:raise Denied("Access denied.")
        if u["role"]=="student" and not c.execute("SELECT 1 FROM enrollments WHERE class_id=? AND student_id=?",(cls,actor)).fetchone():raise Denied("Access denied.")
        return row

    def classes(self,actor):
        with self.connect() as c:
            u=self._actor(c,actor,ROLES)
            q="SELECT c.*,u.name AS teacher,(SELECT count(*) FROM enrollments e WHERE e.class_id=c.id) AS enrolled FROM classes c JOIN users u ON u.id=c.teacher_id"
            args=()
            if u["role"]=="teacher":q+=" WHERE c.teacher_id=?";args=(actor,)
            if u["role"]=="student":q+=" WHERE c.id IN (SELECT class_id FROM enrollments WHERE student_id=?)";args=(actor,)
            rows=[dict(r) for r in c.execute(q+" ORDER BY c.id DESC",args)]
            if u["role"]=="student":
                for r in rows:r.pop("code",None)
            return rows

    def create_class(self,actor,title,section,threshold=75):
        if not isinstance(threshold,int) or not 1<=threshold<=100:raise Denied("Invalid threshold.")
        with self.connect(True) as c:
            self._actor(c,actor,{"teacher"})
            cid=c.execute("INSERT INTO classes(title,section,teacher_id,code,threshold) VALUES(?,?,?,?,?)",(text(title),text(section),actor,secrets.token_hex(4).upper(),threshold)).lastrowid
            self._audit(c,actor,"create_class",cid)
            return cid

    def enroll(self,actor,code):
        with self.connect(True) as c:
            self._actor(c,actor,{"student"})
            row=c.execute("SELECT id,title FROM classes WHERE code=?",(str(code).strip().upper(),)).fetchone()
            if not row:raise Denied("Invalid enrollment code.")
            added=c.execute("INSERT OR IGNORE INTO enrollments VALUES(?,?,?)",(row["id"],actor,now())).rowcount
            if added:
                self._audit(c,actor,"enroll",row["id"]);self._notify(c,actor,"Class joined",row["title"])
            return row["id"]

    def sessions(self,actor,cls):
        with self.connect() as c:
            self._class(c,actor,cls)
            return [dict(r) for r in c.execute("SELECT * FROM sessions WHERE class_id=? ORDER BY id DESC",(cls,))]

    def open_session(self,actor,cls):
        with self.connect(True) as c:
            self._class(c,actor,cls,True)
            try:
                sid=c.execute("INSERT INTO sessions(class_id,opened) VALUES(?,?)",(cls,now())).lastrowid
            except sqlite3.IntegrityError:raise Denied("A session is already open.") from None
            # Snapshot current enrollment; later joiners do not alter historical attendance.
            c.execute("INSERT INTO attendance(session_id,student_id,status,marked) SELECT ?,student_id,'absent',? FROM enrollments WHERE class_id=?",(sid,now(),cls))
            self._audit(c,actor,"open_session",sid)
            return sid

    def _session(self,c,actor,sid,teacher_only=False):
        row=c.execute("SELECT * FROM sessions WHERE id=?",(sid,)).fetchone()
        if not row:raise Denied("Session unavailable.")
        self._class(c,actor,row["class_id"],teacher_only)
        return row

    def roster(self,actor,sid):
        with self.connect() as c:
            self._session(c,actor,sid,True)
            return [dict(r) for r in c.execute("SELECT a.student_id,u.name,u.email,a.status,a.marked,a.source FROM attendance a JOIN users u ON u.id=a.student_id WHERE a.session_id=? ORDER BY u.name",(sid,))]

    def mark(self,actor,sid,student,status,reason="Teacher roll call"):
        if status not in STATUSES:raise Denied("Invalid attendance status.")
        with self.connect(True) as c:
            session=self._session(c,actor,sid,True)
            if session["state"]!="open":raise Denied("Use a correction for closed sessions.")
            old=c.execute("SELECT status FROM attendance WHERE session_id=? AND student_id=?",(sid,student)).fetchone()
            if not old:raise Denied("Student not in session roster.")
            if old["status"]!=status:
                c.execute("UPDATE attendance SET status=?,marked=?,source='manual' WHERE session_id=? AND student_id=?",(status,now(),sid,student))
                self._audit(c,actor,"mark",f"{sid}:{student}",{"from":old["status"],"to":status,"reason":text(reason,300)})

    def close_session(self,actor,sid):
        with self.connect(True) as c:
            row=self._session(c,actor,sid,True)
            if row["state"]!="open":raise Denied("Session already closed.")
            c.execute("UPDATE sessions SET state='closed',closed=? WHERE id=?",(now(),sid))
            for rec in c.execute("SELECT student_id,status FROM attendance WHERE session_id=?",(sid,)):
                self._notify(c,rec["student_id"],"Attendance recorded",rec["status"].title())
                threshold=c.execute("SELECT threshold FROM classes WHERE id=?",(row["class_id"],)).fetchone()[0]
                totals=c.execute("SELECT sum(CASE WHEN a.status IN ('present','late') THEN 1 ELSE 0 END) AS attended,sum(CASE WHEN a.status!='excused' THEN 1 ELSE 0 END) AS eligible FROM attendance a JOIN sessions s ON s.id=a.session_id WHERE s.state='closed' AND s.class_id=? AND a.student_id=?",(row["class_id"],rec["student_id"])).fetchone()
                if totals["eligible"] and 100*totals["attended"]/totals["eligible"] < threshold:
                    self._notify(c,rec["student_id"],"Attendance below threshold",f"Class attendance is below {threshold}%. Review the history and contact your teacher.")
            self._audit(c,actor,"close_session",sid)

    def history(self,actor):
        with self.connect() as c:
            self._actor(c,actor,{"student"})
            return [dict(r) for r in c.execute("SELECT a.session_id,c.title,c.section,s.opened,a.status,a.marked,a.source FROM attendance a JOIN sessions s ON s.id=a.session_id JOIN classes c ON c.id=s.class_id WHERE a.student_id=? AND s.state='closed' ORDER BY s.opened DESC",(actor,))]

    def request_correction(self,actor,sid,status,reason):
        if status not in STATUSES:raise Denied("Invalid status.")
        with self.connect(True) as c:
            self._actor(c,actor,{"student"})
            row=c.execute("SELECT a.status,s.state,s.class_id FROM attendance a JOIN sessions s ON s.id=a.session_id WHERE a.session_id=? AND a.student_id=?",(sid,actor)).fetchone()
            if not row or row["state"]!="closed":raise Denied("Closed attendance record required.")
            if row["status"]==status:raise Denied("Status already matches.")
            try:
                rid=c.execute("INSERT INTO corrections(session_id,student_id,reason,requested,created) VALUES(?,?,?,?,?)",(sid,actor,text(reason,300),status,now())).lastrowid
            except sqlite3.IntegrityError:raise Denied("Correction already pending.") from None
            self._audit(c,actor,"request_correction",rid)

    def corrections(self,actor,cls):
        with self.connect() as c:
            self._class(c,actor,cls,True)
            return [dict(r) for r in c.execute("SELECT q.*,u.name,a.status AS current_status FROM corrections q JOIN users u ON u.id=q.student_id JOIN sessions s ON s.id=q.session_id JOIN attendance a ON a.session_id=q.session_id AND a.student_id=q.student_id WHERE s.class_id=? ORDER BY q.id DESC",(cls,))]

    def decide(self,actor,rid,approve):
        with self.connect(True) as c:
            row=c.execute("SELECT * FROM corrections WHERE id=?",(rid,)).fetchone()
            if not row:raise Denied("Request unavailable.")
            self._session(c,actor,row["session_id"],True)
            if row["state"]!="pending":raise Denied("Already decided.")
            state="approved" if approve else "rejected"
            if approve:
                old=c.execute("SELECT status FROM attendance WHERE session_id=? AND student_id=?",(row["session_id"],row["student_id"])).fetchone()[0]
                c.execute("UPDATE attendance SET status=?,marked=?,source='correction' WHERE session_id=? AND student_id=?",(row["requested"],now(),row["session_id"],row["student_id"]))
                self._audit(c,actor,"correct_attendance",f'{row["session_id"]}:{row["student_id"]}',{"from":old,"to":row["requested"]})
            c.execute("UPDATE corrections SET state=?,decided=? WHERE id=?",(state,now(),rid))
            self._notify(c,row["student_id"],"Correction "+state,"Your attendance correction was "+state+".")
            self._audit(c,actor,"decide_correction",rid,{"state":state})

    def analytics(self,actor):
        with self.connect() as c:
            u=self._actor(c,actor,ROLES)
            q="SELECT c.title,a.status,count(*) AS total FROM attendance a JOIN sessions s ON s.id=a.session_id JOIN classes c ON c.id=s.class_id WHERE s.state='closed'"
            args=()
            if u["role"]=="teacher":q+=" AND c.teacher_id=?";args=(actor,)
            if u["role"]=="student":q+=" AND a.student_id=?";args=(actor,)
            return [dict(r) for r in c.execute(q+" GROUP BY c.id,c.title,a.status ORDER BY c.title,a.status",args)]

    def audit(self,actor):
        with self.connect() as c:
            self._actor(c,actor,{"admin"})
            return [dict(r) for r in c.execute("SELECT id,actor,action,target,detail,at FROM audit ORDER BY id DESC LIMIT 200")]

    def notifications(self,actor):
        with self.connect() as c:
            self._actor(c,actor,ROLES)
            return [dict(r) for r in c.execute("SELECT * FROM notifications WHERE owner=? ORDER BY id DESC LIMIT 100",(actor,))]

    def read_notification(self,actor,nid):
        with self.connect(True) as c:
            self._actor(c,actor,ROLES)
            if not c.execute("UPDATE notifications SET read_at=COALESCE(read_at,?) WHERE id=? AND owner=?",(now(),nid,actor)).rowcount:raise Denied("Notification unavailable.")


    def report_rows(self,actor,cls=None,start=None,end=None):
        with self.connect() as c:
            u=self._actor(c,actor,ROLES)
            q="SELECT s.id AS session_id,c.title,c.section,s.opened,a.status,u.name AS student FROM attendance a JOIN sessions s ON s.id=a.session_id JOIN classes c ON c.id=s.class_id JOIN users u ON u.id=a.student_id WHERE s.state='closed'"
            params=[]
            if cls is not None:
                self._class(c,actor,cls)
                q+=" AND c.id=?";params.append(cls)
            if u["role"]=="teacher":q+=" AND c.teacher_id=?";params.append(actor)
            if u["role"]=="student":q+=" AND a.student_id=?";params.append(actor)
            try:
                if start:
                    date.fromisoformat(str(start));q+=" AND substr(s.opened,1,10)>=?";params.append(str(start))
                if end:
                    date.fromisoformat(str(end));q+=" AND substr(s.opened,1,10)<=?";params.append(str(end))
                if start and end and str(start)>str(end):raise ValueError()
            except ValueError:raise Denied("Choose a valid date range.") from None
            return [dict(r) for r in c.execute(q+" ORDER BY s.opened DESC,u.name LIMIT 10000",params)]

    def low_attendance(self,actor):
        with self.connect() as c:
            u=self._actor(c,actor,ROLES)
            sql="""SELECT c.title,c.section,u.name AS student,c.threshold,
            sum(CASE WHEN a.status IN ('present','late') THEN 1 ELSE 0 END) AS attended,
            sum(CASE WHEN a.status!='excused' THEN 1 ELSE 0 END) AS eligible
            FROM attendance a JOIN sessions s ON s.id=a.session_id JOIN classes c ON c.id=s.class_id
            JOIN users u ON u.id=a.student_id WHERE s.state='closed'"""
            args=()
            if u["role"]=="teacher":sql+=" AND c.teacher_id=?";args=(actor,)
            if u["role"]=="student":sql+=" AND a.student_id=?";args=(actor,)
            result=[]
            for row in c.execute(sql+" GROUP BY c.id,u.id",args):
                r=dict(row)
                if r["eligible"]:
                    r["attendance_percent"]=round(100*r["attended"]/r["eligible"],2)
                    if r["attendance_percent"]<r["threshold"]:result.append(r)
            return result

    def add_schedule(self,actor,cls,starts,title):
        try:
            d=datetime.fromisoformat(str(starts))
            if d.tzinfo is None:raise ValueError()
            starts=d.astimezone(timezone.utc).isoformat(timespec="minutes")
        except ValueError:raise Denied("Choose a valid timezone-aware time.") from None
        with self.connect(True) as c:
            self._class(c,actor,cls,True)
            local_day=(d.astimezone(timezone.utc)+timedelta(hours=5,minutes=30)).date().isoformat()
            holiday=c.execute("SELECT 1 FROM class_context cc JOIN departments dep ON dep.id=cc.department_id JOIN holidays h ON h.institution_id=dep.institution_id WHERE cc.class_id=? AND h.day=?",(cls,local_day)).fetchone()
            if holiday:raise Denied("This date is an institution holiday.")
            try:
                sid=c.execute("INSERT INTO class_schedule(class_id,starts,title) VALUES(?,?,?)",(cls,starts,text(title))).lastrowid
            except sqlite3.IntegrityError:raise Denied("A class is already scheduled at that time.") from None
            self._audit(c,actor,"schedule",sid)
            return sid

    def schedule(self,actor):
        with self.connect() as c:
            u=self._actor(c,actor,ROLES)
            q="SELECT t.starts,t.title,c.title AS subject,c.section FROM class_schedule t JOIN classes c ON c.id=t.class_id"
            args=()
            if u["role"]=="teacher":q+=" WHERE c.teacher_id=?";args=(actor,)
            if u["role"]=="student":q+=" WHERE c.id IN (SELECT class_id FROM enrollments WHERE student_id=?)";args=(actor,)
            return [dict(r) for r in c.execute(q+" ORDER BY starts",args)]

    def announce(self,actor,cls,title,message):
        with self.connect(True) as c:
            self._class(c,actor,cls,True)
            title,message=text(title),text(message,600)
            for r in c.execute("SELECT student_id FROM enrollments WHERE class_id=?",(cls,)):
                self._notify(c,r["student_id"],title,message)
            self._audit(c,actor,"announcement",cls,{"title":title})

    def deactivate(self,actor,target):
        with self.connect(True) as c:
            self._actor(c,actor,{"admin"})
            if actor==target:raise Denied("You cannot deactivate your own account.")
            if not c.execute("UPDATE users SET active=0 WHERE id=? AND active=1",(target,)).rowcount:raise Denied("Account unavailable.")
            c.execute("DELETE FROM recovery_tokens WHERE user_id=?",(target,))
            c.execute("DELETE FROM face_templates WHERE user_id=?",(target,))
            c.execute("DELETE FROM voice_templates WHERE user_id=?",(target,))
            c.execute("UPDATE biometric_consents SET revoked_at=? WHERE user_id=?",(now(),target))
            c.execute("UPDATE voice_consents SET revoked_at=? WHERE user_id=?",(now(),target))
            self._audit(c,actor,"deactivate_user",target)

    def consent(self,actor,granted):
        with self.connect(True) as c:
            self._actor(c,actor,{"student"})
            if granted:
                c.execute("INSERT INTO biometric_consents(user_id,granted_at,notice_version) VALUES(?,?,?) ON CONFLICT(user_id) DO UPDATE SET granted_at=excluded.granted_at,revoked_at=NULL,notice_version=excluded.notice_version",(actor,now(),"local-v1"))
            else:
                c.execute("UPDATE biometric_consents SET revoked_at=? WHERE user_id=?",(now(),actor))
                c.execute("DELETE FROM face_templates WHERE user_id=?",(actor,))
            self._audit(c,actor,"biometric_consent" if granted else "biometric_withdrawal",actor)

    def consent_status(self,actor):
        with self.connect() as c:
            self._actor(c,actor,{"student"})
            row=c.execute("SELECT granted_at,revoked_at,notice_version FROM biometric_consents WHERE user_id=?",(actor,)).fetchone()
            return dict(row) if row else None

    def store_template(self,actor,encrypted):
        with self.connect(True) as c:
            self._actor(c,actor,{"student"})
            if not c.execute("SELECT 1 FROM biometric_consents WHERE user_id=? AND revoked_at IS NULL",(actor,)).fetchone():raise Denied("Consent required.")
            if not isinstance(encrypted,bytes) or not 1<=len(encrypted)<=20000:raise Denied("Invalid encrypted template.")
            c.execute("INSERT INTO face_templates VALUES(?,?,?) ON CONFLICT(user_id) DO UPDATE SET encrypted=excluded.encrypted,created=excluded.created",(actor,encrypted,now()))
            self._audit(c,actor,"face_template_enrolled",actor)

    def get_template(self,actor,session,student):
        with self.connect() as c:
            self._actor(c,actor,{"teacher"})
            row=self._session(c,actor,session,True)
            if row["state"]!="open":raise Denied("Open attendance session required.")
            if not c.execute("SELECT 1 FROM attendance WHERE session_id=? AND student_id=?",(session,student)).fetchone():raise Denied("Student not in roster.")
            row=c.execute("SELECT t.encrypted FROM face_templates t JOIN biometric_consents b ON b.user_id=t.user_id JOIN users u ON u.id=t.user_id WHERE t.user_id=? AND b.revoked_at IS NULL AND u.active=1",(student,)).fetchone()
            if not row:raise Denied("No active consented template.")
            return row["encrypted"]


    def organization(self,actor):
        with self.connect() as c:
            self._actor(c,actor,{"admin"})
            return {key:[dict(r) for r in c.execute(sql)] for key,sql in {
                "institutions":"SELECT * FROM institutions ORDER BY name",
                "departments":"SELECT d.*,i.name AS institution FROM departments d JOIN institutions i ON i.id=d.institution_id ORDER BY d.name",
                "periods":"SELECT p.*,i.name AS institution FROM academic_periods p JOIN institutions i ON i.id=p.institution_id ORDER BY starts DESC",
                "assignments":"SELECT c.title,c.section,d.name AS department,p.label AS period FROM class_context x JOIN classes c ON c.id=x.class_id JOIN departments d ON d.id=x.department_id JOIN academic_periods p ON p.id=x.period_id",
                "holidays":"SELECT h.day,h.label,i.name AS institution FROM holidays h JOIN institutions i ON i.id=h.institution_id ORDER BY h.day"
            }.items()}

    def institution(self,actor,name):
        with self.connect(True) as c:
            self._actor(c,actor,{"admin"})
            try:rid=c.execute("INSERT INTO institutions(name) VALUES(?)",(text(name),)).lastrowid
            except sqlite3.IntegrityError:raise Denied("Institution exists.") from None
            self._audit(c,actor,"institution_created",rid);return rid

    def department(self,actor,inst,name):
        with self.connect(True) as c:
            self._actor(c,actor,{"admin"})
            try:rid=c.execute("INSERT INTO departments(institution_id,name) VALUES(?,?)",(inst,text(name))).lastrowid
            except sqlite3.IntegrityError:raise Denied("Invalid or duplicate department.") from None
            self._audit(c,actor,"department_created",rid);return rid

    def period(self,actor,inst,label,starts,ends):
        try:d1,d2=date.fromisoformat(str(starts)),date.fromisoformat(str(ends))
        except ValueError:raise Denied("Invalid date.") from None
        if d1>d2:raise Denied("End must follow start.")
        with self.connect(True) as c:
            self._actor(c,actor,{"admin"})
            try:rid=c.execute("INSERT INTO academic_periods(institution_id,label,starts,ends) VALUES(?,?,?,?)",(inst,text(label),str(d1),str(d2))).lastrowid
            except sqlite3.IntegrityError:raise Denied("Invalid or duplicate period.") from None
            self._audit(c,actor,"period_created",rid);return rid

    def assign_class(self,actor,cls,dep,period):
        with self.connect(True) as c:
            self._actor(c,actor,{"admin"})
            self._class(c,actor,cls,True)
            row=c.execute("SELECT 1 FROM departments d JOIN academic_periods p ON p.institution_id=d.institution_id WHERE d.id=? AND p.id=?",(dep,period)).fetchone()
            if not row:raise Denied("Department and period belong to different institutions.")
            c.execute("INSERT INTO class_context VALUES(?,?,?) ON CONFLICT(class_id) DO UPDATE SET department_id=excluded.department_id,period_id=excluded.period_id",(cls,dep,period))
            self._audit(c,actor,"class_assigned",cls,{"department":dep,"period":period})

    def holiday(self,actor,inst,day,label):
        try:d=date.fromisoformat(str(day))
        except ValueError:raise Denied("Invalid holiday date.") from None
        with self.connect(True) as c:
            self._actor(c,actor,{"admin"})
            try:c.execute("INSERT INTO holidays VALUES(?,?,?)",(inst,str(d),text(label)))
            except sqlite3.IntegrityError:raise Denied("Invalid or duplicate holiday.") from None
            self._audit(c,actor,"holiday_added",inst,{"day":str(d)})


    def voice_consent(self,actor,granted):
        with self.connect(True) as c:
            self._actor(c,actor,{"student"})
            if granted:
                c.execute("INSERT INTO voice_consents(user_id,granted_at) VALUES(?,?) ON CONFLICT(user_id) DO UPDATE SET granted_at=excluded.granted_at,revoked_at=NULL",(actor,now()))
            else:
                c.execute("UPDATE voice_consents SET revoked_at=? WHERE user_id=?",(now(),actor))
                c.execute("DELETE FROM voice_templates WHERE user_id=?",(actor,))
            self._audit(c,actor,"voice_consent" if granted else "voice_withdrawal",actor)

    def voice_consent_status(self,actor):
        with self.connect() as c:
            self._actor(c,actor,{"student"})
            row=c.execute("SELECT granted_at,revoked_at FROM voice_consents WHERE user_id=?",(actor,)).fetchone()
            return dict(row) if row else None

    def store_voice(self,actor,encrypted):
        with self.connect(True) as c:
            self._actor(c,actor,{"student"})
            if not c.execute("SELECT 1 FROM voice_consents WHERE user_id=? AND revoked_at IS NULL",(actor,)).fetchone():raise Denied("Voice consent required.")
            if not isinstance(encrypted,bytes) or not 1<=len(encrypted)<=20000:raise Denied("Invalid encrypted template.")
            c.execute("INSERT INTO voice_templates VALUES(?,?,?) ON CONFLICT(user_id) DO UPDATE SET encrypted=excluded.encrypted,created=excluded.created",(actor,encrypted,now()))
            self._audit(c,actor,"voice_template_enrolled",actor)

    def get_voice(self,actor,session,student):
        with self.connect() as c:
            self._actor(c,actor,{"teacher"})
            row=self._session(c,actor,session,True)
            if row["state"]!="open":raise Denied("Open attendance session required.")
            if not c.execute("SELECT 1 FROM attendance WHERE session_id=? AND student_id=?",(session,student)).fetchone():raise Denied("Student not in roster.")
            row=c.execute("SELECT t.encrypted FROM voice_templates t JOIN voice_consents v ON v.user_id=t.user_id JOIN users u ON u.id=t.user_id WHERE t.user_id=? AND v.revoked_at IS NULL AND u.active=1",(student,)).fetchone()
            if not row:raise Denied("No active consented voice template.")
            return row["encrypted"]


    def change_password(self,actor,old,new):
        with self.connect(True) as c:
            self._actor(c,actor,ROLES)
            row=c.execute("SELECT pw FROM users WHERE id=?",(actor,)).fetchone()
            if not verify(old,row["pw"]):raise Denied("Incorrect current password.")
            c.execute("UPDATE users SET pw=? WHERE id=?",(password_hash(new),actor))
            c.execute("DELETE FROM recovery_tokens WHERE user_id=?",(actor,))
            self._revoke_sessions(c,actor)
            self._audit(c,actor,"password_change",actor)

    def issue_reset(self,actor,target):
        with self.connect(True) as c:
            self._actor(c,actor,{"admin"})
            if actor==target:raise Denied("Use your account password change.")
            self._actor(c,target,ROLES)
            raw=secrets.token_urlsafe(32)
            hashed=hashlib.sha256(raw.encode()).hexdigest()
            expiry=(datetime.now(timezone.utc)+timedelta(minutes=15)).isoformat(timespec="seconds")
            c.execute("DELETE FROM recovery_tokens WHERE user_id=?",(target,))
            c.execute("INSERT INTO recovery_tokens VALUES(?,?,?)",(hashed,target,expiry))
            self._audit(c,actor,"recovery_issued",target)
            return raw

    def reset_password(self,email,token,new):
        if len(str(token))>128:raise Denied("Invalid or expired recovery code.")
        digest=hashlib.sha256(str(token).encode()).hexdigest()
        with self.connect(True) as c:
            row=c.execute("SELECT r.user_id FROM recovery_tokens r JOIN users u ON u.id=r.user_id WHERE r.digest=? AND r.expires>? AND u.email=? AND u.active=1",(digest,now(),str(email).strip().lower())).fetchone()
            if not row:raise Denied("Invalid or expired recovery code.")
            uid=row["user_id"]
            c.execute("UPDATE users SET pw=? WHERE id=?",(password_hash(new),uid))
            c.execute("DELETE FROM recovery_tokens WHERE user_id=?",(uid,))
            self._revoke_sessions(c,uid)
            self._audit(c,uid,"recovery_completed",uid)


    def mark_many(self,actor,sid,updates):
        if not updates or len(updates)>1000:raise Denied("Select up to 1,000 roster entries.")
        if any(v not in STATUSES for v in updates.values()):raise Denied("Invalid attendance status.")
        with self.connect(True) as c:
            session=self._session(c,actor,sid,True)
            if session["state"]!="open":raise Denied("Use a correction for closed sessions.")
            for student,status in updates.items():
                old=c.execute("SELECT status FROM attendance WHERE session_id=? AND student_id=?",(sid,student)).fetchone()
                if not old:raise Denied("Student not in session roster.")
                if old["status"]!=status:
                    c.execute("UPDATE attendance SET status=?,marked=?,source='manual' WHERE session_id=? AND student_id=?",(status,now(),sid,student))
                    self._audit(c,actor,"mark",f"{sid}:{student}",{"from":old["status"],"to":status,"reason":"Teacher bulk roll call"})
