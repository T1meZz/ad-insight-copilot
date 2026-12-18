"""Versioned prompt templates (YAML). Each LLM call records the prompt name and version."""
from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml

PROMPT_DIR = Path(__file__).parent


@dataclass(frozen=True)
class Prompt:
    name: str
    version: str
    system: str
    user: str
    schema: dict[str, Any]
    max_tokens: int

    def render_user(self, **values: str) -> str:
        # str.format with literal {{F#}} kept intact: double braces escape to single in format(),
        # so protect them first.
        protected = self.user.replace("{{", "\x00").replace("}}", "\x01")
        out = protected.format(**values)
        return out.replace("\x00", "{{").replace("\x01", "}}")


@lru_cache
def load_prompt(name: str, version: str = "v1") -> Prompt:
    data = yaml.safe_load((PROMPT_DIR / f"{name}.{version}.yaml").read_text())
    return Prompt(name=data["name"], version=data["version"], system=data["system"].strip(), user=data["user"],
                  schema=data["schema"], max_tokens=int(data.get("max_tokens", 3000)))
