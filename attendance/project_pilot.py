"""Isolated, adult-volunteer project workspace; never institutional attendance."""
import hashlib
import hmac
import secrets
from datetime import datetime, timezone, timedelta
from attendance.core import Store, Denied, ROOT, now
from attendance import lab, biometrics, voice

PILOT_DB=ROOT/".local"/"project-pilot.db"
KEYS={"face":ROOT/".local"/"project-pilot-face.key", "voice":ROOT/".local"/"project-pilot-voice.key"}
TABLES={"face":("face_templates","biometric_consents"), "voice":("voice_templates","voice_consents")}

class ProjectPilotStore(Store):
    def __init__(self,path=PILOT_DB):
        super().__init__(path)
        with self.connect(True) as c:
            c.execute("CREATE TABLE IF NOT EXISTS project_invites(digest TEXT PRIMARY KEY, expires TEXT NOT NULL, issuer INTEGER NOT NULL REFERENCES users(id))")

    def invite(self,actor):
        raw=secrets.token_urlsafe(24)
        digest=hashlib.sha256(raw.encode()).hexdigest()
        expires=(datetime.now(timezone.utc)+timedelta(days=7)).isoformat(timespec="seconds")
        with self.connect(True) as c:
            self._actor(c,actor,{"admin"})
            c.execute("INSERT INTO project_invites VALUES(?,?,?)",(digest,expires,actor))
            self._audit(c,actor,"project_invite_created","participant")
        return raw

    def sign_up(self,code,email,name,password):
        if not isinstance(code,str) or len(code)>100:raise Denied("Invalid or expired invitation.")
        digest=hashlib.sha256(code.strip().encode()).hexdigest()
        with self.connect(True) as c:
            invite=c.execute("SELECT i.issuer FROM project_invites i JOIN users u ON u.id=i.issuer WHERE i.digest=? AND i.expires>? AND u.active=1 AND u.role='admin'",(digest,now())).fetchone()
            if not invite:raise Denied("Invalid or expired invitation.")
            uid=self._user(c,invite["issuer"],email,name,"student",password)
            c.execute("DELETE FROM project_invites WHERE digest=?",(digest,))
            return uid

    def open_checkins(self,actor):
        with self.connect() as c:
            self._actor(c,actor,{"student"})
            return [dict(r) for r in c.execute("SELECT s.id,c.title,c.section,a.status,a.marked FROM attendance a JOIN sessions s ON s.id=a.session_id JOIN classes c ON c.id=s.class_id WHERE a.student_id=? AND s.state='open' ORDER BY s.id DESC",(actor,))]

    def _self_template(self,c,actor,sid,kind):
        self._actor(c,actor,{"student"})
        if kind not in TABLES:raise Denied("Unknown biometric modality.")
        row=c.execute("SELECT a.status FROM attendance a JOIN sessions s ON s.id=a.session_id WHERE a.student_id=? AND a.session_id=? AND s.state='open'",(actor,sid)).fetchone()
        if not row:raise Denied("No open project session for your account.")
        t,b=TABLES[kind]
        template=c.execute(f"SELECT t.encrypted FROM {t} t JOIN {b} b ON b.user_id=t.user_id WHERE t.user_id=? AND b.revoked_at IS NULL",(actor,)).fetchone()
        if not template:raise Denied("No active consented enrollment for this method.")
        return row["status"],template["encrypted"]

    def encode(self,kind,values):
        module=biometrics if kind=="face" else voice
        return module.encrypt(values,KEYS[kind])

    def decode(self,kind,template):
        module=biometrics if kind=="face" else voice
        return module.decrypt(template,KEYS[kind])

    def enroll_media(self,actor,kind,raw):
        if kind not in TABLES:raise Denied("Unknown biometric modality.")
        self._require_consent(actor,kind)
        values=lab.infer(kind,raw,f"project-{actor}")
        encrypted=self.encode(kind,values)
        (self.store_template if kind=="face" else self.store_voice)(actor,encrypted)

    def _require_consent(self,actor,kind):
        consent=(self.consent_status if kind=="face" else self.voice_consent_status)(actor)
        if not consent or consent["revoked_at"]:raise Denied("Consent required.")

    def verify_self(self,actor,sid,kind,raw):
        with self.connect() as c:
            status,template=self._self_template(c,actor,sid,kind)
        if status!="absent":return "already_recorded"
        reference=self.decode(kind,template)
        values=lab.infer(kind,raw,f"project-{actor}")
        _,possible=lab.compare(kind,reference,values)
        with self.connect(True) as c:
            status,current=self._self_template(c,actor,sid,kind)
            if not hmac.compare_digest(template,current):raise Denied("Enrollment changed; retry.")
            if status!="absent":return "already_recorded"
            if not possible:return "review"
            c.execute("UPDATE attendance SET status='present',marked=?,source=? WHERE session_id=? AND student_id=?",(now(),"project_"+kind,sid,actor))
            self._audit(c,actor,"project_biometric_checkin",f"{sid}:{actor}",{"method":kind,"status":"present","experimental":True})
            return "present"
