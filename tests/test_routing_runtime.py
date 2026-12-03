"""Tests for provider routing at run time."""

import asyncio
import ast
import sys
import unittest
from unittest import mock
from types import ModuleType, SimpleNamespace
from pathlib import Path

from core.routing import Fallback, Provider, Purpose, Refusal, Route, RoutingTable
from core.routing_runtime import RoutedLLM, configured_slot_id
from providers.engine_pipeline import PipelineEngine


async def _collect(runtime):
    """Consume one full chat stream, or raise like the caller would."""
    return [event async for event in runtime.chat([{"role": "user", "content": "hi"}])]


class FakeLLM:
    def __init__(self, model, *, tools=True, vision=False, max_tools=12):
        self.model = model
        self.tries = 0
        self.base = "https://example.invalid/v1"
        self.caps = {"tools": tools, "tool_format": "openai", "vision": vision,
                     "max_tools": max_tools, "max_tool_chars": 8000}

    async def chat(self, messages, tools=None, **kwargs):
        self.tries += 1
        yield {"text": f"from {self.model}"}


class _QuotaLLM(FakeLLM):
    """Fails before it produces anything — the 429 case."""

    async def chat(self, messages, tools=None, **kwargs):
        self.tries += 1
        raise RuntimeError("429 RESOURCE_EXHAUSTED for this account")
        yield  # pragma: no cover — turns this into an async generator


class _UsageLLM(FakeLLM):
    """Yields provider usage metadata after its answer."""

    async def chat(self, messages, tools=None, **kwargs):
        self.tries += 1
        yield {"text": f"from {self.model}"}
        yield {"usage": {
            "prompt_tokens": 11,
            "completion_tokens": 7,
            "total_tokens": 18,
        }}


class _MidStreamLLM(FakeLLM):
    """Produces one event, then dies — the mid-answer case."""

    async def chat(self, messages, tools=None, **kwargs):
        self.tries += 1
        yield {"text": "first words"}
        raise RuntimeError("504 deadline exceeded")


class _FakeSTT:
    async def transcribe(self, _pcm, _sample_rate):
        return "use Ollama"


class RoutingRuntimeTests(unittest.TestCase):
    def test_gemini_live_usage_is_recorded_without_inventing_missing_breakdowns(self):
        from core.routing import QuotaLedger
        from core.usage_accounting import gemini_live_usage_vector

        ledger = QuotaLedger(today=lambda: "2026-12-01")
        usage = SimpleNamespace(
            prompt_token_count=20,
            tool_use_prompt_token_count=3,
            response_token_count=7,
            thoughts_token_count=2,
            total_token_count=30,
            prompt_tokens_details=[
                SimpleNamespace(modality="TEXT", token_count=16),
                SimpleNamespace(modality="AUDIO", token_count=2),
            ],
            response_tokens_details=[SimpleNamespace(modality="AUDIO", token_count=7)],
        )
        vector = gemini_live_usage_vector(usage)
        self.assertIsNotNone(vector)
        ledger.record("gemini_live", **vector)
        row = ledger.snapshot()["gemini_live"]
        self.assertEqual(row["used_requests"], 1)
        self.assertEqual(row["used_tokens"], 30)
        self.assertEqual(row["used_input_tokens"], 23)
        self.assertEqual(row["used_output_tokens"], 9)
        self.assertEqual(row["usage_units"]["thoughts_tokens"], 2)
        self.assertEqual(row["usage_units"]["prompt_text_tokens"], 16)
        self.assertEqual(row["usage_units"]["prompt_audio_tokens"], 2)
        self.assertEqual(row["usage_units"]["response_audio_tokens"], 7)
        self.assertEqual(row["usage_units"]["unclassified_prompt_tokens"], 2)

        missing = SimpleNamespace(
            prompt_token_count=10,
            response_token_count=4,
            thoughts_token_count=0,
            total_token_count=14,
            prompt_tokens_details=None,
        )
        missing_vector = gemini_live_usage_vector(missing)
        missing_ledger = QuotaLedger(today=lambda: "2026-12-01")
        missing_ledger.record("gemini_live", **missing_vector)
        missing_row = missing_ledger.snapshot()["gemini_live"]
        self.assertEqual(missing_row["used_requests"], 1)
        self.assertEqual(missing_row["used_tokens"], 14)
        self.assertNotIn("unclassified_prompt_tokens", missing_row["usage_units"])
        self.assertEqual(missing_row["usage_units"]["prompt_breakdown_available"], 0)

    def test_gemini_live_records_priced_usage_and_announces_the_cap(self):
        # Importing sounddevice initialises PortAudio. The usage callback does not
        # use audio hardware, so keep this host integration test headless.
        with mock.patch.dict(sys.modules, {"sounddevice": ModuleType("sounddevice")}):
            from main import JarvisLive

        ledger_calls = []
        cost_calls = []
        spoken = []
        logs = []

        class Ledger:
            def record(self, *args, **kwargs):
                ledger_calls.append((args, kwargs))

        class Meter:
            def record(self, *args):
                cost_calls.append(args)
                return {"warnings": [
                    {
                        "threshold_percent": 80,
                        "currency": "USD",
                        "spent_micros": 8000,
                        "cap_micros": 10000,
                    },
                    {
                        "threshold_percent": 100,
                        "currency": "USD",
                        "spent_micros": 12000,
                        "cap_micros": 10000,
                    },
                ]}

        host = SimpleNamespace(
            _get_quota_ledger=lambda: Ledger(),
            _get_cost_meter=lambda: Meter(),
            _live_model="gemini-live-test",
            ui=SimpleNamespace(write_log=logs.append),
            plugin_say=spoken.append,
            _announce_cost_warning=lambda warning: JarvisLive._announce_cost_warning(host, warning),
        )
        usage = SimpleNamespace(
            prompt_token_count=20,
            tool_use_prompt_token_count=0,
            response_token_count=5,
            thoughts_token_count=0,
            total_token_count=25,
            prompt_tokens_details=None,
        )
        asyncio.run(JarvisLive._record_gemini_usage(host, usage))
        self.assertEqual(len(ledger_calls), 1)
        self.assertEqual(cost_calls, [("Gemini", "gemini-live-test", 20, 5)])
        self.assertEqual(len(spoken), 2)
        self.assertIn("80%", logs[0])
        self.assertIn("100%", logs[1])

    def test_routed_runtime_announces_every_cost_threshold_event(self):
        runtime, _logs, _ = self.build()
        warnings = []

        class Meter:
            def record(self, *args):
                return {"warnings": [
                    {"threshold_percent": 80},
                    {"threshold_percent": 100},
                ]}

        runtime.table.cost_meter = Meter()
        runtime._on_cost_warning = warnings.append
        runtime._clients["groq"] = _UsageLLM("llama-70b")

        events = asyncio.run(_collect(runtime))

        self.assertEqual(events, [{"text": "from llama-70b"}])
        self.assertEqual([item["threshold_percent"] for item in warnings], [80, 100])

    def test_openai_usage_reporting_is_opt_in_for_compatible_endpoints(self):
        from providers.llm_openai import OpenAICompatLLM

        default = OpenAICompatLLM({"base_url": "http://localhost:11434/v1", "model": "m"})
        opted_in = OpenAICompatLLM({
            "base_url": "http://localhost:11434/v1",
            "model": "m",
            "include_usage": True,
        })
        self.assertNotIn("stream_options", default._body([], None, True, None))
        self.assertEqual(
            opted_in._body([], None, True, None)["stream_options"],
            {"include_usage": True},
        )

    def test_purposes_map_to_real_engine_slots(self):
        settings = {
            "pipeline": {"llm": "provider@chat"},
            "coding": "provider@coder",
            "sidecar": "provider@review",
        }
        self.assertEqual(configured_slot_id(Purpose.CONVERSATION, settings), "provider@chat")
        self.assertEqual(configured_slot_id(Purpose.EVOLUTION, settings), "provider@coder")
        self.assertEqual(configured_slot_id(Purpose.CRITIC, settings), "provider@review")

    def build(self):
        table = RoutingTable()
        table.add_provider(Provider("Groq", quota_group="groq", paid=True))
        table.add_provider(Provider("Ollama", local=True))
        table.add_provider(Provider("Google AI Studio", quota_group="google", paid=True))
        table.set_route(Purpose.CONVERSATION, "Groq", "llama-70b")
        table.set_route(Purpose.EVOLUTION, "Ollama", "qwen-coder")
        table.set_route(Purpose.CRITIC, "Google AI Studio", "gemma")
        # Fallback rungs, wired the way main.py does it: local first, then
        # hosted, in configuration order. Listing is not permission — the
        # table's consent flags (paid, data-sharing, local) and the quota
        # ledger decide that.
        table.fallbacks = [Fallback(Route("Ollama", "qwen-coder")),
                           Fallback(Route("Google AI Studio", "gemma"))]
        logs, persisted = [], []
        runtime = RoutedLLM(
            table,
            {"groq": FakeLLM("llama-70b"), "ollama": FakeLLM("qwen-coder"),
             "google ai studio": FakeLLM("gemma")},
            {"groq": "openai_compat@groq", "ollama": "openai_compat@ollama",
             "google ai studio": "openai_compat@google"},
            log=logs.append, persist=persisted.append,
        )
        return runtime, logs, persisted

    def test_three_request_purposes_select_the_configured_provider(self):
        runtime, logs, _ = self.build()
        selected = [runtime.select(p)[0].describe() for p in Purpose]
        self.assertEqual(selected, ["Groq/llama-70b", "Ollama/qwen-coder", "Google AI Studio/gemma"])
        self.assertEqual(logs, [
            "ROUTE: purpose=conversation model=Groq/llama-70b",
            "ROUTE: purpose=evolution model=Ollama/qwen-coder",
            "ROUTE: purpose=critic model=Google AI Studio/gemma",
        ])

    def test_application_wires_the_router_into_the_pipeline(self):
        """Keep main.py's provider route connected to every pipeline request."""
        source = (Path(__file__).resolve().parents[1] / "main.py").read_text(
            encoding="utf-8")
        tree = ast.parse(source)
        methods = {
            node.name: node for node in ast.walk(tree)
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
        }

        resolve = methods["_resolve_engine_caps"]
        self.assertTrue(any(
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Name)
            and node.func.id == "RoutedLLM"
            for node in ast.walk(resolve)
        ))
        self.assertTrue(any(
            isinstance(node, ast.Assign)
            and any(isinstance(target, ast.Attribute)
                    and isinstance(target.value, ast.Name)
                    and target.value.id == "self"
                    and target.attr == "_routing_runtime"
                    for target in node.targets)
            and isinstance(node.value, ast.Name)
            and node.value.id == "llm"
            for node in ast.walk(resolve)
        ))

        open_session = methods["_open_session"]
        pipeline_call = next(
            node for node in ast.walk(open_session)
            if isinstance(node, ast.Call)
            and isinstance(node.func, ast.Name)
            and node.func.id == "PipelineEngine"
        )
        first_arg = pipeline_call.args[0]
        self.assertIsInstance(first_arg, ast.BoolOp)
        self.assertIsInstance(first_arg.op, ast.Or)
        self.assertIsInstance(first_arg.values[0], ast.Name)
        self.assertEqual(first_arg.values[0].id, "routed_llm")
        self.assertIsInstance(first_arg.values[1], ast.Call)
        self.assertIsInstance(first_arg.values[1].func, ast.Name)
        self.assertEqual(first_arg.values[1].func.id, "part")

    def test_voice_switch_updates_live_route_and_persists_provider_id(self):
        runtime, logs, persisted = self.build()
        response = runtime.handle_switch("use Ollama")
        self.assertIn("Ollama", response)
        self.assertEqual(runtime.table.route_for(Purpose.CONVERSATION), Route("Ollama", "qwen-coder"))
        self.assertEqual(persisted, ["openai_compat@ollama"])
        self.assertIn("switched purpose=conversation", logs[-1])

    def test_non_conversation_switch_is_not_intercepted(self):
        runtime, _logs, persisted = self.build()
        self.assertIsNone(runtime.handle_switch("switch the critic to Ollama"))
        self.assertEqual(runtime.table.route_for(Purpose.CONVERSATION).provider, "Groq")
        self.assertEqual(persisted, [])

    def test_unknown_provider_does_not_change_route(self):
        runtime, _logs, _ = self.build()
        self.assertIsNone(runtime.handle_switch("use UnknownCloud"))
        self.assertEqual(runtime.table.route_for(Purpose.CONVERSATION).provider, "Groq")

    def test_chat_delegates_to_current_conversation_route(self):
        runtime, _logs, _ = self.build()

        async def collect():
            return [event async for event in runtime.chat([{"role": "user", "content": "hi"}])]

        self.assertEqual(asyncio.run(collect()), [{"text": "from llama-70b"}])
        self.assertEqual(runtime.table.ledger.snapshot()["groq"]["used_requests"], 1)

    def test_pipeline_intercepts_voice_route_switch_without_dropping_history(self):
        runtime, _logs, persisted = self.build()
        engine = PipelineEngine(runtime, stt=_FakeSTT())
        engine._history = [
            {"role": "user", "content": "keep this prior question"},
            {"role": "assistant", "content": "and its answer"},
        ]
        engine._mic = [bytes([0, 0])]
        engine._mic_bytes = 2

        async def run_turn():
            await engine.flush_microphone()
            return [await engine._queue.get(), await engine._queue.get(),
                    await engine._queue.get()]

        events = asyncio.run(run_turn())
        self.assertEqual(events[0].server_content.input_transcription.text, "use Ollama")
        self.assertEqual(events[1].server_content.output_transcription.text,
                         "Conversation model switched to Ollama/qwen-coder.")
        self.assertTrue(events[2].server_content.turn_complete)
        self.assertEqual(engine._history, [
            {"role": "user", "content": "keep this prior question"},
            {"role": "assistant", "content": "and its answer"},
            {"role": "user", "content": "use Ollama"},
            {"role": "assistant", "content": "Conversation model switched to Ollama/qwen-coder."},
        ])
        self.assertEqual(persisted, ["openai_compat@ollama"])
        self.assertEqual(runtime.table.ledger.snapshot(), {})

    def test_shared_capabilities_are_safe_across_selected_models(self):
        runtime, _logs, _ = self.build()
        self.assertEqual(runtime.caps["max_tools"], 12)
        self.assertFalse(runtime.caps["vision"])

    def test_chat_falls_through_when_the_primary_is_out_of_quota(self):
        runtime, logs, _ = self.build()
        runtime.table.allow_local_fallback = True  # the local rung is permitted here
        failing = _QuotaLLM("llama-70b")
        runtime._clients["groq"] = failing

        events = asyncio.run(_collect(runtime))

        # The local rung answered, and the failed rung cost one round trip.
        self.assertEqual(events, [{"text": "from qwen-coder"}])
        self.assertEqual(failing.tries, 1)
        snapshot = runtime.table.ledger.snapshot()
        self.assertGreater(snapshot["groq"]["blocked_for"], 0.0)
        self.assertEqual(snapshot["groq"]["used_requests"], 0)
        self.assertEqual(snapshot["ollama"]["used_requests"], 1)
        self.assertTrue(any("Groq" in line and "quota" in line for line in logs))

    def test_cost_warning_callback_receives_threshold_crossing(self):
        runtime, _logs, _ = self.build()
        warnings = []

        class Meter:
            def record(self, provider, model, input_tokens, output_tokens):
                return {"warnings": [{
                    "threshold_percent": 80,
                    "currency": "USD",
                    "spent_micros": 8000,
                    "cap_micros": 10000,
                }]}

        runtime.table.cost_meter = Meter()
        runtime._on_cost_warning = warnings.append
        runtime._clients["groq"] = _UsageLLM("llama-70b")
        asyncio.run(_collect(runtime))
        self.assertEqual(len(warnings), 1)
        self.assertEqual(warnings[0]["threshold_percent"], 80)

    def test_usage_events_update_token_vectors_without_reaching_the_pipeline(self):
        runtime, _logs, _ = self.build()
        runtime._clients["groq"] = _UsageLLM("llama-70b")
        events = asyncio.run(_collect(runtime))
        self.assertEqual(events, [{"text": "from llama-70b"}])
        usage = runtime.table.ledger.snapshot()["groq"]
        self.assertEqual(usage["used_requests"], 1)
        self.assertEqual(usage["used_tokens"], 18)
        self.assertEqual(usage["used_input_tokens"], 11)
        self.assertEqual(usage["used_output_tokens"], 7)
        self.assertEqual(
            usage["usage_units"],
            {"prompt_tokens": 11, "completion_tokens": 7, "reported_total_tokens": 18},
        )

    def test_chat_does_not_switch_after_words_were_produced(self):
        runtime, logs, _ = self.build()
        runtime._clients["groq"] = _MidStreamLLM("llama-70b")

        with self.assertRaises(RuntimeError):
            asyncio.run(_collect(runtime))

        self.assertTrue(any("mid-answer" in line for line in logs))
        snapshot = runtime.table.ledger.snapshot()
        self.assertEqual(snapshot["groq"]["used_requests"], 1)
        # No fallback was asked: the turn is already part-spoken.
        self.assertEqual(runtime._clients["ollama"].tries, 0)

    def test_paid_fallback_stays_unused_without_consent(self):
        runtime, logs, _ = self.build()
        runtime._clients["groq"] = _QuotaLLM("llama-70b")
        runtime._clients["ollama"] = _QuotaLLM("qwen-coder")
        google = runtime._clients["google ai studio"]

        with self.assertRaises(RuntimeError):
            asyncio.run(_collect(runtime))

        # No rung was tried: the local one needs local consent, and the hosted
        # one needs paid consent. The quota log still names the failure.
        self.assertEqual(runtime._clients["ollama"].tries, 0)
        self.assertEqual(google.tries, 0)
        self.assertTrue(any("out of quota" in line for line in logs))

    def test_paid_fallback_answers_when_consent_is_given(self):
        runtime, logs, _ = self.build()
        runtime._clients["groq"] = _QuotaLLM("llama-70b")
        runtime._clients["ollama"] = _QuotaLLM("qwen-coder")
        runtime.table.allow_paid_fallback = True

        events = asyncio.run(_collect(runtime))

        self.assertEqual(events, [{"text": "from gemma"}])
        self.assertEqual(
            runtime.table.ledger.snapshot()["google"]["used_requests"], 1)

    def test_local_fallback_stays_unused_without_consent(self):
        runtime, logs, _ = self.build()
        runtime._clients["groq"] = _QuotaLLM("llama-70b")

        with self.assertRaises(RuntimeError):
            asyncio.run(_collect(runtime))

        # The local rung was listed but never asked: failover onto this
        # machine needs local_fallback_consent, like paid and data-sharing
        # failover do.
        self.assertEqual(runtime._clients["ollama"].tries, 0)
        self.assertTrue(any("out of quota" in line for line in logs))

    def test_local_fallback_answers_when_consent_is_given(self):
        runtime, _logs, _ = self.build()
        runtime._clients["groq"] = _QuotaLLM("llama-70b")
        runtime.table.allow_local_fallback = True

        events = asyncio.run(_collect(runtime))

        self.assertEqual(events, [{"text": "from qwen-coder"}])
        self.assertEqual(
            runtime.table.ledger.snapshot()["ollama"]["used_requests"], 1)

    def test_failure_text_reaches_the_log_scrubbed(self):
        runtime, logs, _ = self.build()

        class _Leaky(FakeLLM):
            async def chat(self, messages, tools=None, **kwargs):
                self.tries += 1
                raise RuntimeError(
                    "connect to https://api.secret.example/v1 failed "
                    "(api_key=sk-abcdef123456)")
                yield  # pragma: no cover — turns this into an async generator

        runtime._clients["groq"] = _Leaky("llama-70b")

        with self.assertRaises(RuntimeError):
            asyncio.run(_collect(runtime))

        joined = "\n".join(logs)
        self.assertNotIn("https://", joined)
        self.assertNotIn("sk-abcdef123456", joined)
        self.assertIn("<url>", joined)
        self.assertIn("<redacted>", joined)
        # No consent, so no other rung was asked either.
        self.assertEqual(runtime._clients["ollama"].tries, 0)

    def test_chat_says_why_nothing_answered(self):
        runtime, _logs, _ = self.build()
        for group in ("groq", "ollama", "google"):
            runtime.table.ledger.block_for(group, 60.0)

        with self.assertRaises(Refusal):
            asyncio.run(_collect(runtime))

    def test_pipeline_intercepts_typed_route_switch_without_spending_quota(self):
        runtime, _logs, persisted = self.build()
        engine = PipelineEngine(runtime)
        engine._history = [
            {"role": "user", "content": "prior question"},
            {"role": "assistant", "content": "prior answer"},
        ]

        async def run_turn():
            await engine.send_client_content(
                turns={"role": "user", "parts": [{"text": "use Ollama"}]},
                turn_complete=True,
            )
            return [await engine._queue.get(), await engine._queue.get()]

        events = asyncio.run(run_turn())
        self.assertIsNone(events[0].server_content.input_transcription)
        self.assertEqual(events[0].server_content.output_transcription.text,
                         "Conversation model switched to Ollama/qwen-coder.")
        self.assertTrue(events[1].server_content.turn_complete)
        self.assertEqual(runtime.table.route_for(Purpose.CONVERSATION),
                         Route("Ollama", "qwen-coder"))
        self.assertEqual(persisted, ["openai_compat@ollama"])
        self.assertEqual(runtime._clients["groq"].tries, 0)
        self.assertEqual(runtime._clients["ollama"].tries, 0)
        self.assertEqual(runtime.table.ledger.snapshot(), {})
        self.assertEqual(engine._history[-2:], [
            {"role": "user", "content": "use Ollama"},
            {"role": "assistant", "content": "Conversation model switched to Ollama/qwen-coder."},
        ])

    def test_pipeline_syncs_vision_capability_after_route_switch_and_failover(self):
        runtime, _logs, _ = self.build()
        runtime._clients["groq"] = FakeLLM("llama-vision", vision=True)
        runtime._clients["ollama"] = FakeLLM("qwen-coder", vision=False)
        engine = PipelineEngine(runtime)
        self.assertTrue(engine.caps["vision"])

        async def run_turns():
            await engine.send_client_content(
                turns={"role": "user", "parts": [{"text": "use Ollama"}]},
                turn_complete=True,
            )
            await engine._queue.get()
            await engine._queue.get()
            await engine.send_client_content(
                turns={"role": "user", "parts": [
                    {"inline_data": {"mime_type": "image/png", "data": "AAAA"}},
                    {"text": "what is this?"},
                ]},
                turn_complete=True,
            )
            while True:
                ev = await engine._queue.get()
                if ev.server_content and ev.server_content.turn_complete:
                    break

        asyncio.run(run_turns())
        self.assertFalse(engine.caps["vision"])
        self.assertEqual(engine._history[-2]["role"], "user")
        self.assertIsInstance(engine._history[-2]["content"], str)
        self.assertIn("cannot see images", engine._history[-2]["content"])

        # Automatic failover from vision-capable Groq to text-only Ollama also syncs caps.
        runtime2, _logs2, _ = self.build()
        runtime2.table.allow_local_fallback = True
        runtime2._clients["groq"] = _QuotaLLM("llama-vision", vision=True)
        runtime2._clients["ollama"] = FakeLLM("qwen-coder", vision=False)
        engine2 = PipelineEngine(runtime2)
        self.assertTrue(engine2.caps["vision"])

        async def run_failover():
            await engine2.send_client_content(
                turns={"role": "user", "parts": [{"text": "hello"}]},
                turn_complete=True,
            )
            while True:
                ev = await engine2._queue.get()
                if ev.server_content and ev.server_content.turn_complete:
                    break

        asyncio.run(run_failover())
        self.assertFalse(engine2.caps["vision"])

    def test_pipeline_speaks_routing_refusal_when_no_route_is_available(self):
        runtime, _logs, _ = self.build()
        for group in ("groq", "ollama", "google"):
            runtime.table.ledger.block_for(group, 60.0)
        engine = PipelineEngine(runtime)

        async def run_turn():
            await engine.send_client_content(
                turns={"role": "user", "parts": [{"text": "hello"}]},
                turn_complete=True,
            )
            return [await engine._queue.get(), await engine._queue.get()]

        events = asyncio.run(run_turn())
        spoken = events[0].server_content.output_transcription.text
        self.assertIn("No provider is available for this request", spoken)
        self.assertTrue(events[1].server_content.turn_complete)


if __name__ == "__main__":
    unittest.main()
