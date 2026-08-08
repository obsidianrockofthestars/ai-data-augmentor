"""Shared test setup: make src/ importable the same way augment.py itself does
(`from qa import ...` assumes src/ is the working package root)."""
import os
import sys

SRC_DIR = os.path.join(os.path.dirname(__file__), "..", "src")
sys.path.insert(0, os.path.abspath(SRC_DIR))
