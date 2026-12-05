"""Download the local models (OpenCV Zoo). Run once; the Dockerfile runs it too.

- YuNet face detector (MIT): local face backstop for the single-photo check.
- PP-OCRv3 text detector (Apache 2.0, from PaddleOCR via OpenCV Zoo): lets redaction start by
  hiding only the text inside a flagged region before falling back to pixelating all of it.
"""
import urllib.request
from pathlib import Path

ZOO = "https://media.githubusercontent.com/media/opencv/opencv_zoo/main/models"
MODELS = {
    "face_detection_yunet_2023mar.onnx": f"{ZOO}/face_detection_yunet/face_detection_yunet_2023mar.onnx",
    "text_detection_en_ppocrv3_2023may.onnx": f"{ZOO}/text_detection_ppocr/text_detection_en_ppocrv3_2023may.onnx",
}
dest_dir = Path(__file__).resolve().parent.parent / "models"
dest_dir.mkdir(exist_ok=True)
for name, url in MODELS.items():
    dest = dest_dir / name
    if dest.exists() and dest.stat().st_size > 100_000:
        print("already present:", dest)
        continue
    urllib.request.urlretrieve(url, dest)
    print("saved", dest, dest.stat().st_size, "bytes")
