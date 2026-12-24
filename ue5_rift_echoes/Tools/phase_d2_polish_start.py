"""Load the explicitly enabled GUI audit observer."""
import os
import runpy
from pathlib import Path
if os.environ.get("AEGISFORGE_PIE_AUDIT") != "1":
    raise RuntimeError("Audit mode must be explicitly enabled")
runpy.run_path(str(Path(__file__).with_name("phase_d2_gui_audit.py")))
