"""Test defaults: no real waiting between retry cycles."""
import os

os.environ.setdefault("GEMINI_CYCLE_WAIT", "0")
os.environ.setdefault("GEMINI_COOLDOWN", "300")
