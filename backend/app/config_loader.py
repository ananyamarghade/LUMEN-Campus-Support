import json
from pathlib import Path
from typing import Any

import yaml

CONFIG_DIR = Path(__file__).resolve().parent.parent / "config"
_FILE_CACHE: dict[Path, tuple[int, Any]] = {}


def _load_yaml_cached(path: Path) -> Any:
    mtime = path.stat().st_mtime_ns
    cached = _FILE_CACHE.get(path)
    if cached and cached[0] == mtime:
        return cached[1]
    with path.open("r", encoding="utf-8") as fh:
        data = yaml.safe_load(fh)
    _FILE_CACHE[path] = (mtime, data)
    return data


def _load_json_cached(path: Path) -> Any:
    mtime = path.stat().st_mtime_ns
    cached = _FILE_CACHE.get(path)
    if cached and cached[0] == mtime:
        return cached[1]
    with path.open("r", encoding="utf-8") as fh:
        data = json.load(fh)
    _FILE_CACHE[path] = (mtime, data)
    return data


def load_engine_config() -> dict[str, Any]:
    return _load_yaml_cached(CONFIG_DIR / "engine.yaml")


def load_patterns_config() -> dict[str, Any]:
    return _load_yaml_cached(CONFIG_DIR / "patterns.yaml")["patterns"]


def load_questions_config() -> list[dict[str, Any]]:
    return _load_yaml_cached(CONFIG_DIR / "questions.yaml")["questions"]


def load_actions_config() -> list[dict[str, Any]]:
    return _load_yaml_cached(CONFIG_DIR / "actions.yaml")["actions"]


def load_mapping_config(provider: str) -> dict[str, Any]:
    file_map = {
        "campus_lms": "campus_lms.json",
        "canvas_rest": "canvas_rest.json",
        "moodle_ws": "moodle_ws.json",
        "csv_upload": "csv.json",
        "support_desk": "support_desk.json",
    }
    filename = file_map.get(provider)
    if not filename:
        raise ValueError(f"unsupported_provider:{provider}")
    return _load_json_cached(CONFIG_DIR / "mappings" / filename)


def list_all_mappings() -> list[dict[str, Any]]:
    return [
        load_mapping_config(p)
        for p in ("campus_lms", "support_desk", "canvas_rest", "moodle_ws", "csv_upload")
    ]


def load_templates_config() -> dict[str, Any]:
    return _load_yaml_cached(CONFIG_DIR / "templates.yaml")
