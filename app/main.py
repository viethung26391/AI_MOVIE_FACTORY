import os, sys, struct
if os.name == "nt" and (sys.version_info[:2] != (3,12) or struct.calcsize("P") != 8):
    raise SystemExit("Requires Python 3.12 x64. Run SETUP_PY312_WINDOWS.bat.")
from .ui import main
if __name__ == "__main__": main()
