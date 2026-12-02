"""Cost estimates use only explicit, source-documented owner pricing."""
from __future__ import annotations

import json
import tempfile
import unittest
from datetime import date
from pathlib import Path

from core.cost_accounting import CostMeter


class CostMeterTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.base = Path(self.temp.name)
        self.pricing = self.base / "model_pricing.json"
        self.ledger = self.base / "cost_ledger.json"
        self.today = date(2026, 12, 2)

    def tearDown(self):
        self.temp.cleanup()

    def write_pricing(self, **overrides):
        data = {
            "version": 1,
            "currency": "USD",
            "daily_cap": "0.01",
            "warning_percent": 80,
            "rates": {
                "groq/llama-70b": {
                    "input_per_million": "0.10",
                    "output_per_million": "0.30",
                    "source": "Owner-verified provider pricing page",
                    "effective_date": "2026-12-01",
                }
            },
        }
        data.update(overrides)
        self.pricing.write_text(json.dumps(data), encoding="utf-8")

    def meter(self):
        return CostMeter(self.pricing, self.ledger, today=lambda: self.today)

    def test_exact_model_rate_estimates_cost_without_floating_point(self):
        self.write_pricing()
        meter = self.meter()
        result = meter.record("Groq", "llama-70b", 1000, 2000)
        self.assertTrue(result["priced"])
        # 1,000 * $0.10/M + 2,000 * $0.30/M = $0.0007.
        self.assertEqual(result["cost_micros"], 700)
        summary = meter.summary()
        self.assertEqual(summary["total_micros"], 700)
        self.assertEqual(summary["currency"], "USD")

    def test_zero_daily_cap_warns_on_first_positive_cost(self):
        self.write_pricing(daily_cap="0")
        meter = self.meter()
        result = meter.record("Groq", "llama-70b", 1000, 1000)
        self.assertEqual(
            [item["threshold_percent"] for item in result["warnings"]],
            [80, 100],
        )
        self.assertEqual(result["daily_cap_micros"], 0)
        second = meter.record("Groq", "llama-70b", 1000, 1000)
        self.assertEqual(second["warnings"], [])

    def test_positive_daily_cap_below_micro_precision_fails_closed(self):
        self.write_pricing(daily_cap="0.0000001")
        meter = self.meter()
        result = meter.record("Groq", "llama-70b", 1000, 1000)
        self.assertFalse(result["priced"])
        self.assertEqual(meter.summary()["configured_rates"], 0)

    def test_missing_price_is_reported_as_unpriced_not_zero_cost(self):
        self.write_pricing()
        meter = self.meter()
        result = meter.record("Groq", "unknown-model", 1000, 1000)
        self.assertFalse(result["priced"])
        self.assertEqual(result["reason"], "no verified rate configured")
        summary = meter.summary()
        self.assertEqual(summary["unpriced_requests"], 1)
        self.assertEqual(summary["total_micros"], 0)
        restored = self.meter()
        self.assertEqual(restored.summary()["unpriced_requests"], 1)

    def test_daily_warning_and_cap_events_fire_once_each(self):
        self.write_pricing()
        meter = self.meter()
        first = meter.record("Groq", "llama-70b", 20_000, 20_000)
        self.assertEqual([item["threshold_percent"] for item in first["warnings"]], [80])
        second = meter.record("Groq", "llama-70b", 10_000, 10_000)
        self.assertEqual([item["threshold_percent"] for item in second["warnings"]], [100])
        third = meter.record("Groq", "llama-70b", 1, 1)
        self.assertEqual(third["warnings"], [])

    def test_single_request_crossing_warning_and_cap_emits_both_events(self):
        self.write_pricing()
        meter = self.meter()
        result = meter.record("Groq", "llama-70b", 40_000, 40_000)

        self.assertEqual([item["threshold_percent"] for item in result["warnings"]], [80, 100])
        self.assertEqual(meter.summary()["total_micros"], 16_000)
        self.assertEqual(meter._day()["warned"], [80, 100])

        later = meter.record("Groq", "llama-70b", 1, 1)
        self.assertEqual(later["warnings"], [])

    def test_custom_warning_threshold_is_not_repeated_after_restart(self):
        self.write_pricing(warning_percent=50)
        meter = self.meter()
        first = meter.record("Groq", "llama-70b", 20_000, 20_000)
        self.assertEqual([item["threshold_percent"] for item in first["warnings"]], [50])

        restored = self.meter()
        self.assertEqual(restored._day()["warned"], [50])
        later = restored.record("Groq", "llama-70b", 1, 1)
        self.assertEqual(later["warnings"], [])

    def test_currency_and_daily_cap_are_not_mixed_after_configuration_change(self):
        self.write_pricing()
        meter = self.meter()
        meter.record("Groq", "llama-70b", 1000, 1000)
        self.write_pricing(currency="INR", daily_cap="10")
        changed = self.meter()
        self.assertEqual(changed.summary()["currency"], "INR")
        self.assertEqual(changed.summary()["total_micros"], 0)
        self.assertEqual(len(changed._data["days"]), 2)

    def test_new_day_starts_a_separate_daily_total(self):
        self.write_pricing()
        meter = self.meter()
        meter.record("Groq", "llama-70b", 1000, 1000)
        self.today = date(2026, 12, 3)
        next_day = self.meter()
        self.assertEqual(next_day.summary()["total_micros"], 0)

    def test_invalid_pricing_fails_closed(self):
        self.pricing.write_text(json.dumps({
            "version": 1, "currency": "USD",
            "rates": {"groq/llama-70b": {
                "input_per_million": "-1", "output_per_million": "0",
                "source": "x", "effective_date": "2026-12-01",
            }},
        }), encoding="utf-8")
        meter = self.meter()
        result = meter.record("Groq", "llama-70b", 100, 100)
        self.assertFalse(result["priced"])
        self.assertEqual(meter.summary()["configured_rates"], 0)

    def test_missing_model_id_is_counted_as_unpriced(self):
        self.write_pricing()
        meter = self.meter()
        result = meter.record("Groq", "", 12, 8)
        self.assertFalse(result["priced"])
        self.assertEqual(meter.summary()["unpriced_requests"], 1)
        self.assertIn("Groq/unknown-model", meter.summary()["by_model"])

    def test_ledger_survives_restart_with_model_breakdown(self):
        self.write_pricing()
        first = self.meter()
        first.record("Groq", "llama-70b", 100, 200)
        restored = self.meter()
        row = restored.summary()["by_model"]["Groq/llama-70b"]
        self.assertEqual(row["input_tokens"], 100)
        self.assertEqual(row["output_tokens"], 200)
        self.assertEqual(row["requests"], 1)


if __name__ == "__main__":
    unittest.main()
