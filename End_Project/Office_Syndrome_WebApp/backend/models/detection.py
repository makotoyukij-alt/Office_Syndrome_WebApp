"""Serializable detection record."""

from dataclasses import dataclass
from typing import Optional


@dataclass(frozen=True)
class Detection:
    id: int
    device_id: str
    posture_status: str
    body_status: str
    head_angle: Optional[float]
    risk_duration: int
    timestamp: str

    @classmethod
    def from_row(cls, row):
        return cls(
            id=row["id"],
            device_id=row["device_id"],
            posture_status=row["posture_status"],
            body_status=row["body_status"],
            head_angle=row["head_angle"],
            risk_duration=row["risk_duration"],
            timestamp=row["timestamp"],
        )

    def to_dict(self):
        return {
            "id": self.id,
            "device_id": self.device_id,
            "posture_status": self.posture_status,
            "body_status": self.body_status,
            "head_angle": self.head_angle,
            "risk_duration": self.risk_duration,
            "timestamp": self.timestamp,
        }
