"""Starts the command line tool of the Atlas this file belongs to.

Called by path and with `python3 -I`, never with `-m`: `-m` would look for `atlas` and for standard modules in the current folder
first, so any repository could bring its own.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from atlas import cli  # noqa: E402

if __name__ == "__main__":
    sys.exit(cli.main(sys.argv[1:]))
