"""Pure start-time rules for creating a meetup (issue #27)."""

from __future__ import annotations

from datetime import datetime, tzinfo
import re

_RFC3339 = re.compile(
    r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(\.\d{1,6})?(Z|[+-]([01]\d|2[0-3]):[0-5]\d)"  # fromisoformat would accept +04:90
)


def parse_starts_at(value: object) -> datetime | None:
    """Aware datetime from RFC 3339 text with an explicit offset, else None."""
    if not isinstance(value, str) or not _RFC3339.fullmatch(value):
        return None
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError:
        return None
    # The first and last years overflow when converted between offsets.
    return parsed if 1 < parsed.year < 9999 else None


def offset_matches_zone(value: datetime, zone: tzinfo) -> bool:
    """True when the submitted offset is the theatre's own offset at that instant."""
    return value.utcoffset() == value.astimezone(zone).utcoffset()
