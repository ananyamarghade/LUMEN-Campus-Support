import os
import signal
import subprocess
import sys
import time
from pathlib import Path


def main() -> int:
    root = Path(__file__).resolve().parent.parent
    data_dir = root / "data"
    if not (data_dir / "lumen.db").exists() or not (data_dir / "wellbeing.db").exists():
        subprocess.run([sys.executable, "scripts/seed_lumen.py"], cwd=str(root), check=True)
    npm_cmd = "npm.cmd" if os.name == "nt" else "npm"
    procs = [
        subprocess.Popen(
            [sys.executable, "-m", "uvicorn", "apps.campus_lms.app:app", "--host", "127.0.0.1", "--port", "8002"],
            cwd=str(root),
        ),
        subprocess.Popen(
            [sys.executable, "-m", "uvicorn", "backend.app.main:app", "--host", "127.0.0.1", "--port", "8000"],
            cwd=str(root),
        ),
        subprocess.Popen(
            [npm_cmd, "--prefix", "frontend", "run", "dev"],
            cwd=str(root),
        ),
    ]

    def shutdown(_signum=None, _frame=None) -> None:
        for p in procs:
            if p.poll() is None:
                p.terminate()
        for p in procs:
            try:
                p.wait(timeout=5)
            except subprocess.TimeoutExpired:
                p.kill()

    signal.signal(signal.SIGINT, shutdown)
    signal.signal(signal.SIGTERM, shutdown)

    try:
        while True:
            for p in procs:
                code = p.poll()
                if code is not None:
                    shutdown()
                    return code
            time.sleep(0.5)
    except KeyboardInterrupt:
        shutdown()
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
