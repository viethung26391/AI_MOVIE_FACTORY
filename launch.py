import os, sys, struct
if os.name == "nt" and (sys.version_info[:2] != (3,12) or struct.calcsize("P") != 8):
    raise SystemExit("Requires Python 3.12 x64. Run SETUP_PY312_WINDOWS.bat.")
if __name__ == "__main__":
    from pathlib import Path
    from app.workspace_paths import configure_launch
    configure_launch(Path(__file__).resolve().parent)
from app.ui import main
if __name__ == "__main__":
    import multiprocessing
    multiprocessing.freeze_support()
    main()
