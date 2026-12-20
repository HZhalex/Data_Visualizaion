"""Centralized YAML configuration loader for the processing and validation layers.

All configuration files live under ``configs/*.yaml`` at the repository root so
no processing module hardcodes keywords, paths, roles, cities, or thresholds.
"""

from __future__ import annotations

import functools
from pathlib import Path
from typing import Any

import yaml

REPO_ROOT: Path = Path(__file__).resolve().parents[2]
CONFIGS_DIR: Path = REPO_ROOT / "configs"


@functools.lru_cache(maxsize=16)
def load_yaml_config(filename: str) -> dict[str, Any]:
    """Load and cache one YAML configuration file from ``configs/``.

    Args:
        filename: File name inside ``configs/`` (e.g. ``"taxonomy_skills.yaml"``).

    Returns:
        Parsed dictionary representation of the YAML file.

    Raises:
        FileNotFoundError: If the requested config file does not exist.
        ValueError: If the YAML root is not a mapping.
    """
    path = CONFIGS_DIR / filename
    if not path.exists():
        raise FileNotFoundError(f"Configuration file not found: {path}")
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError(f"Expected YAML mapping in {path}, got {type(data).__name__}")
    return data
