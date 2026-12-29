"""Private opt-in self-test. No database, files, audit entry, identity decision or attendance changes."""
import json
import math
import os
import subprocess
import sys
import threading
import time
from attendance.core import Denied,ROOT
from attendance.auth_session import LoginLimiter

PILOT_ROLES={"student@classpulse.example","teacher@classpulse.example","admin@classpulse.example"}
TTL=600
LIMITS={"face":4*1024*1024,"voice":8*1024*1024}
_GATE=threading.BoundedSemaphore(1)
_LIMITER=LoginLimiter(window=600,per_subject=8,overall=20)

def allowed(email,enabled,cloud,demo):
    return enabled and not demo and (not cloud or email.lower() in PILOT_ROLES)

def compare(kind,a,b):
    if kind=="face":
        from attendance.biometrics import distance,THRESHOLD
        score=distance(a,b)
        return score,score<=THRESHOLD
    if kind=="voice":
        from attendance.voice import similarity,THRESHOLD
        score=similarity(a,b)
        return score,score>=THRESHOLD
    raise Denied("Unknown biometric modality.")

def practice_check_in(possible):
    """A fictional preview only: never writes a real attendance or identity record."""
    if type(possible) is not bool:
        raise Denied("Invalid experimental result.")
    return "Present (practice only)" if possible else "Not recorded (practice only)"


def infer(kind,raw,subject):
    if kind not in LIMITS or not isinstance(raw,bytes) or not 0<len(raw)<=LIMITS[kind]:
        raise Denied("Capture is empty or exceeds the sample size limit.")
    if not _GATE.acquire(blocking=False):raise Denied("Recognition is busy. Retry in a moment.")
    try:
        _LIMITER.reserve("private-lab",subject)
        keys={"PATH","SYSTEMROOT","WINDIR","TEMP","TMP","HOME","USERPROFILE","LANG","LC_ALL","CLASSPULSE_LAB_MODEL_DIR"}
        env={k:v for k,v in os.environ.items() if k in keys}
        env["CLASSPULSE_LAB_FACE_5POINT"]="1"
        env["OMP_NUM_THREADS"]="1"
        env["OPENBLAS_NUM_THREADS"]="1"
        env["PYTHONDONTWRITEBYTECODE"]="1"
        try:
            result=subprocess.run([sys.executable,"-m","attendance.lab_worker",kind],input=raw,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,timeout=40,cwd=ROOT,env=env)
            obj=json.loads(result.stdout)
        except (OSError,ValueError,subprocess.TimeoutExpired):
            raise Denied("Recognition could not finish. Retake a clear sample or try later.") from None
        if result.returncode or "vector" not in obj:
            raise Denied(str(obj.get("error","Sample could not be processed."))[:150])
        values=obj["vector"]
        expected=128 if kind=="face" else 256
        if len(values)!=expected or any(not math.isfinite(float(v)) for v in values):raise Denied("Unexpected model result.")
        return values
    finally:
        _GATE.release()

def erase():
    import streamlit as st
    # Invalidate old widgets on rerun and remove reference vectors/results immediately.
    current=int(st.session_state.get("lab_generation",0))
    for k in list(st.session_state.keys()):
        if k.startswith("lab_"):del st.session_state[k]
    st.session_state["lab_generation"]=current+1

def active():
    import streamlit as st
    started=st.session_state.get("lab_started")
    return started is not None and time.monotonic()-started<TTL

def render(identity,cloud):
    import streamlit as st
    st.title("Face & voice recognition lab")
    st.caption("Private, experimental self-test with an optional fictional check-in preview; never marks real attendance.")
    if not active() and st.session_state.get("lab_started") is not None:
        erase()
        st.info("The temporary test expired. Start a new one.")
    if active():
        @st.fragment(run_every="30s")
        def expiry_guard():
            if not active():
                erase()
                st.rerun(scope="app")
        expiry_guard()
    st.warning("Similarity is not proof of identity or liveness. Do not test another person. No result changes an actual attendance record.")
    if not active():
        st.write("Use only your own face or voice, if you are an adult and voluntarily choose to test.")
        st.write("Your samples are sent to this pilot server's memory for processing, not stored in the database or written to application files." if cloud else "Your samples are processed locally on this laptop; nothing is sent to the cloud.")
        st.caption("Reference embeddings stay temporarily in this session until you clear it, leave the page, sign out or the ten-minute test window expires. The browser controls camera and microphone access.")
        if st.checkbox("I am an adult and consent to this temporary self-test",key="lab_consent") and st.button("Begin private self-test",type="primary"):
            st.session_state["lab_started"]=time.monotonic()
            st.session_state["lab_generation"]=st.session_state.get("lab_generation",0)
            st.rerun()
        return
    if st.button("End test and clear samples",type="secondary"):
        erase();st.rerun()
    kind=st.radio("Recognition method",["face","voice"],format_func=lambda x:"Face recognition" if x=="face" else "Voice recognition",horizontal=True,key="lab_kind")
    if kind=="face":
        st.caption("Take two different live photos of only your own face in good light. Keep one face in frame.")
    else:
        st.caption("Record two different 2–12 second phrases using only your own voice, in a quiet place.")
    refkey="lab_ref_"+kind
    resultkey="lab_result_"+kind
    if resultkey in st.session_state:
        score,possible=st.session_state[resultkey]
        st.info("Possible match (experimental)" if possible else "No confident match (experimental)")
        st.metric("Face distance (lower is closer)" if kind=="face" else "Voice similarity (higher is closer)",f"{score:.3f}")
        st.caption("The threshold is uncalibrated. One self-test is not an accuracy measurement, does not prove attendance, and does not detect replay.")
        with st.container(border=True):
            st.subheader("Automatic check-in preview")
            st.caption("Fictional practice record for this session only. No database, grade or attendance percentage is updated.")
            st.metric("Practice attendance",practice_check_in(possible))
            if not possible:st.info("Manual review or a new capture would be required. No absence is inferred.")
        if st.button("Clear this result and try again",key="lab_retry_"+kind):
            st.session_state.pop(refkey,None)
            st.session_state.pop(resultkey,None)
            st.session_state["lab_generation"]+=1
            st.rerun()
        return
    ref=st.session_state.get(refkey)
    st.subheader("2. Capture a fresh test sample" if ref else "1. Capture the reference sample")
    st.write("Reference ready. Capture a different sample of yourself." if ref else "The first sample creates a temporary reference in this session.")
    gen=st.session_state.get("lab_generation",0)
    stage="test" if ref else "reference"
    if not st.checkbox("Open camera for this own-face sample" if kind=="face" else "Open microphone for this own-voice sample",key=f"lab_open_{kind}_{stage}_{gen}"):
        return
    sample=(st.camera_input("Capture your own face",key=f"lab_media_{kind}_{stage}_{gen}") if kind=="face" else st.audio_input("Record your own voice",key=f"lab_media_{kind}_{stage}_{gen}"))
    if sample is not None and st.button("Compare test sample" if ref else "Use reference sample",type="primary",key=f"lab_submit_{kind}_{stage}_{gen}"):
        try:
            with st.spinner("Processing temporary sample..."):
                values=infer(kind,sample.getvalue(),identity["email"])
                if ref:
                    st.session_state[resultkey]=compare(kind,ref,values)
                    st.session_state.pop(refkey,None)
                else:st.session_state[refkey]=values
            st.session_state["lab_generation"]=gen+1
            st.rerun()
        except Denied as exc:
            st.warning(str(exc))
    if sample is not None and st.button("Discard this capture",key=f"lab_discard_{kind}_{stage}_{gen}"):
        st.session_state["lab_generation"]=gen+1
        st.rerun()
