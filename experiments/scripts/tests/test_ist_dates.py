from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path
import sys
import unittest
from unittest import mock
from zoneinfo import ZoneInfoNotFoundError

SCRIPTS_ROOT = Path(__file__).resolve().parents[1]
if str(SCRIPTS_ROOT) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_ROOT))

from lib import ist_dates  # noqa: E402


class TestIstDates(unittest.TestCase):
    def test_utc_vs_ist_midnight_boundary(self) -> None:
        # 2026-12-23T18:29:59Z == 2026-12-23 23:59:59 IST (Wednesday)
        before_ist_midnight = datetime(2026, 12, 23, 18, 29, 59, tzinfo=timezone.utc)
        self.assertEqual(
            ist_dates.valid_reattempt_dates(before_ist_midnight),
            ["2026-12-23", "2026-12-24", "2026-12-25", "2026-12-26"],
        )

        # 2026-12-23T19:00:00Z == 2026-12-24 00:30:00 IST (Thursday; Sunday 2026-12-27 excluded!)
        after_ist_midnight = datetime(2026, 12, 23, 19, 0, 0, tzinfo=timezone.utc)
        self.assertEqual(
            ist_dates.valid_reattempt_dates(after_ist_midnight),
            ["2026-12-24", "2026-12-25", "2026-12-26"],
        )

    def test_sunday_exclusion_and_validation(self) -> None:
        # 2026-12-26 (Saturday) IST -> window Sat..Tue excludes Sunday 2026-12-27
        sat_ist_utc = datetime(2026, 12, 26, 6, 0, 0, tzinfo=timezone.utc)
        dates = ist_dates.valid_reattempt_dates(sat_ist_utc)
        self.assertEqual(dates, ["2026-12-26", "2026-12-28", "2026-12-29"])
        self.assertNotIn("2026-12-27", dates)

        for valid_slot in ("morning", "afternoon", "evening"):
            ist_dates.validate_reattempt_request("2026-12-28", valid_slot, now_utc=sat_ist_utc)

        with self.assertRaises(ValueError):
            ist_dates.validate_reattempt_request("2026-12-27", "morning", now_utc=sat_ist_utc)
        with self.assertRaises(ValueError):
            ist_dates.validate_reattempt_request("2026-12-30", "morning", now_utc=sat_ist_utc)
        with self.assertRaises(ValueError):
            ist_dates.validate_reattempt_request("2026-12-25", "morning", now_utc=sat_ist_utc)
        with self.assertRaises(ValueError):
            ist_dates.validate_reattempt_request("2026-12-28", "night", now_utc=sat_ist_utc)
        with self.assertRaises(ValueError):
            ist_dates.validate_reattempt_request("28-12-2026", "morning", now_utc=sat_ist_utc)

    def test_zoneinfo_and_fixed_offset_fallback(self) -> None:
        tz = ist_dates.get_ist_timezone()
        sample_utc = datetime(2026, 12, 23, 19, 0, 0, tzinfo=timezone.utc)
        self.assertEqual(sample_utc.astimezone(tz).utcoffset(), timedelta(hours=5, minutes=30))

        with mock.patch.object(
            ist_dates, "ZoneInfo", side_effect=ZoneInfoNotFoundError("no tzdata")
        ):
            fallback_tz = ist_dates.get_ist_timezone()
            self.assertEqual(fallback_tz, ist_dates.IST_FIXED_OFFSET)
            self.assertEqual(
                ist_dates.valid_reattempt_dates(sample_utc),
                ["2026-12-24", "2026-12-25", "2026-12-26"],
            )


if __name__ == "__main__":
    unittest.main()
