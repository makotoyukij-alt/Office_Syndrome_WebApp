"""Serializable notification record."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Notification:
    id: int
    type: str
    message: str
    severity: str
    created_at: str
    is_read: bool

    @classmethod
    def from_row(cls, row):
        return cls(
            id=row["id"],
            type=row["type"],
            message=row["message"],
            severity=row["severity"],
            created_at=row["created_at"],
            is_read=bool(row["is_read"]),
        )

    def to_dict(self):
        return {
            "id": self.id,
            "type": self.type,
            "message": self.message,
            "severity": self.severity,
            "created_at": self.created_at,
            "is_read": self.is_read,
        }
