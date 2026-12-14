from pathlib import Path
from typing import Any

import yaml

CONFIG_DIR = Path(__file__).resolve().parent.parent.parent / "config"
_WB_FILE_CACHE: dict[Path, tuple[int, Any]] = {}


def _load_wb_yaml(path: Path) -> Any:
    mtime = path.stat().st_mtime_ns
    cached = _WB_FILE_CACHE.get(path)
    if cached and cached[0] == mtime:
        return cached[1]
    with path.open("r", encoding="utf-8") as fh:
        data = yaml.safe_load(fh)
    _WB_FILE_CACHE[path] = (mtime, data)
    return data


def load_wellbeing_engine_config() -> dict[str, Any]:
    return _load_wb_yaml(CONFIG_DIR / "wellbeing_engine.yaml")


def load_wellbeing_patterns_config() -> dict[str, Any]:
    return _load_wb_yaml(CONFIG_DIR / "wellbeing_patterns.yaml")


def load_helplines_config(path: Path | None = None) -> dict[str, Any]:
    target = path or (CONFIG_DIR / "helplines.yaml")
    if not target.exists():
        raise ValueError(f"helplines_config_missing:{target}")
    data = _load_wb_yaml(target)
    if not isinstance(data, dict) or not isinstance(data.get("helplines"), list) or len(data["helplines"]) == 0:
        raise ValueError("helplines_config_empty")
    return data


def load_desks_config() -> list[dict[str, Any]]:
    desks_path = CONFIG_DIR / "desks.yaml"
    if desks_path.exists():
        return _load_wb_yaml(desks_path)["desks"]
    return _load_wb_yaml(CONFIG_DIR / "campus_directory.yaml")["desks"]


def load_campus_directory_config() -> list[dict[str, Any]]:
    return load_desks_config()


def load_vocabulary_config() -> dict[str, Any]:
    return _load_wb_yaml(CONFIG_DIR / "vocabulary.yaml")


def load_templates_config() -> dict[str, Any]:
    return _load_wb_yaml(CONFIG_DIR / "templates.yaml")


def load_policy_matrix_config() -> dict[str, Any]:
    return _load_wb_yaml(CONFIG_DIR / "policy_matrix.yaml")
