"""Download the YuNet face model (OpenCV Zoo, MIT) used as the local face backstop. Run once."""
import urllib.request
from pathlib import Path

URL = "https://github.com/opencv/opencv_zoo/raw/main/models/face_detection_yunet/face_detection_yunet_2023mar.onnx"
dest = Path(__file__).resolve().parent.parent / "models" / "face_detection_yunet_2023mar.onnx"
dest.parent.mkdir(exist_ok=True)
if dest.exists():
    print("already present:", dest)
else:
    urllib.request.urlretrieve(URL, dest)
    print("saved", dest, dest.stat().st_size, "bytes")
