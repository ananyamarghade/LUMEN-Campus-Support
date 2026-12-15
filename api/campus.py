import os
import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

os.environ.setdefault("COOKIE_SECURE", "true" if os.environ.get("VERCEL") else "false")

from apps.campus_lms.app import app as _campus_app

app = _campus_app
