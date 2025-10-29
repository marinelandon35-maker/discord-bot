"""Data models for favorite and scheduled Uber Eats orders."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional
import uuid


ISO_FORMAT = "%Y-%m-%dT%H:%M:%S%z"


def generate_uuid() -> str:
    """Return a new UUID4 string."""
    return str(uuid.uuid4())


@dataclass(slots=True)
class FavoriteOrder:
    """Represents a reusable Uber Eats order template."""

    id: str
    name: str
    restaurant: str
    items: List[str]
    notes: Optional[str] = None
    group_order_url: Optional[str] = None
    delivery_address: Optional[str] = None
    automation_payload: Dict[str, Any] = field(default_factory=dict)

    @classmethod
    def create(
        cls,
        name: str,
        restaurant: str,
        items: List[str],
        notes: Optional[str] = None,
        group_order_url: Optional[str] = None,
        delivery_address: Optional[str] = None,
        automation_payload: Optional[Dict[str, Any]] = None,
    ) -> "FavoriteOrder":
        return cls(
            id=generate_uuid(),
            name=name,
            restaurant=restaurant,
            items=items,
            notes=notes,
            group_order_url=group_order_url,
            delivery_address=delivery_address,
            automation_payload=automation_payload or {},
        )

    def to_dict(self) -> Dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "restaurant": self.restaurant,
            "items": self.items,
            "notes": self.notes,
            "group_order_url": self.group_order_url,
            "delivery_address": self.delivery_address,
            "automation_payload": self.automation_payload,
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "FavoriteOrder":
        return cls(
            id=data["id"],
            name=data["name"],
            restaurant=data.get("restaurant", ""),
            items=list(data.get("items", [])),
            notes=data.get("notes"),
            group_order_url=data.get("group_order_url"),
            delivery_address=data.get("delivery_address"),
            automation_payload=dict(data.get("automation_payload", {})),
        )


@dataclass(slots=True)
class ScheduledOrder:
    """Represents an order scheduled to run at a specific time."""

    id: str
    favorite_id: str
    run_at: datetime
    channel_id: int
    guild_id: int
    created_at: datetime

    def to_dict(self) -> Dict[str, Any]:
        return {
            "id": self.id,
            "favorite_id": self.favorite_id,
            "run_at": self.run_at.strftime(ISO_FORMAT),
            "channel_id": self.channel_id,
            "guild_id": self.guild_id,
            "created_at": self.created_at.strftime(ISO_FORMAT),
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "ScheduledOrder":
        return cls(
            id=data["id"],
            favorite_id=data["favorite_id"],
            run_at=datetime.strptime(data["run_at"], ISO_FORMAT),
            channel_id=int(data["channel_id"]),
            guild_id=int(data["guild_id"]),
            created_at=datetime.strptime(data["created_at"], ISO_FORMAT),
        )


def now_utc() -> datetime:
    """Return timezone-aware datetime for the current UTC time."""
    return datetime.now(timezone.utc)
