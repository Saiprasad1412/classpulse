"""Optional, supervised one-to-one voice similarity. No replay/liveness guarantee."""
import importlib.util
import io
import json
import math
import os
from pathlib import Path
import wave
import hashlib
from functools import lru_cache

from attendance.biometrics import _key
from attendance.core import Denied, ROOT

VOICE_KEY=ROOT/".local"/"voice-key"
MODEL_PATH=Path(os.getenv("CLASSPULSE_LAB_MODEL_DIR",str(ROOT/".local"/"models")))/"wespeaker_en_voxceleb_resnet34.onnx"
MODEL_SHA256="6928c40c3b5c695352998c261cb6f2250c4e52a991e324c0f63c2e10fe7c31f8"
MODEL_ID="wespeaker-en-voxceleb-resnet34:"+MODEL_SHA256
THRESHOLD=0.8  # conservative experimental hint, not locally calibrated

def available():
    if not all(importlib.util.find_spec(n) is not None for n in ("sherpa_onnx","webrtcvad","numpy","scipy")):
        return False
    try:
        with MODEL_PATH.open("rb") as f:
            return hashlib.file_digest(f,"sha256").hexdigest()==MODEL_SHA256
    except OSError:
        return False

def vector(values):
    if len(values)!=256:raise Denied("Unexpected voice embedding.")
    values=[float(v) for v in values]
    if any(not math.isfinite(v) or abs(v)>1.01 for v in values):raise Denied("Invalid voice template.")
    return values

def encrypt(values,key_path=VOICE_KEY):
    from cryptography.fernet import Fernet
    return Fernet(_key(key_path)).encrypt(json.dumps({"model":MODEL_ID,"embedding":vector(values)}).encode())

def decrypt(data,key_path=VOICE_KEY):
    from cryptography.fernet import Fernet,InvalidToken
    try:
        payload=json.loads(Fernet(_key(key_path,create=False)).decrypt(data))
        if not isinstance(payload,dict) or payload.get("model")!=MODEL_ID:
            raise Denied("Voice template uses a different model. Re-enrollment is required.")
        return vector(payload["embedding"])
    except Denied:raise
    except (InvalidToken,ValueError,TypeError,KeyError):raise Denied("Voice template unavailable.") from None

def similarity(a,b):
    a,b=vector(a),vector(b)
    norm=math.sqrt(sum(v*v for v in a)*sum(v*v for v in b))
    if norm<=1e-9:raise Denied("Empty voice evidence.")
    return max(-1.0,min(1.0,sum(x*y for x,y in zip(a,b))/norm))

@lru_cache(maxsize=1)
def model():
    if not available():raise Denied("Voice model requires a compatible verified safe-format checkpoint.")
    import sherpa_onnx
    config=sherpa_onnx.SpeakerEmbeddingExtractorConfig(
        model=str(MODEL_PATH),num_threads=1,debug=False,provider="cpu")
    if not config.validate():raise Denied("Voice model configuration unavailable.")
    extractor=sherpa_onnx.SpeakerEmbeddingExtractor(config)
    if extractor.dim!=256:raise Denied("Unexpected voice model dimension.")
    return extractor

def extract_voice(raw):
    if not raw or len(raw)>8*1024*1024:raise Denied("Use a short WAV up to 8 MB.")
    try:
        import numpy as np
        import webrtcvad
        from scipy.signal import resample_poly
        with wave.open(io.BytesIO(raw),"rb") as f:
            rate,channels,frames,width=f.getframerate(),f.getnchannels(),f.getnframes(),f.getsampwidth()
            if not 8000<=rate<=48000 or channels not in (1,2) or width!=2 or not 2<=frames/rate<=12:
                raise Denied("Use 2-12 seconds of PCM WAV speech.")
            sample=np.frombuffer(f.readframes(frames),dtype="<i2").astype(np.float32)/32768
            sample=sample.reshape(-1,channels).mean(axis=1)
        if np.sqrt(np.mean(sample**2))<0.01:raise Denied("No clear speech detected.")
        if not available():raise Denied("Voice model requires a compatible verified safe-format checkpoint.")
        if rate!=16000:
            g=math.gcd(rate,16000)
            sample=resample_poly(sample,16000//g,rate//g).astype(np.float32)
        pcm=np.clip(sample*32768,-32768,32767).astype("<i2")
        vad=webrtcvad.Vad(2)
        voiced=[i for i in range(0,len(pcm)-479,480) if vad.is_speech(pcm[i:i+480].tobytes(),16000)]
        if len(voiced)*.03<1:raise Denied("Record at least a second of clear speech.")
        trimmed=np.ascontiguousarray(sample[max(0,voiced[0]-1600):min(len(sample),voiced[-1]+2080)],dtype=np.float32)
        extractor=model()
        stream=extractor.create_stream()
        stream.accept_waveform(sample_rate=16000,waveform=trimmed)
        stream.input_finished()
        if not extractor.is_ready(stream):raise Denied("Record a longer clear phrase.")
        embedding=np.asarray(extractor.compute(stream),dtype=np.float32)
        norm=float(np.linalg.norm(embedding))
        if not math.isfinite(norm) or norm<=1e-9:raise Denied("Voice evidence unavailable.")
        return vector((embedding/norm).tolist())
    except Denied:raise
    except (ValueError,OSError,RuntimeError,ImportError,wave.Error,EOFError) as exc:
        raise Denied("Voice processing unavailable or invalid audio.") from None
