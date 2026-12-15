import ast
import os
import re
import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent

PERSONA_REGEX = re.compile(
    r"\b(Aanya|Rohan|Meera|Priya|Karan|Divya|Sneha|Arjun|Rahul|Sharma|Verma|Nair|Menon|Shah|Pillai|Khanna|Anjali|Kavita|Sunita|Deepak)\b"
)
DATE_REGEX = re.compile(r"\b202[4-9]-\d{2}-\d{2}\b")
FIXTURE_IMPORT_REGEX = re.compile(r"""import\s+.*?(fixture|sample_data|demo_data|mock_data)""", re.IGNORECASE)
JARGON_REGEX = re.compile(r"\b(baseline|cusum|z-score|z_score|sigma)\b", re.IGNORECASE)

LAYOUT_NUMBER_ALLOWLIST = {
    0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 18, 20, 24, 25, 28,
    30, 32, 36, 38, 40, 42, 44, 46, 48, 50, 60, 64, 72, 75, 80, 90, 96, 100, 110, 120, 128,
    140, 145, 150, 160, 180, 200, 210, 220, 240, 260, 280, 300, 320, 360, 390, 400,
    480, 500, 600, 720, 768, 800, 1000, 1280, 5000,
}

FLOAT_ALLOWLIST = {0.0, 0.1, 0.18, 0.2, 0.25, 0.3, 0.5, 0.75, 0.8, 0.9, 1.0, 1.5, 2.0, 3.0, 4.0, 5.0}

EXEMPT_BACKEND_FILES = {
    "seed.py",
    "seed_data.py",
    "signals.py",
}


def scan_frontend_file(path: Path) -> list[str]:
    violations: list[str] = []
    text = path.read_text(encoding="utf-8")
    for line_no, line in enumerate(text.splitlines(), start=1):
        stripped = line.strip()
        if FIXTURE_IMPORT_REGEX.search(line):
            violations.append(f"{path}:{line_no}: fixture import is not allowed in frontend")
        if PERSONA_REGEX.search(line):
            violations.append(f"{path}:{line_no}: persona name literal '{PERSONA_REGEX.search(line).group(0)}'")
        if DATE_REGEX.search(line):
            violations.append(f"{path}:{line_no}: literal date '{DATE_REGEX.search(line).group(0)}'")
        if ">" in line and "<" in line and JARGON_REGEX.search(line):
            m = JARGON_REGEX.search(line)
            violations.append(f"{path}:{line_no}: internal metric term '{m.group(0)}' in student UI text")

        if stripped.startswith("className=") or "strokeDasharray" in line or "viewBox=" in line:
            continue

        cleaned = re.sub(r"#[0-9A-Fa-f]{3,8}", "", line)
        cleaned = re.sub(r"className=\"[^\"]*\"", "", cleaned)
        cleaned = re.sub(r"className=\{`[^`]*`\}", "", cleaned)
        cleaned = re.sub(r"\b(?:w|h|p|px|py|pt|pb|pl|pr|m|mx|my|mt|mb|ml|mr|gap|opacity|text|border|space-y|max-w|top|bottom|left|right)-\d+(?:\.\d+)?", "", cleaned)
        cleaned = re.sub(r"\"/v\d+[^\"]*\"", "", cleaned)
        cleaned = re.sub(r"\b[a-zA-Z_]\w*\d+\b", "", cleaned)

        for num_m in re.finditer(r"(?<![A-Za-z0-9_.])(\d+(?:\.\d+)?)(?![A-Za-z0-9_])", cleaned):
            raw_num = num_m.group(1)
            val = float(raw_num) if "." in raw_num else int(raw_num)
            if isinstance(val, int) and val not in LAYOUT_NUMBER_ALLOWLIST:
                violations.append(f"{path}:{line_no}: non-allowlisted numeric literal '{raw_num}'")
            elif isinstance(val, float) and val not in FLOAT_ALLOWLIST:
                violations.append(f"{path}:{line_no}: non-allowlisted numeric literal '{raw_num}'")

        for str_m in re.finditer(r'(["\'])([^"\']{110,})\1', line):
            literal = str_m.group(2)
            if " " in literal and not literal.startswith("http") and "M" not in literal[:3]:
                if "w-" not in literal and "px-" not in literal and "bg-" not in literal:
                    violations.append(f"{path}:{line_no}: long sentence literal ({len(literal)} chars) belong in config/templates")

    return violations


def scan_backend_file(path: Path) -> list[str]:
    violations: list[str] = []
    if path.name in EXEMPT_BACKEND_FILES:
        return violations
    text = path.read_text(encoding="utf-8")
    for line_no, line in enumerate(text.splitlines(), start=1):
        if PERSONA_REGEX.search(line):
            violations.append(f"{path}:{line_no}: persona name literal '{PERSONA_REGEX.search(line).group(0)}'")
        if DATE_REGEX.search(line):
            violations.append(f"{path}:{line_no}: literal date '{DATE_REGEX.search(line).group(0)}'")
    try:
        tree = ast.parse(text, filename=str(path))
    except SyntaxError:
        return violations
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            val = node.value
            if len(val) >= 140 and val.count(" ") >= 14 and ("CREATE TABLE" not in val.upper()) and ("SELECT " not in val.upper()) and ("INSERT " not in val.upper()):
                if not val.strip().startswith("http"):
                    violations.append(f"{path}:{node.lineno}: long string literal ({len(val)} chars) should live in config/templates")
    return violations


def main() -> int:
    violations: list[str] = []
    fe_src = ROOT_DIR / "frontend" / "src"
    if fe_src.exists():
        for p in sorted(fe_src.rglob("*.ts*")):
            if p.name in {"api.generated.ts", "types.ts"}:
                continue
            violations.extend(scan_frontend_file(p))

    for sub in (ROOT_DIR / "backend" / "app", ROOT_DIR / "apps" / "campus_lms"):
        if not sub.exists():
            continue
        for dirpath, dirnames, filenames in os.walk(sub):
            dirnames[:] = [d for d in dirnames if d != "__pycache__"]
            for fname in filenames:
                if fname.endswith(".py"):
                    violations.extend(scan_backend_file(Path(dirpath) / fname))

    if violations:
        for v in violations:
            print(v, file=sys.stderr)
        print(f"Hardcoding check FAILED with {len(violations)} violation(s).", file=sys.stderr)
        return 1

    print("Hardcoding check passed across frontend and backend sources.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
