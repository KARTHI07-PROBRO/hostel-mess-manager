"""A session exists only in the running application."""
from dataclasses import dataclass
from datetime import datetime, timezone

import config


def utc():
    return datetime.now(timezone.utc)


@dataclass
class Session:
    user_id: int
    username: str
    role: str
    student_id: int | None
    version: int
    login_time: datetime
    last_activity: datetime
    must_change: bool

    def remaining(self, now):
        elapsed = max(0, (now - self.last_activity).total_seconds())
        return max(0, config.SESSION_SECONDS - elapsed)
