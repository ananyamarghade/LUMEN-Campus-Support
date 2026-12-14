import json
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml

CONFIG_DIR = Path(__file__).resolve().parent.parent / "config"


@lru_cache(maxsize=1)
def load_engine_config() -> dict[str, Any]:
    with (CONFIG_DIR / "engine.yaml").open("r", encoding="utf-8") as fh:
        return yaml.safe_load(fh)


@lru_cache(maxsize=1)
def load_patterns_config() -> dict[str, Any]:
    with (CONFIG_DIR / "patterns.yaml").open("r", encoding="utf-8") as fh:
        return yaml.safe_load(fh)["patterns"]


@lru_cache(maxsize=1)
def load_questions_config() -> list[dict[str, Any]]:
    with (CONFIG_DIR / "questions.yaml").open("r", encoding="utf-8") as fh:
        return yaml.safe_load(fh)["questions"]


@lru_cache(maxsize=1)
def load_actions_config() -> list[dict[str, Any]]:
    with (CONFIG_DIR / "actions.yaml").open("r", encoding="utf-8") as fh:
        return yaml.safe_load(fh)["actions"]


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
    with (CONFIG_DIR / "mappings" / filename).open("r", encoding="utf-8") as fh:
        return json.load(fh)


def list_all_mappings() -> list[dict[str, Any]]:
    return [
        load_mapping_config(p)
        for p in ("campus_lms", "support_desk", "canvas_rest", "moodle_ws", "csv_upload")
    ]
