"""Test defaults: no real waiting between retry cycles."""
import os

os.environ.setdefault("GEMINI_CYCLE_WAIT", "0")
os.environ.setdefault("GEMINI_COOLDOWN", "300")
# tests never depend on which local models happen to be downloaded
os.environ.setdefault("TEXT_MODEL", "/nonexistent/text_model.onnx")
os.environ.setdefault("YUNET_MODEL", "/nonexistent/yunet.onnx")
