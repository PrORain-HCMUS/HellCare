"""
config.py — Central configuration store.
Persisted to config.json so keys survive restarts.
"""
from __future__ import annotations
import json
import os
from pathlib import Path
from typing import Optional

CONFIG_PATH = Path(__file__).parent / "data" / "config.json"

DEFAULT_CONFIG = {
    "anthropic_api_key": "",
    "openai_api_key": "",
    "serper_api_key": "",
    "active_provider": "anthropic",          # anthropic | openai
    "active_model": "claude-sonnet-4-6",
    "temperature": 0.3,
    "max_tokens": 1024,
    "search_enabled": True,
    "search_results_limit": 5,
    "session_memory_enabled": True,
    "guardrails_enabled": True,
    "debug_mode": False,
    "language": "vi",                        # vi | en
}

PROVIDER_MODELS = {
    "anthropic": [
        "claude-opus-4-6",
        "claude-sonnet-4-6",
        "claude-haiku-4-5-20251001",
    ],
    "openai": [
        "gpt-4o",
        "gpt-4o-mini",
        "gpt-4-turbo",
    ],
}


class Config:
    def __init__(self):
        self._data: dict = {}
        self.load()

    def load(self):
        CONFIG_PATH.parent.mkdir(parents=True, exist_ok=True)
        if CONFIG_PATH.exists():
            try:
                with open(CONFIG_PATH, encoding="utf-8") as f:
                    saved = json.load(f)
                self._data = {**DEFAULT_CONFIG, **saved}
            except Exception:
                self._data = DEFAULT_CONFIG.copy()
        else:
            self._data = DEFAULT_CONFIG.copy()
        # Env override
        for env_key, cfg_key in [
            ("ANTHROPIC_API_KEY", "anthropic_api_key"),
            ("OPENAI_API_KEY", "openai_api_key"),
            ("SERPER_API_KEY", "serper_api_key"),
        ]:
            val = os.getenv(env_key, "")
            if val:
                self._data[cfg_key] = val

    def save(self):
        CONFIG_PATH.parent.mkdir(parents=True, exist_ok=True)
        with open(CONFIG_PATH, "w", encoding="utf-8") as f:
            json.dump(self._data, f, indent=2, ensure_ascii=False)

    def get(self, key: str, default=None):
        return self._data.get(key, default)

    def set(self, key: str, value):
        self._data[key] = value
        self.save()

    def get_active_key(self) -> str:
        provider = self._data.get("active_provider", "anthropic")
        return self._data.get(f"{provider}_api_key", "")

    def is_configured(self) -> bool:
        return bool(self.get_active_key()) and bool(self._data.get("serper_api_key", ""))

    def __getitem__(self, key):
        return self._data[key]

    def __setitem__(self, key, value):
        self.set(key, value)


cfg = Config()
