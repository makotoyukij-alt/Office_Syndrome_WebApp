"""Serializable device connectivity status."""

from dataclasses import dataclass
from typing import Optional


@dataclass(frozen=True)
class DeviceStatus:
    device_id: str
    status: str
    online: bool
    last_seen: Optional[str]
    seconds_since_last_seen: Optional[int]

    def to_dict(self):
        return {
            "device_id": self.device_id,
            "status": self.status,
            "online": self.online,
            "last_seen": self.last_seen,
            "seconds_since_last_seen": self.seconds_since_last_seen,
        }
