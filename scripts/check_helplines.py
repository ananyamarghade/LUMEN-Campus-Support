import sys
from pathlib import Path

import yaml


def main() -> int:
    root = Path(__file__).resolve().parent.parent
    path = root / "backend" / "config" / "helplines.yaml"
    if not path.exists():
        print(f"Missing helplines config: {path}", file=sys.stderr)
        return 1
    with path.open("r", encoding="utf-8") as fh:
        data = yaml.safe_load(fh) or {}
    entries = data.get("helplines")
    if not isinstance(entries, list) or len(entries) == 0:
        print("helplines.yaml must contain at least one helpline entry.", file=sys.stderr)
        return 1
    print(f"Helplines config check passed ({len(entries)} entries).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
