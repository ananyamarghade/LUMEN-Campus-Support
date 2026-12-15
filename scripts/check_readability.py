import re
import sys
from pathlib import Path
from typing import Any

import yaml

ROOT_DIR = Path(__file__).resolve().parent.parent
CONFIG_DIR = ROOT_DIR / "backend" / "config"

TARGET_KEYS = {
    "templates.yaml": None,
    "actions.yaml": {"title_template", "body_template", "why_template"},
    "patterns.yaml": {"summary_template", "label"},
    "wellbeing_patterns.yaml": {"summary_template", "label", "prompt"},
    "vocabulary.yaml": {"body", "description", "question"},
}


def count_syllables(word: str) -> int:
    clean = re.sub(r"[^a-z]", "", word.lower())
    if not clean:
        return 1
    if len(clean) <= 3:
        return 1
    clean = re.sub(r"(?:[^laeiouy]es|ed|[^laeiouy]e)$", "", clean)
    clean = re.sub(r"^y", "", clean)
    vowels = re.findall(r"[aeiouy]{1,2}", clean)
    return max(1, len(vowels))


def normalize_template_text(text: str) -> str:
    return re.sub(r"\{[a-zA-Z0-9_]+\}", "item", text)


def split_sentences(text: str) -> list[str]:
    norm = normalize_template_text(text).strip()
    parts = [s.strip() for s in re.split(r"[.!?]+", norm) if s.strip()]
    return parts


def flesch_kincaid_grade(sentences: list[str]) -> float:
    words: list[str] = []
    for s in sentences:
        words.extend(re.findall(r"[A-Za-z0-9']+", s))
    if not sentences or not words:
        return 0.0
    total_syllables = sum(count_syllables(w) for w in words)
    wps = len(words) / len(sentences)
    spw = total_syllables / len(words)
    return round(0.39 * wps + 11.8 * spw - 15.59, 2)


def _extract_strings(node: Any, allowed_keys: set[str] | None, path: str = "") -> list[tuple[str, str]]:
    out: list[tuple[str, str]] = []
    if isinstance(node, dict):
        for k, v in node.items():
            sub_path = f"{path}.{k}" if path else str(k)
            if isinstance(v, str):
                if allowed_keys is None or str(k) in allowed_keys:
                    out.append((sub_path, v))
            else:
                out.extend(_extract_strings(v, allowed_keys, sub_path))
    elif isinstance(node, list):
        for idx, item in enumerate(node):
            out.extend(_extract_strings(item, allowed_keys, f"{path}[{idx}]"))
    return out


def run_readability_scan() -> list[str]:
    failures: list[str] = []
    all_prose_sentences: list[str] = []
    for filename, allowed in TARGET_KEYS.items():
        fpath = CONFIG_DIR / filename
        if not fpath.exists():
            continue
        data = yaml.safe_load(fpath.read_text(encoding="utf-8"))
        entries = _extract_strings(data, allowed)
        for key_path, raw_text in entries:
            sentences = split_sentences(raw_text)
            if not sentences:
                continue
            word_count = 0
            for sent in sentences:
                words = re.findall(r"[A-Za-z0-9'-]+", sent)
                word_count += len(words)
                if len(words) > 18:
                    failures.append(f"{filename}:{key_path}: sentence has {len(words)} words (>18): {sent}")
            if word_count >= 8:
                all_prose_sentences.extend(sentences)
                fk = flesch_kincaid_grade(sentences)
                if fk > 8.0:
                    failures.append(f"{filename}:{key_path}: Flesch-Kincaid grade {fk} (>8.0): {raw_text}")
    overall_fk = flesch_kincaid_grade(all_prose_sentences)
    if overall_fk > 8.0:
        failures.append(f"Overall template corpus Flesch-Kincaid grade {overall_fk} (>8.0)")
    return failures


def main() -> int:
    failures = run_readability_scan()
    if failures:
        print("Readability check FAILED:", file=sys.stderr)
        for msg in failures:
            print(f"  - {msg}", file=sys.stderr)
        return 1
    print("Readability check passed across student-facing templates (max 18 words/sentence, FK grade <= 8.0).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
