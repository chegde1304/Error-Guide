"""Lets the backend tests import the backend packages (debugger, app, evals,
tools) from src/backend, wherever pytest is started from."""

import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[2] / "src" / "backend"
sys.path.insert(0, str(BACKEND))
