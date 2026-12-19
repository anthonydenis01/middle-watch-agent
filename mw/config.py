"""Load the YAML config files once. Thresholds live in config/, never in code."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parent.parent
CONFIG_DIR = Path(os.environ.get("MW_CONFIG_DIR", ROOT / "config"))
DATA_DIR = Path(os.environ.get("MW_DATA_DIR", ROOT / "data"))


def _load(name: str) -> dict[str, Any]:
    with open(CONFIG_DIR / name, encoding="utf-8") as f:
        return yaml.safe_load(f) or {}


@dataclass(frozen=True)
class Config:
    ports: dict[str, Any]
    thresholds: dict[str, Any]
    model: dict[str, Any]
    sources: dict[str, Any]
    extra: dict[str, Any] = field(default_factory=dict)

    def t(self, dotted: str, default: Any = None) -> Any:
        """Threshold lookup: cfg.t("anchor_queue.min_hours")."""
        node: Any = self.thresholds
        for part in dotted.split("."):
            if not isinstance(node, dict) or part not in node:
                return default
            node = node[part]
        return node

    @property
    def model_enabled(self) -> bool:
        env = os.environ.get("MW_MODEL_ENABLED")
        if env is not None:
            return env.strip().lower() in {"1", "true", "yes", "on"}
        return bool(self.model.get("enabled", False))


@lru_cache(maxsize=1)
def load_config() -> Config:
    return Config(
        ports=_load("ports.yml")["ports"],
        thresholds=_load("thresholds.yml"),
        model=_load("model.yml"),
        sources=_load("sources.yml"),
    )
