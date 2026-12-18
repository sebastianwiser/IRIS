"""Fridge backend, including access to the shared IRIS workflow."""
import sys
from pathlib import Path

# Keep the existing command working when started from inside fridge_poc.
_repository = str(Path(__file__).resolve().parents[2])
if _repository not in sys.path:
    sys.path.insert(0, _repository)
