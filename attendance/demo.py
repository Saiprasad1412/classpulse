"""Explicitly synthetic preview data, never used in the normal local workspace."""
import secrets
from datetime import datetime,timezone,timedelta
from attendance.core import Store, ROOT

DEMO_DB=ROOT/".local"/"demo-attendance.db"

def seed():
    db=Store(DEMO_DB)
    with db.connect() as c:
        if c.execute("SELECT 1 FROM users LIMIT 1").fetchone():return db
    password=secrets.token_urlsafe(24)
    admin=db.bootstrap("admin@demo.invalid","Demo Administrator",password)
    teacher=db.user_create(admin,"teacher@demo.invalid","Priya · Demo Teacher","teacher",password)
    students=[db.user_create(admin,f"student{i}@demo.invalid",f"Demo Student {i}","student",password) for i in range(1,7)]
    for title,section in (("Data Structures","CSE-A"),("Database Systems","CSE-A"),("Machine Learning","CSE-B")):
        cls=db.create_class(teacher,title,section,75)
        code=next(x["code"] for x in db.classes(teacher) if x["id"]==cls)
        for s in students:db.enroll(s,code)
        for j in range(4):
            sid=db.open_session(teacher,cls)
            for i,s in enumerate(students):
                status="absent" if (i+j)%5==0 else "late" if (i+j)%7==0 else "present"
                db.mark(teacher,sid,s,status,"Synthetic demo fixture")
            db.close_session(teacher,sid)
        db.add_schedule(teacher,cls,(datetime.now(timezone.utc)+timedelta(days=1+cls)).isoformat(),"Next class")
        db.announce(teacher,cls,"Welcome","Fictional demo announcement")
    return db

def role_id(db,role):
    """Use active fictional demo identities, preserving edits to the demo roster."""
    emails={"admin":["admin@demo.invalid"],"teacher":["teacher@demo.invalid"],
            "student":[f"student{i}@demo.invalid" for i in range(1,7)]}
    with db.connect() as c:
        for email in emails.get(role,[]):
            row=c.execute("SELECT id,role FROM users WHERE email=? AND active=1",(email,)).fetchone()
            if row and row["role"]==role:return row["id"]
    from attendance.core import Denied
    raise Denied("No active fictional account for this demo role.")
