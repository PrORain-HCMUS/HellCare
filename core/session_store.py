"""
core/session_store.py — Lightweight JSON-backed session memory.
In production, replace with Redis or a vector store.
"""
from __future__ import annotations
import json
from pathlib import Path
from datetime import datetime

STORE_PATH = Path(__file__).parent.parent / "data" / "session_store.json"


class SessionStore:
    def __init__(self):
        STORE_PATH.parent.mkdir(parents=True, exist_ok=True)
        self._data: dict = {}
        self._load()

    def _load(self):
        if STORE_PATH.exists():
            try:
                with open(STORE_PATH, encoding="utf-8") as f:
                    self._data = json.load(f)
            except Exception:
                self._data = {}

    def _save(self):
        with open(STORE_PATH, "w", encoding="utf-8") as f:
            json.dump(self._data, f, indent=2, ensure_ascii=False)

    def get_history(self, session_id: str) -> list[dict]:
        return self._data.get(session_id, {}).get("history", [])

    def save_turn(self, session_id: str, user: str, assistant: str):
        if session_id not in self._data:
            self._data[session_id] = {"created": datetime.now().isoformat(), "history": []}
        self._data[session_id]["history"].append({"role": "user", "content": user})
        self._data[session_id]["history"].append({"role": "assistant", "content": assistant[:600]})
        self._data[session_id]["updated"] = datetime.now().isoformat()
        # Keep last 20 messages only
        self._data[session_id]["history"] = self._data[session_id]["history"][-20:]
        self._save()

    def clear_session(self, session_id: str):
        if session_id in self._data:
            del self._data[session_id]
            self._save()

    def list_sessions(self) -> list[dict]:
        return [
            {
                "id": sid,
                "turns": len(v["history"]) // 2,
                "updated": v.get("updated", v.get("created", "")),
            }
            for sid, v in self._data.items()
        ]

    def clear_all(self):
        self._data = {}
        self._save()


store = SessionStore()
