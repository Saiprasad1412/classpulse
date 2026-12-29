"""Local opt-in face verification; not identity login, liveness or automatic attendance."""
from functools import lru_cache
from io import BytesIO
import json
import hashlib
import math
import os
from pathlib import Path
import warnings
from attendance.core import Denied, ROOT

KEY_PATH=ROOT/".local"/"face-key"
THRESHOLD=0.45  # conservative experimental value; not calibrated for this population

def vector(values):
    if len(values)!=128:raise Denied("Unexpected face embedding.")
    values=[float(v) for v in values]
    if any(not math.isfinite(v) or abs(v)>10 for v in values):raise Denied("Invalid face embedding.")
    return values

def encrypt(values,key_path=KEY_PATH):
    from cryptography.fernet import Fernet
    return Fernet(_key(key_path)).encrypt(json.dumps(vector(values)).encode())

def decrypt(payload,key_path=KEY_PATH):
    from cryptography.fernet import Fernet,InvalidToken
    try:return vector(json.loads(Fernet(_key(key_path,create=False)).decrypt(payload)))
    except (InvalidToken,ValueError,TypeError):raise Denied("Template cannot be read.") from None

def _protect(data, decrypting=False):
    if os.name != "nt":
        return data
    # Current Windows account DPAPI protection, with no UI and no machine-wide flag.
    import ctypes as ct
    from ctypes import wintypes as w
    class Blob(ct.Structure):
        _fields_ = [("size", w.DWORD), ("data", ct.POINTER(ct.c_ubyte))]
    buf=(ct.c_ubyte*len(data)).from_buffer_copy(data)
    source=Blob(len(data),buf); result=Blob()
    crypt=ct.WinDLL("crypt32",use_last_error=True)
    kernel=ct.WinDLL("kernel32",use_last_error=True)
    op=crypt.CryptUnprotectData if decrypting else crypt.CryptProtectData
    op.argtypes=[ct.POINTER(Blob),ct.c_void_p,ct.c_void_p,ct.c_void_p,ct.c_void_p,w.DWORD,ct.POINTER(Blob)]
    op.restype=w.BOOL
    kernel.LocalFree.argtypes=[ct.c_void_p]
    kernel.LocalFree.restype=ct.c_void_p
    if not op(ct.byref(source),None,None,None,None,1,ct.byref(result)):
        raise Denied("Windows could not protect the local biometric key.")
    try:return ct.string_at(result.data,result.size)
    finally:kernel.LocalFree(result.data)

def _key(path,create=True):
    from cryptography.fernet import Fernet
    path=Path(path)
    if path.exists():
        try:return _protect(path.read_bytes(),decrypting=True)
        except OSError:raise Denied("Local encryption key unavailable.") from None
    if not create:raise Denied("Local encryption key unavailable.")
    path.parent.mkdir(parents=True,exist_ok=True)
    raw=Fernet.generate_key()
    protected=_protect(raw)
    try:
        fd=os.open(path,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
    except FileExistsError:
        return _protect(path.read_bytes(),decrypting=True)
    try:
        with os.fdopen(fd,"wb") as f:
            f.write(protected)
        return raw
    except Exception:
        path.unlink(missing_ok=True)
        raise Denied("Could not secure the local encryption key.") from None

def distance(a,b):
    a,b=vector(a),vector(b)
    return math.sqrt(sum((x-y)**2 for x,y in zip(a,b)))

@lru_cache(maxsize=1)
def models():
    import dlib
    from importlib.metadata import distribution
    lab=os.getenv("CLASSPULSE_LAB_FACE_5POINT")=="1"
    model_dir=os.getenv("CLASSPULSE_LAB_MODEL_DIR")
    landmark_name="shape_predictor_5_face_landmarks.dat" if lab else "shape_predictor_68_face_landmarks.dat"
    recognition_name="dlib_face_recognition_resnet_model_v1.dat"
    if lab and model_dir:
        landmark=Path(model_dir)/landmark_name
        recognition=Path(model_dir)/recognition_name
    else:
        package=distribution("face-recognition-models")
        landmark=Path(package.locate_file("face_recognition_models/models/"+landmark_name))
        recognition=Path(package.locate_file("face_recognition_models/models/"+recognition_name))
    if lab:
        hashes=("c4b1e9804792707d3a405c2c16a80a20269e6675021f64a41d30fffafbc41888","55533b28a95800a551ba546ba62fe69625c7e95a7061c338adffead08719da30")
        for file,expected in zip((landmark,recognition),hashes):
            with file.open("rb") as f:
                if hashlib.file_digest(f,"sha256").hexdigest()!=expected:raise Denied("Unverified laboratory face model.")
    return dlib.get_frontal_face_detector(),dlib.shape_predictor(str(landmark)),dlib.face_recognition_model_v1(str(recognition))

def extract_face(raw):
    if not raw or len(raw)>4*1024*1024:raise Denied("Use a JPG/PNG up to 4 MB.")
    try:
        import numpy as np
        from PIL import Image,ImageOps
        with warnings.catch_warnings():
            warnings.simplefilter("error",Image.DecompressionBombWarning)
            with Image.open(BytesIO(raw),formats=["JPEG","PNG"]) as im:
                w,h=im.size
                if w<240 or h<240 or w*h>9_000_000:raise Denied("Use a clear portrait up to 4K resolution.")
                # Downscale large JPEG camera frames before full RGB conversion.
                if w*h>4_000_000:
                    im.draft("RGB",(1400,1400))
                    im.thumbnail((1400,1400))
                im=ImageOps.exif_transpose(im).convert("RGB")
                im.thumbnail((1400,1400))
                arr=np.ascontiguousarray(np.array(im))
        detector,landmarks,encoder=models()
        faces=detector(arr,0)
        if len(faces)!=1:raise Denied("Exactly one clearly visible face is required.")
        face=faces[0]
        if min(face.width(),face.height())<100:raise Denied("Move closer to the camera.")
        shape=landmarks(arr,face)
        return vector(list(encoder.compute_face_descriptor(arr,shape,0)))
    except Denied:raise
    except (ImportError,OSError,ValueError,RuntimeError):raise Denied("Face processing unavailable or invalid image.") from None
