"""Asia/Kolkata (IST) reattempt date and slot validation helpers."""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone, tzinfo
import re
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

IST_FIXED_OFFSET = timezone(timedelta(hours=5, minutes=30), name="Asia/Kolkata")
VALID_SLOTS: frozenset[str] = frozenset({"morning", "afternoon", "evening"})
_ISO_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def get_ist_timezone() -> tzinfo:
    """Return Asia/Kolkata tzinfo, falling back to fixed +05:30 if tzdata is absent."""
    try:
        return ZoneInfo("Asia/Kolkata")
    except (ZoneInfoNotFoundError, KeyError, OSError):
        return IST_FIXED_OFFSET


def _normalize_utc(now_utc: datetime | None) -> datetime:
    if now_utc is None:
        return datetime.now(timezone.utc)
    if now_utc.tzinfo is None:
        return now_utc.replace(tzinfo=timezone.utc)
    return now_utc.astimezone(timezone.utc)


def _ist_today(now_utc: datetime | None = None) -> date:
    utc_dt = _normalize_utc(now_utc)
    return utc_dt.astimezone(get_ist_timezone()).date()


def valid_reattempt_dates(now_utc: datetime | None = None) -> list[str]:
    """Return valid YYYY-MM-DD dates in Asia/Kolkata: today through +3 days excluding Sundays."""
    today_ist = _ist_today(now_utc)
    dates: list[str] = []
    for offset in range(4):
        candidate = today_ist + timedelta(days=offset)
        if candidate.weekday() != 6:  # Sunday == 6
            dates.append(candidate.isoformat())
    return dates


def validate_reattempt_request(
    date_str: str,
    slot: str,
    now_utc: datetime | None = None,
) -> None:
    """Validate reattempt date (today..+3 days IST, non-Sunday) and slot."""
    if not isinstance(date_str, str) or not _ISO_DATE_RE.match(date_str):
        raise ValueError(f"Invalid reattempt date format {date_str!r}; expected YYYY-MM-DD.")
    try:
        parsed_date = date.fromisoformat(date_str)
    except ValueError as exc:
        raise ValueError(f"Invalid calendar date {date_str!r}.") from exc

    if not isinstance(slot, str) or slot not in VALID_SLOTS:
        raise ValueError(
            f"Invalid reattempt slot {slot!r}; expected one of {sorted(VALID_SLOTS)}."
        )

    if parsed_date.weekday() == 6:
        raise ValueError(
            f"Reattempt date {date_str!r} falls on a Sunday in Asia/Kolkata, which is disallowed."
        )

    allowed_dates = valid_reattempt_dates(now_utc=now_utc)
    if date_str not in allowed_dates:
        raise ValueError(
            f"Reattempt date {date_str!r} is outside allowed Asia/Kolkata window {allowed_dates}."
        )


def pick_default_reattempt_date(
    now_utc: datetime | None = None,
    prefer_next_day: bool = True,
) -> str:
    """Pick a deterministic valid non-Sunday IST reattempt date in today..+3 days."""
    dates = valid_reattempt_dates(now_utc=now_utc)
    if not dates:
        raise RuntimeError("No valid non-Sunday reattempt dates found in IST window.")
    if prefer_next_day and len(dates) > 1:
        return dates[1]
    return dates[0]
