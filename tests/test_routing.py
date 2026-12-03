"""Offline tests for provider routing and voice switching (core/routing.py).

Everything here is pure logic: no socket is opened, no key is read, no provider
name is baked in. The rules under test are the agreed ones — quota is tracked per
QUOTA GROUP (not per key), a fallback may not silently cost money, share data, or
move onto this machine, and a switch only works against providers the user
actually configured.
"""

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from core import routing
from core.routing import (
    Fallback,
    Provider,
    Purpose,
    QuotaLedger,
    Refusal,
    Route,
    RoutingTable,
)


def table(**kwargs):
    value = RoutingTable(**kwargs)
    return value


class ProviderTests(unittest.TestCase):
    def test_quota_group_defaults_to_the_provider(self):
        self.assertEqual(Provider("Groq").quota_group, "groq")

    def test_two_keys_on_one_account_share_a_group(self):
        groq = Provider("Groq")
        groq_key_2 = Provider("Groq", quota_group=groq.quota_group)
        self.assertEqual(groq.quota_group, groq_key_2.quota_group)


class QuotaTests(unittest.TestCase):
    def setUp(self):
        self.now = [1000.0]
        self.today = ["2026-11-05"]
        self.ledger = QuotaLedger(clock=lambda: self.now[0],
                                  today=lambda: self.today[0])

    def test_usage_accumulates(self):
        self.ledger.configure("groq", requests_per_day=3)
        self.ledger.record("groq", tokens=100)
        self.ledger.record("groq", tokens=50)
        snapshot = self.ledger.snapshot()["groq"]
        self.assertEqual(snapshot["used_requests"], 2)
        self.assertEqual(snapshot["used_tokens"], 150)

    def test_a_daily_limit_binds(self):
        self.ledger.configure("groq", requests_per_day=2)
        self.assertTrue(self.ledger.available("groq"))
        self.ledger.record("groq")
        self.ledger.record("groq")
        self.assertFalse(self.ledger.available("groq"))

    def test_the_counter_rolls_over_at_the_day_boundary(self):
        self.ledger.configure("groq", requests_per_day=1)
        self.ledger.record("groq")
        self.assertFalse(self.ledger.available("groq"))
        self.today[0] = "2026-11-06"
        self.assertTrue(self.ledger.available("groq"))

    def test_retry_after_blocks_the_whole_group_then_expires(self):
        self.ledger.block_for("groq", 30)
        self.assertFalse(self.ledger.available("groq"))
        self.now[0] += 31
        self.assertTrue(self.ledger.available("groq"))

    def test_an_unconfigured_group_is_available(self):
        self.assertTrue(self.ledger.available("never-seen"))

    def test_daily_usage_and_limits_survive_restart(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "quota_ledger.json"
            first = QuotaLedger(
                clock=lambda: 1000.0,
                today=lambda: "2026-11-05",
                path=path,
            )
            first.configure("groq", requests_per_day=3, tokens_per_day=900)
            first.record("groq", requests=2, tokens=250, input_tokens=150, output_tokens=100,
                         units={"prompt_tokens": 150, "completion_tokens": 100})

            restored = QuotaLedger(
                clock=lambda: 2000.0,
                today=lambda: "2026-11-05",
                path=path,
            )
            usage = restored.snapshot()["groq"]
            self.assertEqual(usage["used_requests"], 2)
            self.assertEqual(usage["used_tokens"], 250)
            self.assertEqual(usage["used_input_tokens"], 150)
            self.assertEqual(usage["used_output_tokens"], 100)
            self.assertEqual(usage["usage_units"], {"prompt_tokens": 150, "completion_tokens": 100})
            self.assertEqual(usage["requests_per_day"], 3)
            self.assertEqual(usage["tokens_per_day"], 900)

    def test_new_day_resets_persisted_usage_but_keeps_limits(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "quota_ledger.json"
            first = QuotaLedger(today=lambda: "2026-11-05", path=path)
            first.configure("groq", requests_per_day=3, tokens_per_day=900)
            first.record("groq", requests=2, tokens=250)

            next_day = QuotaLedger(today=lambda: "2026-11-06", path=path)
            usage = next_day.snapshot()["groq"]
            self.assertEqual(usage["used_requests"], 0)
            self.assertEqual(usage["used_tokens"], 0)
            self.assertEqual(usage["used_input_tokens"], 0)
            self.assertEqual(usage["used_output_tokens"], 0)
            self.assertEqual(usage["requests_per_day"], 3)
            self.assertEqual(usage["tokens_per_day"], 900)

    def test_monotonic_retry_cooldown_is_not_persisted(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "quota_ledger.json"
            first = QuotaLedger(clock=lambda: 100.0, path=path)
            first.block_for("groq", 60)
            restored = QuotaLedger(clock=lambda: 100.0, path=path)
            self.assertTrue(restored.available("groq"))

    def test_corrupt_ledger_is_preserved_and_does_not_crash_startup(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "quota_ledger.json"
            path.write_text("{not json", encoding="utf-8")
            ledger = QuotaLedger(path=path)
            self.assertEqual(ledger.snapshot(), {})
            backups = list(Path(folder).glob("quota_ledger.json.broken-*"))
            self.assertEqual(len(backups), 1)
            self.assertEqual(backups[0].read_text(encoding="utf-8"), "{not json")

    def test_provider_counters_are_bounded_before_persistence(self):
        maximum = 1_000_000_000_000
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "quota_ledger.json"
            ledger = QuotaLedger(path=path)
            ledger.configure("groq", requests_per_day=maximum * 10)
            ledger.record(
                "groq", requests=maximum * 10, tokens=maximum * 10,
                input_tokens=maximum * 10, output_tokens=maximum * 10,
                units={"prompt_tokens": maximum * 10},
            )
            usage = ledger.snapshot()["groq"]
            self.assertEqual(usage["used_requests"], maximum)
            self.assertEqual(usage["used_tokens"], maximum)
            self.assertEqual(usage["used_input_tokens"], maximum)
            self.assertEqual(usage["used_output_tokens"], maximum)
            self.assertEqual(usage["usage_units"]["prompt_tokens"], maximum)
            self.assertEqual(usage["requests_per_day"], maximum)

    def test_persisted_provider_counters_are_bounded_on_load(self):
        maximum = 1_000_000_000_000
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "quota_ledger.json"
            path.write_text(json.dumps({
                "version": 1,
                "groups": {
                    "groq": {
                        "day": "2026-11-05",
                        "used_requests": maximum * 10,
                        "used_tokens": maximum * 10,
                        "used_input_tokens": maximum * 10,
                        "used_output_tokens": maximum * 10,
                        "usage_units": {"prompt_tokens": maximum * 10},
                        "requests_per_day": maximum * 10,
                        "tokens_per_day": None,
                    }
                },
            }), encoding="utf-8")
            ledger = QuotaLedger(today=lambda: "2026-11-05", path=path)
            usage = ledger.snapshot()["groq"]
            self.assertEqual(usage["used_requests"], maximum)
            self.assertEqual(usage["used_tokens"], maximum)
            self.assertEqual(usage["used_input_tokens"], maximum)
            self.assertEqual(usage["used_output_tokens"], maximum)
            self.assertEqual(usage["usage_units"]["prompt_tokens"], maximum)
            self.assertEqual(usage["requests_per_day"], maximum)

    def test_disk_failure_does_not_break_usage_accounting(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "quota_ledger.json"
            ledger = QuotaLedger(path=path)
            with patch("core.routing.replace_with_retry", side_effect=PermissionError):
                ledger.record("groq", requests=1, tokens=10)
            usage = ledger.snapshot()["groq"]
            self.assertEqual(usage["used_requests"], 1)
            self.assertEqual(usage["used_tokens"], 10)


class RoutingTableTests(unittest.TestCase):
    def build(self):
        value = table()
        value.add_provider(Provider("Google AI Studio", quota_group="google"))
        value.add_provider(Provider("Groq", quota_group="groq"))
        value.add_provider(Provider("Ollama", local=True))
        value.add_provider(Provider("SomePaid", paid=True))
        value.add_provider(Provider("SomeFree", shares_data=True))
        return value

    def test_a_route_can_be_set_per_purpose(self):
        value = self.build()
        value.set_route(Purpose.CONVERSATION, "Groq", "qwen/qwen3.8-27b")
        value.set_route(Purpose.CRITIC, "Google AI Studio", "gemma-4-31b")
        self.assertEqual(value.route_for(Purpose.CONVERSATION).model, "qwen/qwen3.8-27b")
        self.assertEqual(value.route_for("critic").provider, "Google AI Studio")

    def test_an_unknown_provider_is_refused(self):
        with self.assertRaises(Refusal):
            self.build().set_route(Purpose.CONVERSATION, "NotConfigured")

    def test_provider_lookup_is_case_insensitive(self):
        self.assertIsNotNone(self.build().provider("groq"))

    def test_choose_returns_the_primary(self):
        value = self.build()
        value.set_route(Purpose.CONVERSATION, "Groq", "m")
        self.assertEqual(value.choose(Purpose.CONVERSATION), Route("Groq", "m"))

    def test_an_exhausted_primary_moves_to_the_next_allowed_fallback(self):
        value = self.build()
        value.set_route(Purpose.CONVERSATION, "Groq", "m")
        value.fallbacks = [Fallback(Route("Google AI Studio", "g")),
                           Fallback(Route("Ollama"))]
        value.ledger.configure("groq", requests_per_day=1)
        value.record_use(Route("Groq", "m"))
        self.assertEqual(value.choose(Purpose.CONVERSATION), Route("Google AI Studio", "g"))

    def test_a_paid_fallback_is_not_taken_silently(self):
        value = self.build()
        value.set_route(Purpose.CONVERSATION, "Groq", "m")
        value.fallbacks = [Fallback(Route("SomePaid"))]
        value.ledger.configure("groq", requests_per_day=1)
        value.record_use(Route("Groq", "m"))
        with self.assertRaises(Refusal):
            value.choose(Purpose.CONVERSATION)

    def test_a_data_sharing_fallback_is_not_taken_silently(self):
        value = self.build()
        value.set_route(Purpose.CONVERSATION, "Groq", "m")
        value.fallbacks = [Fallback(Route("SomeFree"))]
        value.ledger.configure("groq", requests_per_day=1)
        value.record_use(Route("Groq", "m"))
        with self.assertRaises(Refusal):
            value.choose(Purpose.CONVERSATION)

    def test_an_explicitly_permitted_paid_fallback_is_used(self):
        value = self.build()
        value.allow_paid_fallback = True
        value.set_route(Purpose.CONVERSATION, "Groq", "m")
        value.fallbacks = [Fallback(Route("SomePaid"))]
        value.ledger.configure("groq", requests_per_day=1)
        value.record_use(Route("Groq", "m"))
        self.assertEqual(value.choose(Purpose.CONVERSATION).provider, "SomePaid")

    def test_the_primary_is_used_even_when_it_is_paid(self):
        # Choosing a paid provider on purpose is not a silent fallback.
        value = self.build()
        value.set_route(Purpose.CONVERSATION, "SomePaid", "m")
        self.assertEqual(value.choose(Purpose.CONVERSATION).provider, "SomePaid")

    def test_the_ladder_ends_on_the_permitted_local_model(self):
        # Automatic local failover needs the same consent as every other kind.
        value = self.build()
        value.allow_local_fallback = True
        value.set_route(Purpose.CONVERSATION, "Groq", "m")
        value.fallbacks = [Fallback(Route("Ollama"))]
        value.ledger.configure("groq", requests_per_day=1)
        value.record_use(Route("Groq", "m"))
        self.assertEqual(value.choose(Purpose.CONVERSATION).provider, "Ollama")

    def test_a_local_fallback_is_not_taken_silently(self):
        value = self.build()
        value.set_route(Purpose.CONVERSATION, "Groq", "m")
        value.fallbacks = [Fallback(Route("Ollama"))]
        value.ledger.configure("groq", requests_per_day=1)
        value.record_use(Route("Groq", "m"))
        with self.assertRaises(Refusal):
            value.choose(Purpose.CONVERSATION)

    def test_no_route_at_all_is_refused_with_a_reason(self):
        with self.assertRaises(Refusal) as caught:
            self.build().choose(Purpose.CONVERSATION)
        self.assertIn("no provider", str(caught.exception).lower())

    def test_a_429_blocks_the_group_not_the_key(self):
        value = self.build()
        value.set_route(Purpose.CONVERSATION, "Groq", "m")
        value.fallbacks = [Fallback(Route("Google AI Studio", "g"))]
        value.record_limit(Route("Groq", "m"), 60)
        self.assertEqual(value.choose(Purpose.CONVERSATION).provider, "Google AI Studio")

    def test_cost_meter_receives_only_reported_token_usage(self):
        value = self.build()
        route = Route("Groq", "llama-70b")
        calls = []

        class Meter:
            def record(self, *args):
                calls.append(args)
                return {"priced": True}

        value.cost_meter = Meter()
        result = value.record_use(route, requests=1)
        self.assertIsNone(result)
        self.assertEqual(calls, [])
        result = value.record_use(
            route, requests=0, tokens=30, input_tokens=20, output_tokens=10
        )
        self.assertEqual(result, {"priced": True})
        value.record_use(route, requests=0, tokens=0, units={"reported_total_tokens": 0})
        self.assertEqual(calls, [
            ("Groq", "llama-70b", 20, 10),
            ("Groq", "llama-70b", 0, 0),
        ])

    def test_describe_mentions_each_purpose_and_raw_usage_vector(self):
        value = self.build()
        route = value.set_route(Purpose.CONVERSATION, "Groq", "m")
        value.record_use(route, requests=1, tokens=30,
                         input_tokens=20, output_tokens=10)
        text = routing.describe(value)
        self.assertIn("conversation", text)
        self.assertIn("critic", text)
        self.assertIn("30 tokens (20 in / 10 out)", text)


class SwitchParsingTests(unittest.TestCase):
    def providers(self):
        return [Provider("Google AI Studio"), Provider("Groq"), Provider("Ollama", local=True)]

    def test_a_plain_provider_switch(self):
        request = routing.parse_switch("use Groq", self.providers())
        self.assertIsNotNone(request)
        self.assertEqual(request.provider, "Groq")
        self.assertIsNone(request.purpose)

    def test_switching_one_purpose_only(self):
        request = routing.parse_switch("switch the critic to Groq", self.providers())
        self.assertIsNotNone(request)
        self.assertEqual(request.purpose, Purpose.CRITIC)

    def test_switching_with_a_model_name(self):
        request = routing.parse_switch(
            "use Groq with qwen3.8-27b", self.providers(), ["qwen3.8-27b"])
        self.assertIsNotNone(request)
        self.assertEqual(request.provider, "Groq")
        self.assertEqual(request.model, "qwen3.8-27b")

    def test_going_local(self):
        request = routing.parse_switch("go local for now", self.providers())
        self.assertIsNotNone(request)
        self.assertTrue(request.local_only)

    def test_multi_word_provider_names(self):
        request = routing.parse_switch("switch to google ai studio", self.providers())
        self.assertIsNotNone(request)
        self.assertEqual(request.provider, "Google AI Studio")

    def test_an_unconfigured_provider_is_not_a_switch(self):
        self.assertIsNone(routing.parse_switch("use OpenAI", self.providers()))

    def test_ordinary_sentences_are_not_switches(self):
        for sentence in ("what model are you using?", "tell me about Groq latencies",
                         "the critic should be careful"):
            self.assertIsNone(routing.parse_switch(sentence, self.providers()), sentence)

    def test_empty_input(self):
        self.assertIsNone(routing.parse_switch("", self.providers()))


class SwitchApplyingTests(unittest.TestCase):
    def build(self):
        value = table()
        value.add_provider(Provider("Google AI Studio"))
        value.add_provider(Provider("Groq"))
        value.add_provider(Provider("Ollama", local=True))
        value.set_route(Purpose.CONVERSATION, "Google AI Studio", "gemma-4-31b")
        return value

    def test_a_switch_changes_the_route(self):
        value = self.build()
        applied = routing.apply_switch(
            value, routing.SwitchRequest(provider="Groq", model="qwen"), purposes=[Purpose.CONVERSATION])
        self.assertEqual(applied[0][1].provider, "Groq")
        self.assertEqual(value.route_for(Purpose.CONVERSATION).model, "qwen")

    def test_a_purpose_specific_switch_leaves_the_others_alone(self):
        value = self.build()
        routing.apply_switch(
            value, routing.SwitchRequest(provider="Groq", purpose=Purpose.CRITIC))
        self.assertEqual(value.route_for(Purpose.CONVERSATION).provider, "Google AI Studio")
        self.assertEqual(value.route_for(Purpose.CRITIC).provider, "Groq")

    def test_local_only_needs_a_local_provider(self):
        value = table()
        value.add_provider(Provider("Groq"))
        with self.assertRaises(Refusal):
            routing.apply_switch(value, routing.SwitchRequest(local_only=True))

    def test_local_only_switches(self):
        value = self.build()
        routing.apply_switch(value, routing.SwitchRequest(local_only=True),
                             purposes=[Purpose.CONVERSATION])
        self.assertEqual(value.route_for(Purpose.CONVERSATION).provider, "Ollama")

    def test_a_model_only_switch_keeps_the_provider(self):
        value = self.build()
        routing.apply_switch(value, routing.SwitchRequest(model="gemma-4-26b"),
                             purposes=[Purpose.CONVERSATION])
        route = value.route_for(Purpose.CONVERSATION)
        self.assertEqual(route.provider, "Google AI Studio")
        self.assertEqual(route.model, "gemma-4-26b")

    def test_switching_to_an_unknown_provider_is_refused(self):
        with self.assertRaises(Refusal):
            routing.apply_switch(self.build(), routing.SwitchRequest(provider="Nope"))

    def test_default_target_is_the_conversation(self):
        value = self.build()
        applied = routing.apply_switch(value, routing.SwitchRequest(provider="Groq"))
        self.assertEqual(applied[0][0], Purpose.CONVERSATION)


if __name__ == "__main__":
    unittest.main()
