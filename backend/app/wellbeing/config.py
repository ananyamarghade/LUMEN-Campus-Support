from pathlib import Path
from typing import Any

import yaml

CONFIG_DIR = Path(__file__).resolve().parent.parent.parent / "config"


def load_wellbeing_engine_config() -> dict[str, Any]:
    with (CONFIG_DIR / "wellbeing_engine.yaml").open("r", encoding="utf-8") as fh:
        return yaml.safe_load(fh)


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


def load_desks_config() -> list[dict[str, Any]]:
    desks_path = CONFIG_DIR / "desks.yaml"
    if desks_path.exists():
        with desks_path.open("r", encoding="utf-8") as fh:
            return yaml.safe_load(fh)["desks"]
    with (CONFIG_DIR / "campus_directory.yaml").open("r", encoding="utf-8") as fh:
        return yaml.safe_load(fh)["desks"]


def load_campus_directory_config() -> list[dict[str, Any]]:
    return load_desks_config()


def load_vocabulary_config() -> dict[str, Any]:
    with (CONFIG_DIR / "vocabulary.yaml").open("r", encoding="utf-8") as fh:
        return yaml.safe_load(fh)


def load_templates_config() -> dict[str, Any]:
    with (CONFIG_DIR / "templates.yaml").open("r", encoding="utf-8") as fh:
        return yaml.safe_load(fh)


def load_policy_matrix_config() -> dict[str, Any]:
    with (CONFIG_DIR / "policy_matrix.yaml").open("r", encoding="utf-8") as fh:
        return yaml.safe_load(fh)
