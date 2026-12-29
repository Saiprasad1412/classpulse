"""Fetch only the three official, checksum-pinned model assets at image-build time."""
import bz2
import hashlib
import os
from pathlib import Path
from urllib.request import urlopen,Request

TARGET=Path(os.environ.get("CLASSPULSE_LAB_MODEL_DIR","/opt/classpulse-models"))
MODELS=[
 ("shape_predictor_5_face_landmarks.dat","https://raw.githubusercontent.com/davisking/dlib-models/master/shape_predictor_5_face_landmarks.dat.bz2","c4b1e9804792707d3a405c2c16a80a20269e6675021f64a41d30fffafbc41888",9150489,True),
 ("dlib_face_recognition_resnet_model_v1.dat","https://raw.githubusercontent.com/davisking/dlib-models/master/dlib_face_recognition_resnet_model_v1.dat.bz2","55533b28a95800a551ba546ba62fe69625c7e95a7061c338adffead08719da30",22466066,True),
 ("wespeaker_en_voxceleb_resnet34.onnx","https://github.com/k2-fsa/sherpa-onnx/releases/download/speaker-recongition-models/wespeaker_en_voxceleb_resnet34.onnx","6928c40c3b5c695352998c261cb6f2250c4e52a991e324c0f63c2e10fe7c31f8",26534404,False),
]

def fetch():
    TARGET.mkdir(parents=True,exist_ok=True)
    for name,url,expected,size,compressed in MODELS:
        dest=TARGET/name
        if dest.exists():
            if dest.stat().st_size==size and hashlib.sha256(dest.read_bytes()).hexdigest()==expected:continue
            raise RuntimeError("Unexpected existing model file; refusing overwrite.")
        with urlopen(Request(url,headers={"User-Agent":"ClassPulse-model-setup"}),timeout=90) as response:
            data=response.read(40*1024*1024+1)
        if len(data)>40*1024*1024:raise RuntimeError("Model download exceeds bound.")
        if compressed:
            dec=bz2.BZ2Decompressor()
            data=dec.decompress(data,max_length=size+1)
            if not dec.eof or dec.unused_data:raise RuntimeError("Invalid compressed model size.")
        if len(data)!=size or hashlib.sha256(data).hexdigest()!=expected:
            raise RuntimeError("Model checksum mismatch: "+name)
        dest.write_bytes(data)
        print("Verified model:",name)
if __name__=="__main__":fetch()
