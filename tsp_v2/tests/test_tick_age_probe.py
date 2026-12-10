from __future__ import annotations

from datetime import datetime, timedelta, timezone
import unittest

from tools.tick_age_probe import _summarize


class TickAgeProbeTests(unittest.TestCase):
    def test_negative_tick_ages_are_reported_separately_from_fresh_samples(self) -> None:
        observed = datetime(2026, 12, 8, 12, 0, tzinfo=timezone.utc)
        samples = [
            {
                "symbol": "EURUSD",
                "observed_at_utc": observed,
                "age_seconds": -3.0,
                "tick_changed": False,
            },
            {
                "symbol": "EURUSD",
                "observed_at_utc": observed + timedelta(seconds=1),
                "age_seconds": 2.0,
                "tick_changed": True,
            },
            {
                "symbol": "EURUSD",
                "observed_at_utc": observed + timedelta(seconds=2),
                "age_seconds": 8.0,
                "tick_changed": False,
            },
        ]

        summary = next(line for line in _summarize(samples) if "symbol=EURUSD" in line)

        self.assertIn("samples_age_0_to_5_seconds_percent=33.333", summary)
        self.assertIn("samples_age_negative_percent=33.333", summary)
        self.assertIn("estimated_clock_skew_seconds=-2.000", summary)

    def test_clock_skew_uses_only_new_tick_samples(self) -> None:
        observed = datetime(2026, 12, 8, 12, 0, tzinfo=timezone.utc)
        samples = [
            {
                "symbol": "EURUSD",
                "observed_at_utc": observed,
                "age_seconds": -90.0,
                "tick_changed": False,
            },
            {
                "symbol": "EURUSD",
                "observed_at_utc": observed + timedelta(seconds=1),
                "age_seconds": -2.0,
                "tick_changed": True,
            },
            {
                "symbol": "EURUSD",
                "observed_at_utc": observed + timedelta(seconds=2),
                "age_seconds": 120.0,
                "tick_changed": False,
            },
        ]

        summary = next(line for line in _summarize(samples) if "symbol=EURUSD" in line)

        self.assertIn("estimated_clock_skew_seconds=2.000", summary)

    def test_clock_skew_is_not_available_without_new_ticks(self) -> None:
        observed = datetime(2026, 12, 8, 12, 0, tzinfo=timezone.utc)
        samples = [
            {
                "symbol": "EURUSD",
                "observed_at_utc": observed,
                "age_seconds": -2.0,
                "tick_changed": False,
            },
        ]

        summary = next(line for line in _summarize(samples) if "symbol=EURUSD" in line)

        self.assertIn("estimated_clock_skew_seconds=n/a", summary)

