
from datetime import datetime, timezone


def utc_now() -> datetime:
    """
    Return the current UTC time as a naive datetime.

    Used with database columns configured as DateTime
    without timezone support.
    """
    return datetime.now(timezone.utc).replace(tzinfo=None)
