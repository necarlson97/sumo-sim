"""Every test runs under the pinned $SUMO_* switches (tests/golden_switches.json), set before
`sumo` is imported: golden.py does it on import."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import golden  # noqa: E402,F401  (pins the environment first)
