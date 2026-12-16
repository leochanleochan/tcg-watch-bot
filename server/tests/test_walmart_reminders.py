from datetime import datetime, timezone
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from walmart_reminders import due_windows


class WalmartReminderTests(unittest.TestCase):
    def test_due_once_per_start_window_only_before_entries_open(self):
        item = {'state': 'upcoming', 'start': '2026-12-16T14:00:00-08:00',
                'end': '2026-12-16T15:00:00-08:00'}
        other = dict(item, start='2026-12-16T22:00:00+00:00')
        def due(hour, minute):
            return due_windows([item, other], datetime(2026, 12, 16, hour, minute, tzinfo=timezone.utc))
        self.assertEqual(due(21, 29), {})
        self.assertEqual(list(due(21, 30)), ['2026-12-16T22:00:00+00:00'])
        self.assertEqual(due(22, 0), {})
