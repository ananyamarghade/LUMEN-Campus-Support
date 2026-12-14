import os
import re
import sys
from pathlib import Path

SKIP_DIRS = {
    ".git",
    "node_modules",
    "dist",
    "build",
    "__pycache__",
    ".pytest_cache",
    ".venv",
    "venv",
}

FORBIDDEN_PHRASES = [
    r"\blorem\s+ipsum\b",
    r"\bjohn\s+doe\b",
    r"\bjane\s+doe\b",
    r"\bsynthetic\b",
    r"\bmock\b",
    r"\bfake\b",
    r"\bprototype\b",
    r"\bai-powered\b",
    r"\bai\s+powered\b",
    r"\bat\s+risk\b",
    r"\bfail\b",
    r"\bfailing\b",
    r"\bdepress\w*\b",
    r"\banxiety\b",
    r"\bdisorder\w*\b",
    r"\bdiagnos\w*\b",
    r"\bunstable\b",
    r"\brisk\s+score\b",
    r"\bmental\s+illness\b",
    r"\bpatient\w*\b",
    r"\bsymptom\w*\b",
]

FORBIDDEN_REGEX = re.compile("|".join(FORBIDDEN_PHRASES), re.IGNORECASE)


def contains_emoji(text: str) -> list[tuple[int, str]]:
    found: list[tuple[int, str]] = []
    for line_no, line in enumerate(text.splitlines(), start=1):
        for ch in line:
            cp = ord(ch)
            if (
                0x1F300 <= cp <= 0x1FAFF
                or 0x2600 <= cp <= 0x27BF
                or cp in (0xFE0F, 0x200D)
            ):
                found.append((line_no, ch))
                break
    return found


def collect_target_files(root: Path) -> list[Path]:
    targets: list[Path] = []
    frontend_src = root / "frontend" / "src"
    if frontend_src.exists():
        for dirpath, dirnames, filenames in os.walk(frontend_src):
            dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS]
            for fname in filenames:
                p = Path(dirpath) / fname
                if p.suffix.lower() in {".ts", ".tsx", ".js", ".jsx", ".css", ".html"}:
                    targets.append(p)

    frontend_html = root / "frontend" / "index.html"
    if frontend_html.exists():
        targets.append(frontend_html)

    for folder_name in ("apps", "backend"):
        base = root / folder_name
        if not base.exists():
            continue
        for dirpath, dirnames, filenames in os.walk(base):
            dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS]
            for fname in filenames:
                p = Path(dirpath) / fname
                is_template = "templates" in p.parts or p.suffix.lower() == ".html"
                is_config_yaml = folder_name == "backend" and "config" in p.parts and p.suffix.lower() in {".yaml", ".yml"}
                is_payload_py = (
                    folder_name == "backend"
                    and "app" in p.parts
                    and p.suffix.lower() == ".py"
                    and ("wellbeing" in p.parts or p.name in {"serializers.py", "detector.py", "recommendations.py", "runway.py", "capsule.py"})
                )
                if (is_template and p.suffix.lower() in {".html", ".jinja", ".jinja2", ".txt"}) or is_config_yaml or is_payload_py:
                    targets.append(p)

    return sorted(set(targets))


def main() -> int:
    root = Path(__file__).resolve().parent.parent
    files = collect_target_files(root)
    violations: list[str] = []

    for path in files:
        text = path.read_text(encoding="utf-8")
        for line_no, line in enumerate(text.splitlines(), start=1):
            match = FORBIDDEN_REGEX.search(line)
            if match:
                violations.append(f"{path}:{line_no}: forbidden UI string '{match.group(0)}'")
        for line_no, ch in contains_emoji(text):
            violations.append(f"{path}:{line_no}: forbidden emoji character U+{ord(ch):04X}")

    if violations:
        for v in violations:
            print(v, file=sys.stderr)
        print(f"UI string check rejected {len(violations)} violation(s).", file=sys.stderr)
        return 1

    print(f"UI string check passed across {len(files)} file(s).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
