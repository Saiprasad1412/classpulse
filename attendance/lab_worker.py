"""Isolated inference worker. Inputs/outputs only through memory pipes."""
import json
import sys
from attendance.core import Denied

def run(kind):
    limit=4*1024*1024 if kind=="face" else 8*1024*1024
    raw=sys.stdin.buffer.read(limit+1)
    if not raw or len(raw)>limit:raise Denied("Capture exceeds the permitted sample size.")
    if kind=="face":
        from attendance.biometrics import extract_face
        return extract_face(raw)
    if kind=="voice":
        from attendance.voice import extract_voice
        return extract_voice(raw)
    raise Denied("Unrecognized sample type.")

if __name__=="__main__":
    try:
        print(json.dumps({"vector":run(sys.argv[1])}))
    except Denied as exc:
        print(json.dumps({"error":str(exc)}))
        sys.exit(2)
    except Exception:
        print(json.dumps({"error":"Model unavailable or sample could not be processed."}))
        sys.exit(2)
