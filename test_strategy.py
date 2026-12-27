"""Offline unit tests: signal, exits, caps, session clock, bind nonce."""

import os
import unittest
from datetime import datetime, timezone

os.environ.setdefault("CT_API_KEY", "test-only-not-a-real-key")
os.environ.setdefault("RACE_COMMIT8", "deadbeef")

import bind
import bot


class SignalTests(unittest.TestCase):
    def test_uptrend(self):
        closes = [100.0] * 19 + [101.0]
        self.assertEqual(bot.trend_signal(closes, 100.0, 20), 1)

    def test_downtrend(self):
        closes = [100.0] * 19 + [99.0]
        self.assertEqual(bot.trend_signal(closes, 100.0, 20), -1)

    def test_flat_and_short_history(self):
        self.assertEqual(bot.trend_signal([100.0] * 20, 100.0, 20), 0)
        self.assertEqual(bot.trend_signal([101.0] * 5, 100.0, 20), 0)
        self.assertEqual(bot.trend_signal([101.0] * 20, None, 20), 0)


class ExitTests(unittest.TestCase):
    def test_take_profit_and_stop(self):
        self.assertEqual(bot.exit_reason(350.0, 1000.0), "take_profit")
        self.assertEqual(bot.exit_reason(-300.0, 1000.0), "stop_loss")
        self.assertIsNone(bot.exit_reason(100.0, 1000.0))
        self.assertIsNone(bot.exit_reason(100.0, 0.0))


class CapTests(unittest.TestCase):
    def test_gross_premium_cap(self):
        self.assertTrue(bot.premium_cap_ok(700.0, 800.0, 100_000.0))
        self.assertFalse(bot.premium_cap_ok(800.0, 800.0, 100_000.0))

    def test_pick_contract_nearest_strike(self):
        items = [
            {"symbol": "A", "expiration": "2027-01-08", "option_type": "call",
             "status": "active", "strike": "735"},
            {"symbol": "B", "expiration": "2027-01-08", "option_type": "call",
             "status": "active", "strike": "740"},
            {"symbol": "C", "expiration": "2027-01-08", "option_type": "put",
             "status": "active", "strike": "740"},
        ]
        self.assertEqual(bot.pick_contract(items, 741.0, "call", "2027-01-08")["symbol"], "B")
        self.assertIsNone(bot.pick_contract(items, 741.0, "call", "2027-01-15"))


class SessionTests(unittest.TestCase):
    def test_nyse_sessions(self):
        # Mon Dec 28 2026 15:00Z = 10:00 EST, open.
        self.assertTrue(bot.nyse_open(datetime(2026, 12, 28, 15, 0, tzinfo=timezone.utc)))
        # Sun Dec 27, closed. Fri Jan 1 holiday, closed.
        self.assertFalse(bot.nyse_open(datetime(2026, 12, 27, 15, 0, tzinfo=timezone.utc)))
        self.assertFalse(bot.nyse_open(datetime(2027, 1, 1, 15, 0, tzinfo=timezone.utc)))
        # Mon Jan 4 21:30Z deadline = 16:30 EST, after close.
        self.assertFalse(bot.nyse_open(datetime(2027, 1, 4, 21, 30, tzinfo=timezone.utc)))


class BindTests(unittest.TestCase):
    def test_nonce_shape_and_determinism(self):
        nonce = bind.compute_bind_nonce("predicted-options-all-week-01", "acct", "agt_x")
        self.assertEqual(len(nonce), 44)
        self.assertTrue(nonce.startswith("mf1:"))
        self.assertEqual(nonce, bind.compute_bind_nonce(
            "predicted-options-all-week-01", "acct", "agt_x"))
        self.assertNotEqual(nonce, bind.compute_bind_nonce(
            "predicted-options-all-week-01", "acct", "agt_y"))


if __name__ == "__main__":
    unittest.main()
