"""Tests for chat inactivity tracking."""

import unittest

from app.services.chat_activity import ChatActivityTracker


class FakeClock:
    def __init__(self):
        self.now = 100.0

    def __call__(self):
        return self.now

    def advance(self, seconds):
        self.now += seconds


class ChatActivityTrackerTests(unittest.TestCase):
    def test_active_chat_prevents_idle_period_from_accumulating(self):
        clock = FakeClock()
        tracker = ChatActivityTracker(clock=clock)

        tracker.begin()
        clock.advance(300)
        self.assertEqual(tracker.idle_for(), 0)

        tracker.end()
        self.assertEqual(tracker.active_count, 0)
        self.assertEqual(tracker.idle_for(), 0)

        clock.advance(119)
        self.assertEqual(tracker.idle_for(), 119)

    def test_multiple_streams_keep_tracker_active_until_all_finish(self):
        clock = FakeClock()
        tracker = ChatActivityTracker(clock=clock)

        tracker.begin()
        tracker.begin()
        tracker.end()
        clock.advance(60)
        self.assertEqual(tracker.active_count, 1)
        self.assertEqual(tracker.idle_for(), 0)

        tracker.end()
        clock.advance(120)
        self.assertEqual(tracker.idle_for(), 120)

    def test_end_without_begin_is_safe(self):
        tracker = ChatActivityTracker(clock=FakeClock())
        tracker.end()
        self.assertEqual(tracker.active_count, 0)


if __name__ == "__main__":
    unittest.main()
