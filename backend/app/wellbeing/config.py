from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml

CONFIG_DIR = Path(__file__).resolve().parent.parent.parent / "config"


@lru_cache(maxsize=1)
def load_wellbeing_engine_config() -> dict[str, Any]:
    with (CONFIG_DIR / "wellbeing_engine.yaml").open("r", encoding="utf-8") as fh:
        return yaml.safe_load(fh)


@lru_cache(maxsize=1)
def load_wellbeing_patterns_config() -> dict[str, Any]:
    with (CONFIG_DIR / "wellbeing_patterns.yaml").open("r", encoding="utf-8") as fh:
        return yaml.safe_load(fh)


def load_helplines_config(path: Path | None = None) -> dict[str, Any]:
    target = path or (CONFIG_DIR / "helplines.yaml")
    if not target.exists():
        raise ValueError(f"helplines_config_missing:{target}")
    with target.open("r", encoding="utf-8") as fh:
        data = yaml.safe_load(fh)
    if not isinstance(data, dict) or not isinstance(data.get("helplines"), list) or len(data["helplines"]) == 0:
        raise ValueError("helplines_config_empty")
    return data


@lru_cache(maxsize=1)
def load_campus_directory_config() -> list[dict[str, Any]]:
    with (CONFIG_DIR / "campus_directory.yaml").open("r", encoding="utf-8") as fh:
        return yaml.safe_load(fh)["desks"]


@lru_cache(maxsize=1)
def load_policy_matrix_config() -> dict[str, Any]:
    with (CONFIG_DIR / "policy_matrix.yaml").open("r", encoding="utf-8") as fh:
        return yaml.safe_load(fh)
