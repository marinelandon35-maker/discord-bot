"""Persistence helpers for the Discord Uber Eats bot."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Dict, List, Optional

from .models import FavoriteOrder, ScheduledOrder


DEFAULT_STORAGE_FILE = Path("data.json")


class OrderStorage:
    """Simple JSON-backed storage for favorites and scheduled orders."""

    def __init__(self, path: Optional[Path] = None) -> None:
        self.path = path or DEFAULT_STORAGE_FILE
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._data: Dict[str, List[Dict]] = {"favorites": [], "scheduled": []}
        self._load()

    # ------------------------------------------------------------------
    # Basic file handling
    # ------------------------------------------------------------------
    def _load(self) -> None:
        if not self.path.exists():
            self._write()
            return
        with self.path.open("r", encoding="utf-8") as handle:
            raw = json.load(handle)
        self._data["favorites"] = list(raw.get("favorites", []))
        self._data["scheduled"] = list(raw.get("scheduled", []))

    def _write(self) -> None:
        with self.path.open("w", encoding="utf-8") as handle:
            json.dump(self._data, handle, indent=2)

    # ------------------------------------------------------------------
    # Favorite order helpers
    # ------------------------------------------------------------------
    def list_favorites(self) -> List[FavoriteOrder]:
        return [FavoriteOrder.from_dict(item) for item in self._data["favorites"]]

    def upsert_favorite(self, favorite: FavoriteOrder) -> None:
        favorites = self._data["favorites"]
        for idx, entry in enumerate(favorites):
            if entry["id"] == favorite.id:
                favorites[idx] = favorite.to_dict()
                self._write()
                return
        favorites.append(favorite.to_dict())
        self._write()

    def delete_favorite(self, favorite_id: str) -> bool:
        favorites = self._data["favorites"]
        initial_len = len(favorites)
        favorites[:] = [entry for entry in favorites if entry["id"] != favorite_id]
        if len(favorites) < initial_len:
            self._write()
            return True
        return False

    def get_favorite(self, favorite_id: str) -> Optional[FavoriteOrder]:
        for entry in self._data["favorites"]:
            if entry["id"] == favorite_id:
                return FavoriteOrder.from_dict(entry)
        return None

    def find_favorite_by_name(self, name: str) -> Optional[FavoriteOrder]:
        lowered = name.strip().lower()
        for entry in self._data["favorites"]:
            if entry["name"].lower() == lowered:
                return FavoriteOrder.from_dict(entry)
        return None

    # ------------------------------------------------------------------
    # Scheduled order helpers
    # ------------------------------------------------------------------
    def list_scheduled(self) -> List[ScheduledOrder]:
        return [ScheduledOrder.from_dict(item) for item in self._data["scheduled"]]

    def add_scheduled(self, scheduled: ScheduledOrder) -> None:
        self._data["scheduled"].append(scheduled.to_dict())
        self._write()

    def remove_scheduled(self, scheduled_id: str) -> bool:
        scheduled = self._data["scheduled"]
        initial_len = len(scheduled)
        scheduled[:] = [item for item in scheduled if item["id"] != scheduled_id]
        if len(scheduled) < initial_len:
            self._write()
            return True
        return False

    def get_scheduled(self, scheduled_id: str) -> Optional[ScheduledOrder]:
        for entry in self._data["scheduled"]:
            if entry["id"] == scheduled_id:
                return ScheduledOrder.from_dict(entry)
        return None

    def update_scheduled(self, scheduled: ScheduledOrder) -> None:
        scheduled_jobs = self._data["scheduled"]
        for idx, entry in enumerate(scheduled_jobs):
            if entry["id"] == scheduled.id:
                scheduled_jobs[idx] = scheduled.to_dict()
                self._write()
                return

    # ------------------------------------------------------------------
    # Utility helpers
    # ------------------------------------------------------------------
    def clear(self) -> None:
        self._data = {"favorites": [], "scheduled": []}
        self._write()
