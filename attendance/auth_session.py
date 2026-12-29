"""Process-local protection for the isolated development app; not distributed auth."""
from collections import deque
import hashlib
from threading import Lock
import time
from attendance.core import Denied

IDLE_SECONDS=30*60
MAX_SECONDS=8*60*60

def expired(started,last_seen,stamp):
    if started is None or last_seen is None:return True
    return stamp<started or stamp<last_seen or stamp-started>=MAX_SECONDS or stamp-last_seen>=IDLE_SECONDS

class LoginLimiter:
    """Bounded shared attempt budget, independent of any one browser session."""
    def __init__(self,clock=time.monotonic,window=60,per_subject=5,overall=120):
        self.clock=clock
        self.window=window
        self.per_subject=per_subject
        self.overall=overall
        self.attempts=deque()
        self.lock=Lock()

    def _subject(self,action,email):
        return hashlib.sha256((action+"|"+str(email).strip().lower()).encode()).digest()

    def reserve(self,action,email):
        key=self._subject(action,email)
        with self.lock:
            stamp=self.clock()
            while self.attempts and stamp-self.attempts[0][0]>=self.window:
                self.attempts.popleft()
            if len(self.attempts)>=self.overall or sum(k==key for _,k in self.attempts)>=self.per_subject:
                raise Denied("Too many attempts. Wait one minute before trying again.")
            self.attempts.append((stamp,key))

    def success(self,action,email):
        # Keep attempts counted in the minute-wide global budget, but release the
        # account-specific budget for a legitimate user (except future attempts).
        key=self._subject(action,email)
        with self.lock:
            self.attempts=deque((t,None if k==key else k) for t,k in self.attempts)
