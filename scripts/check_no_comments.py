import ast
import io
import os
import re
import sys
import tokenize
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
    ".mypy_cache",
    ".ruff_cache",
}

TEXT_EXTENSIONS = {".py", ".ts", ".tsx", ".js", ".jsx", ".css", ".html", ".yaml", ".yml", ".sql"}
TODO_PATTERN = re.compile(r"\bTODO\b")


def check_python_file(path: Path) -> list[str]:
    errors: list[str] = []
    text = path.read_text(encoding="utf-8")
    try:
        tokens = tokenize.generate_tokens(io.StringIO(text).readline)
        for tok_type, tok_str, start, _, _ in tokens:
            if tok_type == tokenize.COMMENT:
                errors.append(f"{path}:{start[0]}:{start[1] + 1}: python comment found: {tok_str.strip()}")
    except tokenize.TokenError as exc:
        errors.append(f"{path}: tokenize error: {exc}")
        return errors

    try:
        tree = ast.parse(text, filename=str(path))
    except SyntaxError as exc:
        errors.append(f"{path}:{exc.lineno}: syntax error: {exc.msg}")
        return errors

    for node in ast.walk(tree):
        if isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant) and isinstance(node.value.value, str):
            errors.append(f"{path}:{node.lineno}:{node.col_offset + 1}: standalone string or docstring found")

    return errors


def check_c_style_file(path: Path, is_css: bool) -> list[str]:
    errors: list[str] = []
    text = path.read_text(encoding="utf-8")
    n = len(text)
    i = 0
    line = 1
    col = 1
    in_single = False
    in_double = False
    in_template = False
    template_expr_depth = 0
    prev_non_ws = ""

    regex_prev_chars = set("(=,[!&|?:;{}~^+-*%<>")

    while i < n:
        ch = text[i]
        nxt = text[i + 1] if i + 1 < n else ""

        if ch == "\n":
            line += 1
            col = 1
            i += 1
            continue

        if in_single:
            if ch == "\\" and i + 1 < n:
                if text[i + 1] == "\n":
                    line += 1
                    col = 1
                else:
                    col += 2
                i += 2
                continue
            if ch == "'":
                in_single = False
                prev_non_ws = "'"
            i += 1
            col += 1
            continue

        if in_double:
            if ch == "\\" and i + 1 < n:
                if text[i + 1] == "\n":
                    line += 1
                    col = 1
                else:
                    col += 2
                i += 2
                continue
            if ch == '"':
                in_double = False
                prev_non_ws = '"'
            i += 1
            col += 1
            continue

        if in_template and template_expr_depth == 0:
            if ch == "\\" and i + 1 < n:
                if text[i + 1] == "\n":
                    line += 1
                    col = 1
                else:
                    col += 2
                i += 2
                continue
            if ch == "$" and nxt == "{":
                template_expr_depth += 1
                i += 2
                col += 2
                prev_non_ws = "{"
                continue
            if ch == "`":
                in_template = False
                prev_non_ws = "`"
            i += 1
            col += 1
            continue

        if ch == "'":
            in_single = True
            i += 1
            col += 1
            continue
        if ch == '"':
            in_double = True
            i += 1
            col += 1
            continue
        if not is_css and ch == "`":
            in_template = True
            i += 1
            col += 1
            continue

        if in_template and template_expr_depth > 0:
            if ch == "{":
                template_expr_depth += 1
            elif ch == "}":
                template_expr_depth -= 1

        if ch == "/" and nxt == "*":
            errors.append(f"{path}:{line}:{col}: block comment /* found")
            i += 2
            col += 2
            continue

        if not is_css and ch == "/" and nxt == "/":
            errors.append(f"{path}:{line}:{col}: line comment // found")
            i += 2
            col += 2
            continue

        if not is_css and ch == "/" and nxt not in ("/", "*") and (prev_non_ws == "" or prev_non_ws in regex_prev_chars):
            j = i + 1
            in_class = False
            closed = False
            while j < n and text[j] != "\n":
                rc = text[j]
                if rc == "\\" and j + 1 < n and text[j + 1] != "\n":
                    j += 2
                    continue
                if rc == "[":
                    in_class = True
                elif rc == "]" and in_class:
                    in_class = False
                elif rc == "/" and not in_class:
                    closed = True
                    break
                j += 1
            if closed:
                advance = j - i + 1
                i = j + 1
                col += advance
                prev_non_ws = ")"
                continue

        if not ch.isspace():
            prev_non_ws = ch
        i += 1
        col += 1

    return errors


def check_html_file(path: Path) -> list[str]:
    errors: list[str] = []
    text = path.read_text(encoding="utf-8")
    for line_no, line_str in enumerate(text.splitlines(), start=1):
        idx = line_str.find("<!--")
        if idx != -1:
            errors.append(f"{path}:{line_no}:{idx + 1}: html comment <!-- found")
    return errors


def check_yaml_file(path: Path) -> list[str]:
    errors: list[str] = []
    text = path.read_text(encoding="utf-8")
    for line_no, line_str in enumerate(text.splitlines(), start=1):
        in_single = False
        in_double = False
        i = 0
        while i < len(line_str):
            ch = line_str[i]
            if in_single:
                if ch == "'" and i + 1 < len(line_str) and line_str[i + 1] == "'":
                    i += 2
                    continue
                if ch == "'":
                    in_single = False
            elif in_double:
                if ch == "\\" and i + 1 < len(line_str):
                    i += 2
                    continue
                if ch == '"':
                    in_double = False
            else:
                if ch == "'":
                    in_single = True
                elif ch == '"':
                    in_double = True
                elif ch == "#":
                    if i == 0 or line_str[i - 1].isspace():
                        errors.append(f"{path}:{line_no}:{i + 1}: yaml comment # found")
                        break
            i += 1
    return errors


def check_sql_file(path: Path) -> list[str]:
    errors: list[str] = []
    text = path.read_text(encoding="utf-8")
    n = len(text)
    i = 0
    line = 1
    col = 1
    in_single = False
    in_double = False
    while i < n:
        ch = text[i]
        nxt = text[i + 1] if i + 1 < n else ""
        if ch == "\n":
            line += 1
            col = 1
            i += 1
            continue
        if in_single:
            if ch == "'" and nxt == "'":
                i += 2
                col += 2
                continue
            if ch == "'":
                in_single = False
        elif in_double:
            if ch == '"' and nxt == '"':
                i += 2
                col += 2
                continue
            if ch == '"':
                in_double = False
        else:
            if ch == "'":
                in_single = True
            elif ch == '"':
                in_double = True
            elif ch == "-" and nxt == "-":
                errors.append(f"{path}:{line}:{col}: sql comment -- found")
            elif ch == "/" and nxt == "*":
                errors.append(f"{path}:{line}:{col}: sql block comment /* found")
        i += 1
        col += 1
    return errors


def check_todo_marker(path: Path) -> list[str]:
    if path.name == "check_no_comments.py":
        return []
    errors: list[str] = []
    text = path.read_text(encoding="utf-8")
    for line_no, line_str in enumerate(text.splitlines(), start=1):
        match = TODO_PATTERN.search(line_str)
        if match:
            errors.append(f"{path}:{line_no}:{match.start() + 1}: forbidden TODO marker found")
    return errors


def collect_files(root: Path) -> list[Path]:
    found: list[Path] = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS]
        for fname in filenames:
            p = Path(dirpath) / fname
            if p.suffix.lower() in TEXT_EXTENSIONS:
                found.append(p)
    return sorted(found)


def main() -> int:
    root = Path(__file__).resolve().parent.parent
    files = collect_files(root)
    all_errors: list[str] = []

    for path in files:
        ext = path.suffix.lower()
        if ext == ".py":
            all_errors.extend(check_python_file(path))
        elif ext in {".ts", ".tsx", ".js", ".jsx"}:
            all_errors.extend(check_c_style_file(path, is_css=False))
        elif ext == ".css":
            all_errors.extend(check_c_style_file(path, is_css=True))
        elif ext == ".html":
            all_errors.extend(check_html_file(path))
        elif ext in {".yaml", ".yml"}:
            all_errors.extend(check_yaml_file(path))
        elif ext == ".sql":
            all_errors.extend(check_sql_file(path))
        all_errors.extend(check_todo_marker(path))

    if all_errors:
        for err in all_errors:
            print(err, file=sys.stderr)
        print(f"Comment check rejected {len(all_errors)} violation(s).", file=sys.stderr)
        return 1

    print(f"Comment check passed across {len(files)} file(s).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
