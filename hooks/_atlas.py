"""Makes the atlas package importable for the hooks, whatever folder a session runs in."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
