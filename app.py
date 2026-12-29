"""ClassPulse local course-upgrade app. All dashboards use stored records."""
import csv
from html import escape
import io
import os
import time

import pandas as pd
import streamlit as st

from attendance.core import DEFAULT_DB, Denied, STATUSES, Store
from attendance import exports
from attendance.auth_session import LoginLimiter, expired
from datetime import datetime, timezone, timedelta

st.set_page_config(page_title="ClassPulse | Attendance Management", page_icon=":material/school:", layout="wide", initial_sidebar_state="collapsed")

@st.cache_resource
def service():
    if os.getenv("ATTENDANCE_PROJECT_PILOT")=="1":
        if any(os.getenv(k)=="1" for k in ("ATTENDANCE_DEMO","ATTENDANCE_CLOUD","ATTENDANCE_POSTGRES")):
            raise Denied("Project pilot must use its isolated local database.")
        if os.getenv("CLASSPULSE_PROJECT_HOSTED")=="1":
            from attendance.project_cloud import HostedProjectStore
            return HostedProjectStore()
        from attendance.project_pilot import ProjectPilotStore
        return ProjectPilotStore()
    if os.getenv("ATTENDANCE_CLOUD")=="1":
        if os.getenv("ATTENDANCE_DEMO")=="1":raise Denied("Cloud workspace cannot use demo access.")
        from attendance.cloud_postgres import PrivatePostgresStore
        return PrivatePostgresStore()
    if os.getenv("ATTENDANCE_DEMO")=="1":
        from attendance.demo import seed
        return seed()
    if os.getenv("ATTENDANCE_POSTGRES")=="1":
        from attendance.postgres import PostgresStore
        return PostgresStore()
    return Store(DEFAULT_DB)

db=service()
DEMO=os.getenv("ATTENDANCE_DEMO")=="1"
CLOUD=os.getenv("ATTENDANCE_CLOUD")=="1"
PROJECT=os.getenv("ATTENDANCE_PROJECT_PILOT")=="1"
PROJECT_HOSTED=PROJECT and os.getenv("CLASSPULSE_PROJECT_HOSTED")=="1"
st.markdown("""
<style>
[data-testid="stHeader"]{background:light-dark(#F5F7FB,#111C28)!important;height:2.6rem!important;min-height:2.6rem!important;}
.block-container{max-width:1320px;padding-top:2.85rem;padding-bottom:3rem}
[data-testid="stLayoutWrapper"]:has(> .st-key-workspace_header){position:sticky;top:2.6rem;z-index:90;background:light-dark(#F5F7FB,#111C28);padding-bottom:4px}
.st-key-workspace_header{border:1px solid light-dark(#DCE3EC,#2B3D4E);border-radius:16px;padding:14px 20px 0;background:light-dark(#FFFFFF,#1A2836);box-shadow:0 8px 24px rgba(12,28,45,.06);gap:.25rem}
.st-key-navbar_brand [data-testid="stHorizontalBlock"]{display:grid!important;grid-template-columns:minmax(0,1fr) auto!important;align-items:center;gap:12px}
.st-key-navbar_brand [data-testid="stColumn"]{width:100%!important;min-width:0!important}
.brand-lockup{display:flex;align-items:center;gap:11px;white-space:nowrap}
.brand-mark{display:grid;place-items:center;width:36px;height:36px;background:#087F8C;color:white;border-radius:10px;font-weight:850;font-size:1rem;letter-spacing:-.06em;flex:0 0 auto}
.workspace-brand{font-weight:800;letter-spacing:-.04em;font-size:1.25rem;line-height:1.2}
.workspace-meta{font-size:.73rem;color:light-dark(#637489,#9FB0C0)}
.st-key-navbar_brand [data-testid="stPopoverButton"]{border:1px solid light-dark(#DCE3EC,#38495A);background:transparent;border-radius:10px;min-height:40px}
.st-key-navbar_links [data-testid="stHorizontalBlock"]{display:flex!important;flex-wrap:wrap!important;gap:4px!important}
.st-key-navbar_links [data-testid="stColumn"]{flex:1 1 auto!important;width:auto!important;min-width:max-content!important}
.st-key-navbar_links button{white-space:nowrap;border:0!important;border-bottom:3px solid transparent!important;border-radius:0!important;background:transparent!important;color:light-dark(#52657A,#B7C8D7)!important;font-weight:600;min-height:44px;padding:8px 10px!important;box-shadow:none!important}
.st-key-navbar_links button[kind="primary"],.st-key-navbar_links [data-testid="stBaseButton-primary"]{color:light-dark(#066B76,#75E2D6)!important;border-bottom-color:#087F8C!important;font-weight:750;background:light-dark(#EEF9F8,#1C3B43)!important;border-radius:8px 8px 0 0!important}
.st-key-navbar_links button:hover{color:light-dark(#087F8C,#75E2D6)!important;background:light-dark(#F2F8F8,#233746)!important}
.st-key-navbar_links button:focus-visible{outline:2px solid #087F8C;outline-offset:2px}
.st-key-workspace_path [data-testid="stHorizontalBlock"]{align-items:center;gap:8px}
.st-key-workspace_path button{border:none!important;background:transparent!important;color:light-dark(#08717F,#76DFD4)!important;font-weight:650}
.path-label{color:light-dark(#62748A,#9FB0C0);font-size:.84rem;padding:.45rem 0}
@media(max-width:760px){[data-testid="stLayoutWrapper"]:has(> .st-key-workspace_header){position:relative;top:auto}.st-key-workspace_header{padding:10px 12px 0;border-radius:13px}.st-key-navbar_links [data-testid="stHorizontalBlock"]{display:grid!important;grid-template-columns:repeat(3,minmax(0,1fr));gap:2px!important}.st-key-navbar_links [data-testid="stColumn"]{width:100%!important;min-width:0!important}.st-key-navbar_links button{white-space:normal;font-size:.77rem;min-height:42px;padding:4px!important}.st-key-navbar_links button [data-testid="stMarkdownContainer"],.st-key-navbar_links button [data-testid="stMarkdownContainer"] p{white-space:normal!important;overflow:visible!important;text-overflow:clip!important;line-height:1.16!important;font-size:.77rem!important;word-break:normal!important}.workspace-brand{font-size:1.15rem}.workspace-meta{font-size:.69rem}.brand-mark{width:32px;height:32px}.block-container h1{font-size:2rem}.st-key-workspace_path [data-testid="stHorizontalBlock"]{display:grid!important;grid-template-columns:auto minmax(0,1fr)}.st-key-workspace_path [data-testid="stColumn"]{width:100%!important;min-width:0!important}}
[data-testid="stMetric"]{padding:1rem;border:1px solid rgba(115,135,155,.24);border-radius:15px;background:rgba(115,135,155,.045)}
[data-testid="stMetricLabel"]{font-weight:650}
[data-testid="stDataFrame"]{border:1px solid rgba(115,135,155,.20);border-radius:12px}
.snap-hero{padding:2.2rem 2.4rem;border-radius:22px;border:1px solid rgba(115,135,155,.22);background:linear-gradient(120deg,#132B3F,#124B50);color:white;margin-bottom:1.4rem}
.snap-hero h1{font-size:clamp(2rem,4vw,3rem);font-weight:780;color:white;margin:.2rem 0 .7rem}
.snap-hero p{color:#C9E3E5;max-width:580px;margin-bottom:0}
[data-testid="stAppDeployButton"]{display:none}
.stats-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(145px,1fr));gap:12px;margin:.6rem 0 1.1rem}
.stat-card{border:1px solid rgba(115,135,155,.22);background:rgba(115,135,155,.035);border-radius:16px;padding:18px;min-height:114px;position:relative;overflow:hidden}
.stat-card:before{content:"";position:absolute;top:0;left:0;width:100%;height:4px;background:var(--card-accent,#087F8C)}
.stat-card .label{font-size:.82rem;font-weight:650;opacity:.74;display:block}
.stat-card .value{font-size:1.95rem;font-weight:760;letter-spacing:-.04em;display:block;margin-top:.35rem}
.stat-card .detail{display:block;font-size:.75rem;opacity:.65;margin-top:.3rem}
.metric-note{font-size:.8rem;opacity:.72}
.demo-badge{font-size:.78rem;color:#805500;background:#FFFAE9;border:1px solid #F2E2A6;padding:7px 12px;border-radius:9px;display:inline-block;margin-bottom:12px}
.snap-eyebrow{color:#9CE9DE;font-weight:700;letter-spacing:.14em;font-size:.8rem}
@media(max-width:640px){.snap-hero{padding:1.2rem}.block-container{padding-top:1rem}}
section[data-testid="stVerticalBlockBorderWrapper"]{border-radius:15px}
h1,h2,h3{letter-spacing:-.035em}
.stButton button,.stDownloadButton button{border-radius:10px}
</style>""",unsafe_allow_html=True)

@st.cache_resource
def auth_limiter():
    return LoginLimiter()

def start_session(actor,epoch):
    stamp=time.monotonic()
    st.session_state.actor=actor
    st.session_state.epoch=epoch
    st.session_state.started_at=stamp
    st.session_state.last_seen=stamp

def act(fn,*args):
    try:
        result=fn(*args)
        st.session_state["toast"]="Saved successfully."
        st.rerun()
        return result
    except Denied as e:
        st.error(str(e))

def table(rows):
    if rows:st.dataframe(pd.DataFrame(rows),hide_index=True,width="stretch")
    else:st.info("No records yet.")

def csv_download(rows,name):
    if not rows:return
    out=io.StringIO();writer=csv.DictWriter(out,fieldnames=list(rows[0]));writer.writeheader()
    def safe(v):
        return "'"+v if isinstance(v,str) and v[:1] in ("=","+","-","@","\t","\r","\n") else v
    for row in rows:writer.writerow({k:safe(v) for k,v in row.items()})
    st.download_button("Export CSV",out.getvalue(),name+".csv",mime="text/csv")

def shortcuts(role,items):
    cols=st.columns(len(items))
    for col,(label,target,description) in zip(cols,items):
        with col:
            with st.container(border=True):
                st.markdown("**"+label+"**")
                st.caption(description)
                st.button("Open "+target,key=role+"-quick-"+target,width="stretch",type="primary",on_click=lambda t=target:st.session_state.__setitem__("nav_"+role,t))

PAGES = {
    "admin": ["Overview", "Users", "Institution", "Classes", "Reports", "Audit log", "Notifications"],
    "teacher": ["Overview", "Classes", "Attendance sessions", "Corrections", "Timetable", "Reports", "Notifications"],
    "student": ["Overview", "My classes", "Attendance", "Timetable", "Reports", "Biometric consent", "Notifications"],
}

def workspace_navigation(identity,actor):
    role=identity["role"]
    key="nav_"+role
    from attendance.lab import allowed
    lab_allowed=allowed(identity["email"],os.environ.get("CLASSPULSE_BIOMETRIC_LAB")=="1",CLOUD,DEMO)
    nav_pages=PAGES[role]+(["Recognition lab"] if lab_allowed else [])
    options=nav_pages+["Account settings"]
    if st.session_state.get(key) not in options:
        st.session_state[key]="Overview"
    page=st.session_state[key]
    unread=sum(n["read_at"] is None for n in db.notifications(actor))
    with st.container(key="workspace_header"):
        with st.container(key="navbar_brand"):
            head, action=st.columns([4,1],vertical_alignment="center")
            with head:
                st.markdown('<div class="brand-lockup"><div class="brand-mark" aria-hidden="true">CP</div><div><div class="workspace-brand">ClassPulse</div><div class="workspace-meta">'+escape(role.title())+' workspace'+(' · Project experiment' if PROJECT else ' · Fictional pilot' if CLOUD else ' · Demo' if DEMO else '')+'</div></div></div>',unsafe_allow_html=True)
            with action:
                with st.popover("Account",icon=":material/account_circle:",width="stretch"):
                    st.markdown("**"+escape(identity["name"])+"**")
                    st.caption(role.title()+(" · "+str(unread)+" unread notifications" if unread else ""))
                    st.button("Account settings",key="workspace-account",on_click=lambda:st.session_state.__setitem__(key,"Account settings"),width="stretch")
                    if st.button("Sign out",key="workspace-signout",width="stretch"):
                        st.session_state.clear()
                        st.rerun()
        with st.container(key="navbar_links"):
            cols=st.columns(len(nav_pages),gap="small")
            for col,target in zip(cols,nav_pages):
                col.button(target,key="navbutton-"+role+"-"+target,type="primary" if page==target else "secondary",width="stretch",on_click=lambda t=target:st.session_state.__setitem__(key,t))
    if page!="Overview":
        with st.container(key="workspace_path"):
            back,trail=st.columns([1,4],vertical_alignment="center",gap="small")
            back.button("Back to Overview",icon=":material/arrow_back:",key="back-"+role,on_click=lambda:st.session_state.__setitem__(key,"Overview"),width="stretch")
            trail.markdown('<div class="path-label">'+escape(role.title())+' / <strong>'+escape(page)+'</strong></div>',unsafe_allow_html=True)
    return page


def metric_cards(items):
    colors=["#087F8C","#18A47B","#C77D24","#4259C8"]
    cards=[]
    for i,(label,value,detail) in enumerate(items):
        cards.append(f'<div class="stat-card" style="--card-accent:{colors[i%len(colors)]}"><span class="label">{escape(str(label))}</span><strong class="value">{escape(str(value))}</strong><span class="detail">{escape(str(detail))}</span></div>')
    st.markdown('<div class="stats-grid">'+''.join(cards)+'</div>',unsafe_allow_html=True)

def summary(actor):
    rows=db.analytics(actor)
    counts={s:0 for s in STATUSES}
    for r in rows:counts[r["status"]]+=r["total"]
    count=sum(counts.values())
    denominator=count-counts["excused"]
    rate=(counts["present"]+counts["late"])/denominator*100 if denominator else 0
    metric_cards([("Closed records",count,"Finalized attendance entries"),("Present",counts["present"],"On-time records"),("Late",counts["late"],"Late arrivals"),("Attendance",f"{rate:.1f}%" if denominator else "—","Excluding excused")])
    st.caption("Attendance = (present + late) / (present + late + absent). Excused records excluded.")
    if rows:
        st.subheader("Attendance by class")
        frame=pd.DataFrame(rows)
        chart=frame.pivot_table(index="title",columns="status",values="total",aggfunc="sum",fill_value=0)
        import altair as alt
        color=alt.Color("status:N",scale=alt.Scale(domain=["present","late","absent","excused"],range=["#18A47B","#D99940","#E26C74","#7796CD"]),title="Status")
        bars=alt.Chart(frame).mark_bar(cornerRadiusEnd=4).encode(x=alt.X("title:N",title=None,axis=alt.Axis(labelAngle=0)),y=alt.Y("total:Q",title="Records"),color=color,tooltip=["title:N","status:N","total:Q"]).properties(height=280)
        st.altair_chart(bars,width="stretch")
        totals=[]
        for title,group in frame.groupby("title"):
            values=dict(zip(group["status"],group["total"]))
            present=values.get("present",0);late=values.get("late",0);absent=values.get("absent",0)
            eligible=present+late+absent
            totals.append({"Subject":title,"Present":present,"Late":late,"Absent":absent,"Attendance %":round(100*(present+late)/eligible,1) if eligible else None})
        st.subheader("Subject-wise attendance")
        table(totals)
    else:st.info("Attendance analytics appear after a teacher closes a session.")

def student(actor,page):
    classes=db.classes(actor)
    if page=="Overview":
        st.title("Student overview")
        st.caption("Your personal attendance workspace")
        shortcuts("student", [("Your attendance","Attendance","Review your attendance and request corrections."),("Join a class","My classes","Enter an enrollment code."),("Upcoming classes","Timetable","See scheduled lessons.")])
        metric_cards([("My classes",len(classes),"Enrolled subjects")])
        summary(actor)
    elif page=="My classes":
        st.title("My classes")
        with st.form("join"):
            code=st.text_input("Enrollment code",max_chars=20)
            if st.form_submit_button("Join class",type="primary"):act(db.enroll,actor,code)
        table(classes)
    elif page=="Attendance":
        st.title("Attendance history")
        if PROJECT:project_checkin(actor)
        rows=db.history(actor)
        table(rows);csv_download(rows,"my-attendance")
        if rows:
            st.subheader("Request a correction")
            with st.form("correction"):
                row=st.selectbox("Session",rows,format_func=lambda r:f"{r['title']} | {r['opened']} | {r['status']}")
                status=st.selectbox("Requested status",sorted(STATUSES))
                reason=st.text_area("Reason",max_chars=300)
                if st.form_submit_button("Submit request",type="primary"):act(db.request_correction,actor,row["session_id"],status,reason)
    elif page=="Timetable":
        st.title("Class timetable");table(db.schedule(actor))
    elif page=="Reports":
        reports(actor)
    elif page=="Biometric consent":
        consent_screen(actor)
    else: notifications(actor)

def teacher(actor,page):
    classes=db.classes(actor)
    if page=="Overview":
        st.title("Teaching overview")
        st.caption("Manage class sessions and review participation")
        shortcuts("teacher", [("Take attendance","Attendance sessions","Start or resume a session."),("Manage classes","Classes","Create classes and enrollment codes."),("Requests","Corrections","Review student correction requests.")])
        metric_cards([("Classes",len(classes),"Assigned subjects"),("Enrollments",sum(c["enrolled"] for c in classes),"Student memberships")])
        summary(actor)
    elif page=="Classes":
        st.title("Your classes")
        with st.form("create"):
            title=st.text_input("Class / subject")
            section=st.text_input("Section")
            threshold=st.number_input("Minimum attendance %",min_value=1,max_value=100,value=75,step=1)
            if st.form_submit_button("Create class",type="primary"):act(db.create_class,actor,title,section,int(threshold))
        table(classes)
        st.caption("Share the enrollment code only with intended students.")
    elif page=="Notifications":
        notifications(actor)
    elif page=="Reports":
        reports(actor)
    elif page=="Timetable":
        st.title("Timetable and announcements")
        if classes:
            cls=st.selectbox("Class",classes,format_func=lambda c:c["title"])["id"]
            with st.form("schedule"):
                d=st.date_input("Class date")
                t=st.time_input("Class time (IST)")
                topic=st.text_input("Class topic")
                if st.form_submit_button("Save schedule"):
                    starts=datetime.combine(d,t,tzinfo=timezone(timedelta(hours=5,minutes=30))).isoformat()
                    act(db.add_schedule,actor,cls,starts,topic)
            with st.form("announce"):
                title=st.text_input("Announcement title")
                message=st.text_area("Message",max_chars=600)
                if st.form_submit_button("Post in-app announcement"):
                    act(db.announce,actor,cls,title,message)
        table(db.schedule(actor))
    elif not classes:
        st.title(page);st.info("Create a class first.")
    else:
        st.title(page)
        selected=st.selectbox("Select class",classes,format_func=lambda c:f"{c['title']} · {c['section']}")
        cls=selected["id"]
        if page=="Attendance sessions":
            sessions=db.sessions(actor,cls)
            active=next((s for s in sessions if s["state"]=="open"),None)
            if not active:
                if st.button("Start attendance session",type="primary"):act(db.open_session,actor,cls)
            else:
                sid=active["id"]
                st.success("Session is open. The current enrollment roster is frozen for this session.")
                if PROJECT:
                    st.caption("Participants can check in from their own accounts. Refresh to view updated voluntary project check-ins.")
                    st.button("Refresh roster",key=f"project-refresh-{sid}")
                roster=db.roster(actor,sid)
                if roster:
                    with st.form("manual"):
                        student=st.selectbox("Student",roster,format_func=lambda r:r["name"])
                        status=st.selectbox("Status",sorted(STATUSES))
                        if st.form_submit_button("Save attendance",type="primary"):act(db.mark,actor,sid,student["student_id"],status)
                    with st.expander("Bulk roll call - edit the whole roster"):
                        with st.form("bulk-roll-call"):
                            editable=pd.DataFrame(roster)[["student_id","name","status"]]
                            changed=st.data_editor(editable,hide_index=True,width="stretch",disabled=["student_id","name"],num_rows="fixed",column_config={"status":st.column_config.SelectboxColumn("Status",options=sorted(STATUSES),required=True)})
                            if st.form_submit_button("Save roster",type="primary"):
                                act(db.mark_many,actor,sid,{int(row.student_id):str(row.status) for row in changed.itertuples()})
                    table(roster)
                else:st.info("No students were enrolled when the session started.")
                absent=sum(r["status"]=="absent" for r in roster)
                st.caption(f"{absent} roster entries are currently marked absent. Review before finalizing.")
                if st.checkbox("I reviewed the roster and confirm all statuses",key=f"close-confirm-{sid}") and st.button("Close session and finalize records",type="primary"):
                    act(db.close_session,actor,sid)
            table(sessions)
            if sessions:
                record=st.selectbox("View session roster",sessions,format_func=lambda s:f"#{s['id']} | {s['state']} | {s['opened']}")
                rows=db.roster(actor,record["id"]);table(rows);csv_download(rows,"attendance-session-"+str(record["id"]))
            if active and roster and (DEMO or CLOUD):
                st.info("Biometric checks are disabled in this demo or cloud pilot. The manual roll-call flow above is fully interactive.")
            if active and roster and not (DEMO or CLOUD or PROJECT):
                with st.expander("Experimental opt-in face check"):
                    st.caption("Teacher-supervised one-to-one check only. No face login, no auto attendance, no proven liveness. Use manual roll call whenever the student declines.")
                    subject=st.selectbox("Select consenting student",roster,format_func=lambda r:r["name"],key=f"face-target-{sid}")
                    scope=f"check-face-{sid}-{subject['student_id']}"
                    if st.checkbox("Student consents to this check and is physically present",key=scope+"-consent"):
                        image=capture_sample("face",scope,"Capture one face")
                        if image and st.button("Compare consented template"):
                            try:
                                from attendance.biometrics import extract_face,decrypt,distance,THRESHOLD
                                template=db.get_template(actor,sid,subject["student_id"])
                                score=distance(decrypt(template),extract_face(image.getvalue()))
                                st.info("Possible match; teacher must confirm manually." if score<=THRESHOLD else "No confident match; use manual verification.")
                                st.caption("Experimental distance "+format(score,".3f")+". Not liveness proof or an accuracy guarantee.")
                            except Denied as e:st.warning(str(e))
                from attendance import voice
                if voice.available():
                    with st.expander("Experimental opt-in voice check"):
                        st.caption("One selected student only; no group recording, no proven replay protection.")
                        vstudent=st.selectbox("Voice check student",roster,format_func=lambda r:r["name"],key=f"voice-target-{sid}")
                        scope=f"check-voice-{sid}-{vstudent['student_id']}"
                        if st.checkbox("Student consents and is physically present for this voice check",key=scope+"-consent"):
                            wav=capture_sample("voice",scope,"Record a short phrase")
                            if wav and st.button("Compare consented voice template"):
                                try:
                                    template=db.get_voice(actor,sid,vstudent["student_id"])
                                    sim=voice.similarity(voice.decrypt(template),voice.extract_voice(wav.getvalue()))
                                    st.info("Possible match; verify manually." if sim>=voice.THRESHOLD else "No confident match; use manual verification.")
                                except Denied as e:st.warning(str(e))
                else:
                    st.caption("Voice verification is unavailable until a safe compatible model is installed. Continue with manual roll call.")
        else:
            requests=db.corrections(actor,cls)
            table(requests)
            pending=[q for q in requests if q["state"]=="pending"]
            if pending:
                request=st.selectbox("Pending request",pending,format_func=lambda q:f"{q['name']} | {q['current_status']} → {q['requested']}")
                c1,c2=st.columns(2)
                if c1.button("Approve",type="primary"):act(db.decide,actor,request["id"],True)
                if c2.button("Reject"):act(db.decide,actor,request["id"],False)

def reports(actor):
    st.title("Attendance reports")
    st.caption("Reports use closed sessions only; filters apply to UTC dates. A maximum of 10,000 rows can be exported per query.")
    classes=db.classes(actor)
    selection=st.selectbox("Class filter",[None]+classes,format_func=lambda c:"All allowed classes" if c is None else c["title"])
    with st.expander("Date range"):
        apply_dates=st.checkbox("Filter by date")
        start=st.date_input("From",value=datetime.now(timezone.utc).date()-timedelta(days=30))
        end=st.date_input("To",value=datetime.now(timezone.utc).date())
    try:
        rows=db.report_rows(actor,selection["id"] if selection else None,str(start) if apply_dates else None,str(end) if apply_dates else None)
    except Denied as e:
        st.error(str(e));return
    if rows:
        search=st.text_input("Search subject or student",max_chars=100)
        statuses=st.multiselect("Attendance status",sorted(STATUSES),default=sorted(STATUSES))
        rows=[r for r in rows if r["status"] in statuses and (search.casefold() in r["student"].casefold() or search.casefold() in r["title"].casefold())]
    if rows:
        import math
        pages=max(1,math.ceil(len(rows)/50))
        page=int(st.number_input("Page",min_value=1,max_value=pages,value=1,key="report-page-"+str(pages)))
        st.caption(f"{len(rows)} matching records · Page {page} of {pages}")
        table(rows[(page-1)*50:page*50])
        c1,c2,c3=st.columns(3)
        c1.download_button("CSV",exports.csv_bytes(rows),"attendance.csv",mime="text/csv")
        c2.download_button("Excel",exports.excel_bytes(rows),"attendance.xlsx",mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
        c3.download_button("PDF",exports.pdf_bytes(rows),"attendance.pdf",mime="application/pdf")
        df=pd.DataFrame(rows);dt=pd.to_datetime(df["opened"],utc=True)
        df["day"]=dt.dt.strftime("%Y-%m-%d")
        period=st.selectbox("Trend interval",["Daily","Weekly","Monthly"])
        df["period"]=dt.dt.strftime({"Daily":"%Y-%m-%d","Weekly":"%G-W%V","Monthly":"%Y-%m"}[period])
        st.subheader(period+" attendance trend");st.bar_chart(df.groupby(["period","status"]).size().unstack(fill_value=0))
        import altair as alt
        guide=df.groupby("day").agg(total=("status","size"),attended=("status",lambda x:x.isin(["present","late"]).sum()),eligible=("status",lambda x:(x!="excused").sum())).reset_index()
        guide["attendance"]=guide.apply(lambda r:100*r["attended"]/r["eligible"] if r["eligible"] else 0,axis=1)
        st.subheader("Day-by-day attendance")
        heat=alt.Chart(guide).mark_rect().encode(x=alt.X("day:O",title="Date",axis=alt.Axis(labelAngle=-45)),color=alt.Color("attendance:Q",scale=alt.Scale(scheme="tealblues",domain=[0,100]),title="Attendance %"),tooltip=["day:O","attended:Q","eligible:Q",alt.Tooltip("attendance:Q",format=".1f")]).properties(height=58)
        st.altair_chart(heat,width="stretch")
    else:
        st.info("No matching closed-session records.")
    st.subheader("Low attendance warnings");table(db.low_attendance(actor))

def capture_sample(kind,scope,label):
    """A scoped, explicitly opened capture, with a fresh widget after discard."""
    prefix="capture-"+scope
    if not st.toggle("Open camera" if kind=="face" else "Open microphone",key=prefix+"-open"):
        st.caption("Capture is off. Manual attendance is always available.")
        return None
    rev=st.session_state.get(prefix+"-revision",0)
    st.caption("Allow browser camera access, face forward in even lighting, and keep only one face in frame." if kind=="face" else "Allow microphone access and speak clearly for 2–12 seconds in a quiet place.")
    widget_key=prefix+"-sample-"+str(rev)
    sample=st.camera_input(label,key=widget_key) if kind=="face" else st.audio_input(label,key=widget_key)
    if sample:
        st.caption("Sample captured. Review it before submitting; nothing has been verified yet.")
        st.button("Discard and retry",key=prefix+"-retry",on_click=lambda:st.session_state.__setitem__(prefix+"-revision",rev+1))
    else:
        st.caption("Waiting for a sample. You can turn capture off at any time.")
    return sample

def reset_capture(scope):
    prefix="capture-"+scope
    st.session_state[prefix+"-revision"]=st.session_state.get(prefix+"-revision",0)+1

def save_capture(fn,actor,template,scope):
    fn(actor,template)
    reset_capture(scope)

def project_checkin(actor):
    st.subheader("Check in to an open project session")
    st.caption("Experimental project records only. Use your own enrolled face or voice; no liveness or physical-presence guarantee. Manual alternatives remain available.")
    sessions=db.open_checkins(actor)
    if not sessions:
        st.info("No open session. Ask your project teacher to start one.")
        return
    selected=st.selectbox("Open session",sessions,format_func=lambda r:f"{r['title']} / {r['section']}",key="project-open-session")
    if selected["status"]!="absent":
        st.success("Already recorded: "+selected["status"].title());return
    kind=st.radio("Check-in method",["face","voice"],horizontal=True,key="project-method")
    consent=(db.consent_status if kind=="face" else db.voice_consent_status)(actor)
    if not consent or consent["revoked_at"]:
        st.info("Enroll this method voluntarily under Biometric consent, or use manual attendance.");return
    scope=f"project-checkin-{actor}-{selected['id']}-{kind}"
    if st.checkbox("I am an adult and voluntarily agree to this project-only check-in",key=scope+"-consent"):
        sample=capture_sample(kind,scope,"Capture your own fresh sample")
        if sample and st.button("Check in",type="primary",key=scope+"-submit"):
            try:
                result=db.verify_self(actor,selected["id"],kind,sample.getvalue())
                reset_capture(scope)
                if result=="present":st.session_state["toast"]="Project attendance recorded: Present";st.rerun()
                elif result=="already_recorded":st.rerun()
                else:st.warning("No confident match. No status changed. Retry or ask your project teacher for manual review.")
            except Denied as e:st.warning(str(e))


def consent_screen(actor):
    st.title("Optional biometric enrollment")
    if CLOUD:
        st.info("Biometric capture is disabled in the cloud pilot attendance records until representative consented accuracy and liveness validation are complete. Manual attendance remains available. If your pilot account has access, use Recognition lab for an independent temporary self-test.")
        return
    if DEMO:
        st.info("Real biometric capture is disabled in the synthetic demo.")
        c1,c2=st.columns(2)
        with c1:
            with st.container(border=True):
                st.subheader("Face verification")
                st.write("Opt in, open the camera, capture a clear portrait, then save an encrypted template.")
                st.caption("Demo only · no camera access")
        with c2:
            with st.container(border=True):
                st.subheader("Voice verification")
                st.write("Optional microphone capture with separate consent; teacher confirms attendance manually.")
                st.caption("Demo only · no microphone access")
        st.caption("Manual attendance remains available without either biometric method.")
        return
    st.warning("Project-only voluntary adult biometric check-in, not identity login or a verified institutional attendance system. You may withdraw and delete your enrolled template at any time." if PROJECT else "Local experimental verification only, not face login. No demonstrated liveness or calibrated accuracy. You can decline without losing access to attendance.")
    st.write("Your encrypted template is saved in the isolated project database until you withdraw consent or the project owner closes the experiment. Raw images and audio are processed in memory by the app server, not saved as application files. This prototype is not validated for liveness or accuracy; a successful fresh sample can mark your project-only attendance Present. You may decline and use manual attendance. Withdraw consent to remove your active template; provider backups may retain encrypted copies temporarily." if PROJECT else "Only an encrypted 128-value template is saved. No original image is saved by the app. A teacher checks one rostered student with a fresh in-person photo, then makes the manual decision. Withdraw consent at any time to delete the template.")
    cons=db.consent_status(actor)
    active=bool(cons and not cons["revoked_at"])
    if active:
        st.success("Consent active.")
        if st.button("Withdraw consent and delete template"):act(db.consent,actor,False)
        scope=f"enroll-face-{actor}"
        picture=capture_sample("face",scope,"Enroll your own face")
        if picture and st.button("Save encrypted face template",type="primary"):
            try:
                from attendance.biometrics import extract_face,encrypt
                if PROJECT:act(save_capture,lambda a,b:db.enroll_media(a,"face",b),actor,picture.getvalue(),scope)
                else:act(save_capture,db.store_template,actor,encrypt(extract_face(picture.getvalue())),scope)
            except Denied as e:st.error(str(e))
    else:
        if st.checkbox("I am an adult and consent to face-based project-only automatic check-in" if PROJECT else "I understand the experimental risks and voluntarily consent") and st.button("Grant consent"):
            act(db.consent,actor,True)
    st.divider()
    st.subheader("Optional voice check")
    st.caption("Separate consent; encrypted template only. Experimental WeSpeaker model. Speech similarity does not prove liveness, identity or physical attendance.")
    from attendance import voice
    if not voice.available():
        st.info("Voice recognition is not ready: a compatible safe model checkpoint is required. Manual attendance remains supported.")
        return
    cons=db.voice_consent_status(actor)
    if cons and not cons["revoked_at"]:
        if st.button("Withdraw voice consent and delete template"):act(db.voice_consent,actor,False)
        scope=f"enroll-voice-{actor}"
        audio=capture_sample("voice",scope,"Record your own voice")
        if audio and st.button("Save encrypted voice template"):
            try:
                if PROJECT:act(save_capture,lambda a,b:db.enroll_media(a,"voice",b),actor,audio.getvalue(),scope)
                else:act(save_capture,db.store_voice,actor,voice.encrypt(voice.extract_voice(audio.getvalue())),scope)
            except Denied as e:st.error(str(e))
    elif st.checkbox("I am an adult and separately consent to voice-based project-only automatic check-in" if PROJECT else "I separately consent to experimental voice verification") and st.button("Grant voice consent"):
        act(db.voice_consent,actor,True)

def notifications(actor):
    st.title("Notifications")
    rows=db.notifications(actor)
    if not rows:st.info("You're all caught up.")
    for item in rows:
        with st.container(border=True):
            st.subheader(item["title"])
            st.write(item["message"]);st.caption(item["created"])
            if not item["read_at"] and st.button("Mark as read",key=f"note-{item['id']}"):act(db.read_notification,actor,item["id"])

def institution_screen(actor):
    st.title("Institution settings")
    st.caption("Local institution metadata. Multi-tenant identity isolation must be reviewed before cloud deployment.")
    org=db.organization(actor)
    with st.form("institution"):
        name=st.text_input("Institution name")
        if st.form_submit_button("Add institution"):act(db.institution,actor,name)
    if org["institutions"]:
        inst=st.selectbox("Institution",org["institutions"],format_func=lambda r:r["name"])["id"]
        with st.form("department"):
            name=st.text_input("Department name")
            if st.form_submit_button("Add department"):act(db.department,actor,inst,name)
        with st.form("period"):
            label=st.text_input("Academic year / semester")
            starts=st.date_input("Period starts")
            ends=st.date_input("Period ends")
            if st.form_submit_button("Add academic period"):act(db.period,actor,inst,label,starts,ends)
        with st.form("holiday"):
            day=st.date_input("Holiday date")
            label=st.text_input("Holiday name")
            if st.form_submit_button("Add holiday"):act(db.holiday,actor,inst,day,label)
    if org["departments"] and org["periods"] and db.classes(actor):
        with st.form("assignment"):
            cls=st.selectbox("Class",db.classes(actor),format_func=lambda r:r["title"])["id"]
            dep=st.selectbox("Department",org["departments"],format_func=lambda r:r["institution"]+" / "+r["name"])["id"]
            period=st.selectbox("Academic period",org["periods"],format_func=lambda r:r["institution"]+" / "+r["label"])["id"]
            if st.form_submit_button("Assign class"):act(db.assign_class,actor,cls,dep,period)
    for title,key in (("Institutions","institutions"),("Departments","departments"),("Academic periods","periods"),("Class assignments","assignments"),("Holidays","holidays")):
        st.subheader(title);table(org[key])

def admin(actor,page):
    if page=="Overview":
        st.title("Institution overview")
        st.caption("Project experiment: only voluntary project records are shown." if PROJECT else "Fictional pilot: metrics reflect records in the secure cloud database." if CLOUD else "Local development: metrics reflect records in the isolated database.")
        shortcuts("admin",[("Manage people","Users","Create and manage role-based accounts."),("Institution setup","Institution","Departments, semesters and holidays."),("Attendance reports","Reports","Review attendance records and export data.")])
        users=db.users(actor);classes=db.classes(actor)
        metric_cards([("Students",sum(u["role"]=="student" for u in users),"Registered accounts"),("Teachers",sum(u["role"]=="teacher" for u in users),"Assigned educators"),("Classes",len(classes),"Subjects and sections")])
        summary(actor)
    elif page=="Users":
        st.title("Manage accounts")
        if PROJECT and st.button("Create participant invitation",type="primary"):
            try:
                st.code(db.invite(actor));st.caption("One-use, seven-day invitation. Share it privately with one adult project volunteer; they set their own credentials.")
            except Denied as e:st.error(str(e))
        with st.form("create_user"):
            email=st.text_input("Email")
            name=st.text_input("Display name")
            role=st.selectbox("Role",["student","teacher","admin"])
            password=st.text_input("Initial password",type="password")
            st.caption("At least 12 characters. Share initial credentials privately.")
            if st.form_submit_button("Create account",type="primary"):act(db.user_create,actor,email,name,role,password)
        users=db.users(actor);table(users)
        available=[u for u in users if u["active"] and u["id"]!=actor]
        if available:
            target=st.selectbox("Deactivate account",available,format_func=lambda u:u["email"])
            if st.checkbox("Confirm account deactivation") and st.button("Deactivate selected account"):
                act(db.deactivate,actor,target["id"])
            recovery_target=st.selectbox("Issue recovery code for",available,format_func=lambda u:u["email"])
            if st.button("Generate one-time recovery code"):
                try:
                    token=db.issue_reset(actor,recovery_target["id"])
                    st.warning("Share this one-time code privately with the verified account owner. It expires in 15 minutes.")
                    st.code(token)
                except Denied as e:st.error(str(e))
    elif page=="Reports":
        reports(actor)
    elif page=="Institution":
        institution_screen(actor)
    elif page=="Classes":
        st.title("Classes");table(db.classes(actor))
    elif page=="Audit log":
        st.title("Audit history");table(db.audit(actor))
    else:notifications(actor)

if st.session_state.get("toast"):
    st.toast(st.session_state.pop("toast"))
actor=st.session_state.get("actor")
if actor is not None:
    stamp=time.monotonic()
    if expired(st.session_state.get("started_at"),st.session_state.get("last_seen"),stamp):
        st.session_state.clear()
        st.session_state["toast"]="Session expired. Please sign in again."
        st.rerun()
    st.session_state.last_seen=stamp
if actor is None:
    if PROJECT:st.info("Private project experiment for adult volunteers only. Not for official attendance or grades.")
    if CLOUD:st.markdown('<div class="demo-badge">PORTFOLIO PILOT · Fictional records only · Biometric attendance disabled</div>',unsafe_allow_html=True)
    if DEMO:st.markdown('<div class="demo-badge">DEMO MODE · Fictional records · Biometric capture disabled</div>',unsafe_allow_html=True)
    st.markdown('<div class="snap-hero"><span class="snap-eyebrow">CLASSPULSE · SMART ATTENDANCE</span><h1>Attendance, made effortless.</h1><p>A focused workspace for transparent class attendance, progress and reporting. Start your next class with confidence.</p></div>',unsafe_allow_html=True)
    if DEMO:
        from attendance.demo import role_id
        st.subheader("Explore the synthetic demo")
        cols=st.columns(3)
        for col,role in zip(cols,["admin","teacher","student"]):
            if col.button(role.title()+" demo",type="primary"):
                try:
                    demo_actor=role_id(db,role)
                    start_session(demo_actor,db.epoch(demo_actor))
                    st.rerun()
                except Denied as e:st.error(str(e))
    with db.connect() as c: empty=not c.execute("SELECT 1 FROM users LIMIT 1").fetchone()
    if empty and (CLOUD or PROJECT_HOSTED):
        st.info("Cloud workspace is not initialized. Contact the ClassPulse administrator.")
    elif empty:
        st.info("First-run local setup: create the initial administrator. Do not use real student information in this development environment.")
        with st.form("setup"):
            email=st.text_input("Admin email")
            name=st.text_input("Display name")
            pw=st.text_input("Password (12+ characters)",type="password")
            if st.form_submit_button("Set up local workspace",type="primary"):act(db.bootstrap,email,name,pw)
    else:
        with st.form("signin"):
            email=st.text_input("Email")
            pw=st.text_input("Password",type="password")
            if st.form_submit_button("Sign in",type="primary"):
                try:
                    limiter=auth_limiter()
                    limiter.reserve("login",email)
                    signed=db.login(email,pw)
                    limiter.success("login",email)
                    start_session(signed["id"],signed["epoch"])
                    st.rerun()
                except Denied as e:st.error(str(e))
    if PROJECT and not empty:
        with st.expander("Create a participant account"):
            with st.form("participant-signup"):
                invite=st.text_input("Invitation code",type="password")
                signup_email=st.text_input("Your email")
                signup_name=st.text_input("Your display name")
                signup_password=st.text_input("Choose a password",type="password")
                adult=st.checkbox("I am an adult and understand this is a voluntary project experiment, not official attendance")
                if st.form_submit_button("Create my account"):
                    if not adult:st.warning("Adult participation acknowledgment required.")
                    else:
                        try:
                            auth_limiter().reserve("project-signup",signup_email)
                            act(db.sign_up,invite,signup_email,signup_name,signup_password)
                        except Denied as e:st.error(str(e))

    if not empty and not DEMO:
        with st.expander("Forgot password?"):
            st.caption("Ask an authorized local administrator for a one-time recovery code. No recovery email is sent.")
            with st.form("reset"):
                addr=st.text_input("Account email")
                token=st.text_input("One-time code",type="password")
                newpw=st.text_input("New password",type="password")
                if st.form_submit_button("Reset password"):
                    try:
                        auth_limiter().reserve("recovery",addr)
                        act(db.reset_password,addr,token,newpw)
                    except Denied as e:st.error(str(e))
    st.caption("Private project experiment only: voluntary adult participants, no official attendance or grading. Registration requires an invitation." if PROJECT else "Fictional-data pilot. Credential login and manual attendance are available; biometric capture is disabled." if CLOUD else "Biometric verification is optional and experimental. Credential login and manual attendance are available.")
else:
    try:
        identity=db.account(actor,st.session_state.get("epoch",-1))
        page=workspace_navigation(identity,actor)
        from attendance import lab
        if page!="Recognition lab" and st.session_state.get("lab_started") is not None:
            lab.erase()
        if page=="Recognition lab":
            if lab.allowed(identity["email"],os.environ.get("CLASSPULSE_BIOMETRIC_LAB")=="1",CLOUD,DEMO):
                lab.render(identity,CLOUD)
            else:st.error("Recognition lab is not available for this account.")
            st.stop()
        if page=="Account settings":
            st.title("Account security")
            with st.form("change_pw"):
                old=st.text_input("Current password",type="password")
                new=st.text_input("New password",type="password")
                if st.form_submit_button("Change password"):act(db.change_password,actor,old,new)
            st.stop()
        {"admin":admin,"teacher":teacher,"student":student}[identity["role"]](actor,page)
    except Denied as e:
        st.error(str(e))
        if st.button("Return to sign in"):
            st.session_state.clear();st.rerun()
