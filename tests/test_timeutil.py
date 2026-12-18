import unittest
from datetime import date, datetime, timezone

from runtime.timeutil import format_tr, utc_bounds


class TimeTests(unittest.TestCase):
    def test_format_rolls_over_to_next_year(self):
        self.assertEqual(format_tr('2025-12-31T21:15:07+00:00', '%d.%m.%Y %H:%M:%S'),
                         '01.01.2026 00:15:07')

    def test_tr_range_includes_last_day_and_excludes_next_midnight(self):
        self.assertEqual(utc_bounds(date(2026, 1, 1), date(2026, 1, 2)),
                         (datetime(2025, 12, 31, 21, tzinfo=timezone.utc),
                          datetime(2026, 1, 2, 21, tzinfo=timezone.utc)))
