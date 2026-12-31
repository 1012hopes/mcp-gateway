"""Offline tests for the M1 real-LLM policy + experiment harness (no network).

Every response in this file comes from an in-process ``httpx2.MockTransport``;
no API key is real and no HTTP request leaves the process.
"""

from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import httpx2  # noqa: E402

from agent.llm_policy import (  # noqa: E402
    DEFAULT_MODEL,
    ESTIMATE_PROMPT_OVERHEAD_TOKENS,
    LLMClient,
    LLMConfig,
    LLMPolicy,
    PRICE_CNY_PER_M,
    SYSTEM_PROMPT,
    encode_tool_name,
    estimate_request_cost_cny,
    extract_usage,
    load_api_key,
    tool_definitions,
    usage_cost_cny,
)
from agent.policy import AgentContext, Observation  # noqa: E402
from agent.tasks import TaskSpec  # noqa: E402
from scripts import experiment_llm as exp  # noqa: E402

TOOL_SCHEMAS = {
    "sqlite.list_tables": {
        "description": "List the tables in the database.",
        "input_schema": {
            "properties": {},
            "type": "object",
            "additionalProperties": False,
        },
    },
    "sqlite.query": {
        "description": "Run a read-only SQL query.",
        "input_schema": {
            "properties": {"sql": {"type": "string"}, "limit": {"type": "integer"}},
            "required": ["sql"],
            "type": "object",
            "additionalProperties": False,
        },
    },
}
TASK = TaskSpec(id="t01", goal="List unresolved incidents with repo star counts.")
ENC_LIST_TABLES = encode_tool_name("sqlite.list_tables")
ENC_QUERY = encode_tool_name("sqlite.query")
DEFAULT_USAGE = {
    "prompt_tokens": 600,
    "completion_tokens": 40,
    "total_tokens": 640,
    "prompt_cache_hit_tokens": 200,
    "prompt_cache_miss_tokens": 400,
}


def make_response(
    seq: int = 1,
    *,
    tool_calls=None,
    content="",
    finish_reason="tool_calls",
    model=DEFAULT_MODEL,
    usage=None,
):
    message = {"role": "assistant", "content": content}
    if tool_calls is not None:
        message["tool_calls"] = tool_calls
    if tool_calls is None and finish_reason == "tool_calls":
        finish_reason = "stop"
    return {
        "id": f"chatcmpl-test-{seq}",
        "object": "chat.completion",
        "created": 0,
        "model": model,
        "choices": [
            {"index": 0, "message": message, "finish_reason": finish_reason}
        ],
        "usage": dict(usage if usage is not None else DEFAULT_USAGE),
    }


def tool_call(call_id: str, name: str, arguments: str):
    return {
        "id": call_id,
        "type": "function",
        "function": {"name": encode_tool_name(name), "arguments": arguments},
    }


def make_ctx(history=(), tools=("sqlite.query", "sqlite.list_tables")):
    return AgentContext(task=TASK, tools=tuple(tools), history=tuple(history))


def make_obs(index: int, tool: str, args, text: str):
    return Observation(index=index, tool=tool, args=args, blocks=(text,))


class LLMTestBase(unittest.TestCase):
    def build_policy(self, handler, *, budget=None, config=None):
        self.payloads = []
        self.headers = []
        self.sleeps = []

        def wrapped(request):
            self.payloads.append(json.loads(request.content.decode("utf-8")))
            self.headers.append(dict(request.headers))
            return handler(request)

        transport = httpx2.MockTransport(wrapped)
        cfg = config or LLMConfig()
        client = LLMClient(
            cfg,
            api_key="unit-test-not-a-real-key",
            transport=transport,
            sleep_fn=self.sleeps.append,
        )
        self.addCleanup(client.close)
        policy = LLMPolicy(
            client=client, config=cfg, tool_schemas=TOOL_SCHEMAS, budget=budget
        )
        return policy


class ToolDefinitionTests(unittest.TestCase):
    def test_encode_tool_name_is_provider_safe(self):
        import re

        for original in (
            "sqlite.query",
            "sqlite.list_tables",
            "dirty._u5de5_u5177_u67e5_u8be2",
            "dirty.tool_with_a_name_long_enough_to_overflow_the_limit_on-4f8a",
            "plain_name-1",
        ):
            encoded = encode_tool_name(original)
            self.assertRegex(encoded, r"^[a-zA-Z0-9_-]+$")
            self.assertLessEqual(len(encoded), 64)
            self.assertEqual(encoded, encode_tool_name(original))
        self.assertEqual(encode_tool_name("plain_name-1"), "plain_name-1")
        self.assertTrue(encode_tool_name("sqlite.query").startswith("sqlite__query_"))
        self.assertNotEqual(
            encode_tool_name("a.b"), encode_tool_name("a__b")
        )
        self.assertTrue(
            re.match(r"^[a-zA-Z0-9_-]+$", encode_tool_name("sqlite.query"))
        )

    def test_only_offered_tools_in_order_with_schema(self):
        tools = tool_definitions(["sqlite.list_tables", "sqlite.query"], TOOL_SCHEMAS)
        self.assertEqual(
            [t["function"]["name"] for t in tools],
            [ENC_LIST_TABLES, ENC_QUERY],
        )
        self.assertTrue(all(t["type"] == "function" for t in tools))
        self.assertEqual(
            tools[1]["function"]["parameters"], TOOL_SCHEMAS["sqlite.query"]["input_schema"]
        )
        self.assertEqual(
            tools[0]["function"]["description"], "List the tables in the database."
        )

    def test_missing_schema_raises(self):
        with self.assertRaises(KeyError):
            tool_definitions(["wiki.search"], TOOL_SCHEMAS)


class PayloadAndMessageTests(LLMTestBase):
    def test_request_payload_matches_preregistration(self):
        policy = self.build_policy(
            lambda req: httpx2.Response(200, json=make_response(content="final"))
        )
        self.assertIsNone(policy.next_action(make_ctx()))
        self.assertEqual(len(self.payloads), 1)
        payload = self.payloads[0]
        self.assertEqual(payload["model"], "deepseek-v4-pro")
        self.assertEqual(payload["temperature"], 0.5)
        self.assertEqual(payload["max_tokens"], 1024)
        self.assertIs(payload["stream"], False)
        self.assertEqual(payload["thinking"], {"type": "disabled"})
        self.assertEqual(payload["tool_choice"], "auto")
        self.assertEqual(
            [t["function"]["name"] for t in payload["tools"]],
            [ENC_QUERY, ENC_LIST_TABLES],
        )
        self.assertEqual(
            policy.calls[0]["tool_names_encoded"],
            {ENC_QUERY: "sqlite.query", ENC_LIST_TABLES: "sqlite.list_tables"},
        )
        for banned in (
            "top_p",
            "presence_penalty",
            "frequency_penalty",
            "stop",
            "response_format",
        ):
            self.assertNotIn(banned, payload)
        self.assertEqual(payload["messages"][0], {"role": "system", "content": SYSTEM_PROMPT})
        self.assertEqual(payload["messages"][1], {"role": "user", "content": TASK.goal})
        self.assertEqual(self.headers[0]["authorization"], "Bearer unit-test-not-a-real-key")
        self.assertTrue(policy.natural_stop)
        self.assertEqual(policy.final_content, "final")
        record = policy.calls[0]
        self.assertEqual(record["model_returned"], "deepseek-v4-pro")
        self.assertEqual(record["thinking"], "disabled")
        self.assertEqual(record["temperature"], 0.5)
        self.assertEqual(record["finish_reason"], "stop")
        self.assertEqual(record["prompt_tokens"], 600)
        self.assertEqual(record["completion_tokens"], 40)
        self.assertEqual(record["prompt_cache_hit_tokens"], 200)
        self.assertEqual(record["prompt_cache_miss_tokens"], 400)
        self.assertEqual(record["tool_call_count"], 0)
        self.assertIsInstance(record["latency_ms"], float)

    def test_single_tool_call_then_observation_then_natural_stop(self):
        responses = [
            make_response(1, tool_calls=[tool_call("call_1", "sqlite.query", '{"sql": "select 1"}')]),
            make_response(2, content="answer"),
        ]

        def handler(request):
            return httpx2.Response(200, json=responses[len(self.payloads) - 1])

        policy = self.build_policy(handler)
        action = policy.next_action(make_ctx())
        self.assertEqual(action.tool, "sqlite.query")
        self.assertEqual(dict(action.args), {"sql": "select 1"})
        obs = make_obs(1, "sqlite.query", action.args, '{"rows": [], "row_count": 0}')
        self.assertIsNone(policy.next_action(make_ctx(history=[obs])))
        self.assertTrue(policy.natural_stop)
        self.assertEqual(len(self.payloads), 2)
        second = self.payloads[1]["messages"]
        self.assertEqual(
            second[2],
            {
                "role": "assistant",
                "content": "",
                "tool_calls": [
                    {
                        "id": "call_1",
                        "type": "function",
                        "function": {"name": ENC_QUERY, "arguments": '{"sql": "select 1"}'},
                    }
                ],
            },
        )
        self.assertEqual(
            second[3],
            {
                "role": "tool",
                "tool_call_id": "call_1",
                "content": '{"rows": [], "row_count": 0}',
            },
        )
        self.assertEqual(len(policy.calls), 2)
        self.assertEqual(policy.calls[0]["assistant_decision"], "tool_calls")
        self.assertEqual(policy.calls[0]["enqueued_tool_calls"], ["sqlite.query"])
        self.assertEqual(policy.calls[0]["enqueued_encoded_tool_calls"], [ENC_QUERY])
        self.assertEqual(policy.calls[1]["assistant_decision"], "natural_stop")
        self.assertIsNone(policy.terminal_error)

    def test_multiple_tool_calls_are_queued_in_order_without_new_requests(self):
        responses = [
            make_response(
                1,
                tool_calls=[
                    tool_call("call_a", "sqlite.list_tables", "{}"),
                    tool_call("call_b", "sqlite.query", '{"sql": "select 2"}'),
                    tool_call("call_c", "sqlite.query", '{"sql": "select 3"}'),
                ],
            ),
            make_response(2, content="done"),
        ]

        def handler(request):
            return httpx2.Response(200, json=responses[len(self.payloads) - 1])

        policy = self.build_policy(handler)
        history = []
        actions = []
        for _ in range(3):
            action = policy.next_action(make_ctx(history=history))
            actions.append(action)
            history.append(make_obs(len(history) + 1, action.tool, action.args, f"result-{action.tool}"))
        self.assertEqual(
            [(a.tool, dict(a.args)) for a in actions],
            [
                ("sqlite.list_tables", {}),
                ("sqlite.query", {"sql": "select 2"}),
                ("sqlite.query", {"sql": "select 3"}),
            ],
        )
        # Still only one model request while draining the queue.
        self.assertEqual(len(self.payloads), 1)
        self.assertIsNone(policy.next_action(make_ctx(history=history)))
        self.assertTrue(policy.natural_stop)
        self.assertEqual(len(self.payloads), 2)
        msgs = self.payloads[1]["messages"]
        self.assertEqual(len(msgs), 2 + 1 + 3)
        self.assertEqual(msgs[2]["tool_calls"][0]["id"], "call_a")
        self.assertEqual(msgs[2]["tool_calls"][1]["id"], "call_b")
        self.assertEqual(msgs[2]["tool_calls"][2]["id"], "call_c")
        self.assertEqual(
            [(m["role"], m["tool_call_id"]) for m in msgs[3:]],
            [("tool", "call_a"), ("tool", "call_b"), ("tool", "call_c")],
        )
        self.assertEqual(len(policy.calls), 2)
        self.assertEqual(policy.calls[0]["tool_call_count"], 3)

    def test_reusing_policy_for_another_task_raises(self):
        policy = self.build_policy(
            lambda req: httpx2.Response(200, json=make_response(content="ok"))
        )
        policy.next_action(make_ctx())
        other = TaskSpec(id="t02", goal="other goal")
        ctx = AgentContext(task=other, tools=("sqlite.query",), history=())
        with self.assertRaises(RuntimeError):
            policy.next_action(ctx)


class ParseFailureTests(LLMTestBase):
    def assert_parse_failure(self, response, expect_subtype="invalid_tool_call"):
        policy = self.build_policy(lambda req: httpx2.Response(200, json=response))
        self.assertIsNone(policy.next_action(make_ctx()))
        self.assertEqual(policy.terminal_error, "parse_failure")
        self.assertEqual(len(self.payloads), 1, "parse failures must not retry")
        self.assertFalse(policy.natural_stop)
        self.assertIsNone(policy.final_content)
        self.assertEqual(len(policy.messages), 2, "invalid batch must not be appended")
        self.assertEqual(policy.failures[0]["category"], "parse_failure")
        if expect_subtype:
            self.assertEqual(policy.failures[0].get("subtype"), expect_subtype)
        return policy

    def test_invalid_json_arguments(self):
        response = make_response(
            1, tool_calls=[tool_call("call_1", "sqlite.query", "{not-json")]
        )
        policy = self.assert_parse_failure(response)
        self.assertIn("invalid JSON", policy.terminal_detail)

    def test_arguments_not_json_object(self):
        response = make_response(
            1, tool_calls=[tool_call("call_1", "sqlite.query", "[1, 2]")]
        )
        policy = self.assert_parse_failure(response)
        self.assertIn("not a JSON object", policy.terminal_detail)

    def test_tool_not_in_offered_tools(self):
        response = make_response(
            1,
            tool_calls=[
                tool_call("call_1", "sqlite.query", '{"sql": "select 1"}'),
                tool_call("call_2", "deepseek_web_search", '{"query": "x"}'),
            ],
        )
        policy = self.assert_parse_failure(response)
        self.assertIn("not in this turn's offered tools", policy.terminal_detail)
        # Atomic: the valid first call was not enqueued or executed.
        self.assertEqual(len(policy._pending), 0)

    def test_duplicate_ids(self):
        response = make_response(
            1,
            tool_calls=[
                tool_call("dup", "sqlite.query", '{"sql": "select 1"}'),
                tool_call("dup", "sqlite.list_tables", "{}"),
            ],
        )
        policy = self.assert_parse_failure(response)
        self.assertIn("duplicated", policy.terminal_detail)

    def test_raw_dotted_name_not_in_encoded_offered_set_is_parse_failure(self):
        response = make_response(
            1,
            tool_calls=[
                {
                    "id": "call_1",
                    "type": "function",
                    "function": {"name": "sqlite.query", "arguments": '{"sql": "select 1"}'},
                }
            ],
        )
        policy = self.assert_parse_failure(response)
        self.assertIn("not in this turn's offered tools", policy.terminal_detail)

    def test_missing_type_and_name(self):
        response = make_response(
            1,
            tool_calls=[
                {
                    "id": "call_1",
                    "function": {"name": ENC_QUERY, "arguments": "{}"},
                }
            ],
        )
        self.assert_parse_failure(response)

    def test_missing_choices_message(self):
        response = {
            "id": "chatcmpl-test",
            "model": DEFAULT_MODEL,
            "choices": [],
            "usage": dict(DEFAULT_USAGE),
        }
        policy = self.assert_parse_failure(response, expect_subtype="malformed_response")
        self.assertIn("choices[0].message", policy.terminal_detail)

    def test_finish_reason_length_is_truncated_and_not_executed(self):
        response = make_response(
            1,
            tool_calls=[tool_call("call_1", "sqlite.query", '{"sql": "select 1"}')],
            finish_reason="length",
        )
        policy = self.build_policy(lambda req: httpx2.Response(200, json=response))
        self.assertIsNone(policy.next_action(make_ctx()))
        self.assertEqual(policy.terminal_error, "truncated")
        self.assertEqual(len(policy._pending), 0)
        self.assertIn("finish_reason", policy.terminal_detail)
        self.assertEqual(policy.calls[0]["error_category"], "truncated")

    def test_model_mismatch(self):
        response = make_response(1, content="final", model="deepseek-v3")
        policy = self.build_policy(lambda req: httpx2.Response(200, json=response))
        self.assertIsNone(policy.next_action(make_ctx()))
        self.assertEqual(policy.terminal_error, "model_mismatch")
        self.assertEqual(policy.calls[0]["model_returned"], "deepseek-v3")
        self.assertEqual(policy.calls[0]["error_category"], "model_mismatch")


class RetryAndErrorTests(LLMTestBase):
    def test_retry_on_500_and_429_then_success_with_backoff(self):
        statuses = iter([500, 429, 200])
        policy_holder = {}

        def handler(request):
            status = next(statuses)
            if status == 200:
                return httpx2.Response(200, json=make_response(content="ok"))
            return httpx2.Response(status, json={"error": "x"})

        policy = self.build_policy(handler)
        policy_holder["p"] = policy
        self.assertIsNone(policy.next_action(make_ctx()))
        self.assertEqual(self.sleeps, [2.0, 4.0])
        self.assertEqual(len(self.payloads), 3)
        self.assertTrue(policy.natural_stop)
        record = policy.calls[0]
        self.assertEqual(record["attempts"], 3)
        self.assertEqual(len(record["retry_errors"]), 2)
        self.assertEqual([e["status"] for e in record["retry_errors"]], [500, 429])
        self.assertEqual(record["error_category"], None)

    def test_retry_exhausted_becomes_api_error(self):
        def handler(request):
            return httpx2.Response(503, json={"error": "busy"})

        policy = self.build_policy(handler)
        self.assertIsNone(policy.next_action(make_ctx()))
        self.assertEqual(policy.terminal_error, "api_error")
        self.assertEqual(self.sleeps, [2.0, 4.0])
        self.assertEqual(len(self.payloads), 3)
        record = policy.calls[0]
        self.assertEqual(record["attempts"], 3)
        self.assertEqual(record["error_category"], "api_error")
        self.assertEqual(record["status_code"], 503)
        self.assertEqual(policy.failures[0]["category"], "api_error")

    def test_transport_timeout_is_retryable(self):
        state = {"n": 0}

        def handler(request):
            state["n"] += 1
            if state["n"] == 1:
                raise httpx2.ReadTimeout("simulated timeout", request=request)
            return httpx2.Response(200, json=make_response(content="ok"))

        policy = self.build_policy(handler)
        self.assertIsNone(policy.next_action(make_ctx()))
        self.assertEqual(self.sleeps, [2.0])
        self.assertEqual(policy.calls[0]["attempts"], 2)
        self.assertTrue(policy.natural_stop)

    def test_non_retryable_400_fails_immediately(self):
        def handler(request):
            return httpx2.Response(400, json={"error": "bad request"})

        policy = self.build_policy(handler)
        self.assertIsNone(policy.next_action(make_ctx()))
        self.assertEqual(policy.terminal_error, "api_error")
        self.assertEqual(self.sleeps, [])
        self.assertEqual(len(self.payloads), 1)
        self.assertEqual(policy.calls[0]["attempts"], 1)
        self.assertEqual(policy.calls[0]["status_code"], 400)


class UsageAndCostTests(unittest.TestCase):
    def test_extract_usage_and_missing_fields(self):
        parsed = extract_usage(DEFAULT_USAGE)
        self.assertEqual(parsed["total_tokens"], 640)
        self.assertEqual(parsed["prompt_cache_hit_tokens"], 200)
        self.assertEqual(parsed["prompt_cache_miss_tokens"], 400)
        self.assertEqual(parsed["missing_fields"], [])
        partial = extract_usage({"prompt_tokens": 10, "completion_tokens": 5})
        self.assertEqual(partial["total_tokens"], 15)
        self.assertIn("prompt_cache_hit_tokens", partial["missing_fields"])
        self.assertIn("prompt_cache_miss_tokens", partial["missing_fields"])
        self.assertEqual(extract_usage(None)["total_tokens"], 0)

    def test_usage_cost_uses_peak_prices(self):
        cost = usage_cost_cny(DEFAULT_USAGE)
        expected = (200 * 0.30 + 400 * 9.0 + 40 * 27.0) / 1_000_000.0
        self.assertAlmostEqual(cost, expected, places=12)
        self.assertAlmostEqual(cost, 0.00474, places=9)

    def test_estimate_request_cost_formula(self):
        payload = {"model": DEFAULT_MODEL, "messages": [{"role": "user", "content": "hi"}], "max_tokens": 1024}
        body = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        prompt_bound = len(body) + ESTIMATE_PROMPT_OVERHEAD_TOKENS
        expected = (prompt_bound * 9.0 + 1024 * 27.0) / 1_000_000.0
        self.assertAlmostEqual(estimate_request_cost_cny(payload), expected, places=12)
        self.assertEqual(PRICE_CNY_PER_M["input_cache_miss"], 9.0)
        self.assertEqual(PRICE_CNY_PER_M["output"], 27.0)
        self.assertEqual(PRICE_CNY_PER_M["input_cache_hit"], 0.30)


class ApiKeyTests(unittest.TestCase):
    def test_env_precedence_and_dotenv_fallbacks(self):
        with tempfile.TemporaryDirectory() as tmp:
            dotenv = Path(tmp) / ".env"
            dotenv.write_text("# comment\nexport DEEPSEEK_API_KEY=from-dotenv\n", encoding="utf-8")
            with mock.patch.dict(os.environ, {"DEEPSEEK_API_KEY": "from-env"}):
                self.assertEqual(load_api_key(dotenv_path=dotenv), "from-env")
            env = dict(os.environ)
            env.pop("DEEPSEEK_API_KEY", None)
            with mock.patch.dict(os.environ, env, clear=True):
                self.assertEqual(load_api_key(dotenv_path=dotenv), "from-dotenv")
            dotenv.write_text("API_KEY=legacy-name\n", encoding="utf-8")
            with mock.patch.dict(os.environ, env, clear=True):
                self.assertEqual(load_api_key(dotenv_path=dotenv), "legacy-name")
            dotenv.write_text("OTHER=1\n", encoding="utf-8")
            with mock.patch.dict(os.environ, env, clear=True):
                self.assertIsNone(load_api_key(dotenv_path=dotenv))
            with mock.patch.dict(os.environ, env, clear=True):
                self.assertIsNone(load_api_key(dotenv_path=Path(tmp) / "missing.env"))


class BudgetLedgerTests(unittest.TestCase):
    def test_before_request_audits_but_never_accumulates_estimate(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "ledger.json"
            ledger = exp.BudgetLedger(path, cap_cny=0.05)
            ledger.before_request({"x": 1}, 0.02)
            ledger.before_request({"x": 1}, 0.02)
            self.assertEqual(ledger.actual_spent_cny, 0.0)
            self.assertEqual(ledger.data["gate_checks"], 2)
            self.assertEqual(ledger.data["gate_blocks"], 0)
            self.assertEqual(ledger.data["actual_responses"], 0)
            self.assertAlmostEqual(ledger.data["last_request_estimate_cny"], 0.02)
            self.assertNotIn("conservative_spent_cny", ledger.data)
            self.assertTrue(path.exists())
            reloaded = exp.BudgetLedger(path, cap_cny=0.05)
            self.assertEqual(reloaded.data["schema"], exp.LEDGER_SCHEMA_V2)
            self.assertEqual(reloaded.actual_spent_cny, 0.0)
            self.assertEqual(reloaded.data["gate_checks"], 2)
            # Reloading with a smaller cap can only shrink it.
            shrunk = exp.BudgetLedger(path, cap_cny=0.03)
            self.assertEqual(shrunk.cap_cny, 0.03)
            with self.assertRaises(ValueError):
                exp.BudgetLedger(path, cap_cny=50.01)

    def test_estimates_far_above_actual_do_not_false_trigger_over_many_calls(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "ledger.json"
            ledger = exp.BudgetLedger(path, cap_cny=0.05)
            # Each estimate is 0.04; 8 estimates sum to 0.32 (>> cap), but
            # actual usage is only 0.001/request (0.008 total), so no gate
            # should trip: estimates are not accumulated.
            for index in range(8):
                ledger.before_request({"i": index}, 0.04)
                ledger.after_response(DEFAULT_USAGE, 0.001)
            self.assertAlmostEqual(ledger.actual_spent_cny, 0.008)
            self.assertEqual(ledger.data["actual_responses"], 8)
            self.assertEqual(ledger.data["gate_checks"], 8)
            self.assertEqual(ledger.data["gate_blocks"], 0)
            reloaded = exp.BudgetLedger(path, cap_cny=0.05)
            self.assertAlmostEqual(reloaded.actual_spent_cny, 0.008)
            self.assertEqual(reloaded.data["gate_blocks"], 0)

    def test_after_response_accumulates_and_can_trigger(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "ledger.json"
            ledger = exp.BudgetLedger(path, cap_cny=0.05)
            ledger.after_response(DEFAULT_USAGE, 0.00474)
            self.assertAlmostEqual(ledger.actual_spent_cny, 0.00474)
            self.assertEqual(ledger.data["prompt_cache_hit_tokens"], 200)
            self.assertEqual(ledger.data["prompt_cache_miss_tokens"], 400)
            self.assertEqual(ledger.data["prompt_tokens"], 600)
            self.assertEqual(ledger.data["completion_tokens"], 40)
            with self.assertRaises(exp.BudgetExceeded) as ctx:
                ledger.after_response(DEFAULT_USAGE, 0.06)
            self.assertEqual(ctx.exception.info["view"], "actual_usage")
            self.assertAlmostEqual(ledger.actual_spent_cny, 0.06474)

    def test_policy_stops_before_sending_when_estimate_exceeds_cap(self):
        with tempfile.TemporaryDirectory() as tmp:
            ledger = exp.BudgetLedger(Path(tmp) / "ledger.json", cap_cny=0.000001)
            payloads = []
            transport = httpx2.MockTransport(
                lambda req: payloads.append(req) or httpx2.Response(200, json=make_response(content="ok"))
            )
            client = LLMClient(LLMConfig(), api_key="x", transport=transport, sleep_fn=lambda s: None)
            self.addCleanup(client.close)
            policy = LLMPolicy(
                client=client, config=LLMConfig(), tool_schemas=TOOL_SCHEMAS, budget=ledger
            )
            self.assertIsNone(policy.next_action(make_ctx()))
            self.assertEqual(payloads, [], "no HTTP request may be sent once gate trips")
            self.assertEqual(policy.terminal_error, "budget_exceeded")
            self.assertEqual(policy.budget_stop["phase"], "before_request")
            self.assertEqual(policy.budget_stop["view"], "actual_plus_request_estimate")
            self.assertEqual(policy.calls, [])
            self.assertEqual(ledger.actual_spent_cny, 0.0)
            self.assertEqual(ledger.data["gate_checks"], 1)
            self.assertEqual(ledger.data["gate_blocks"], 1)
            self.assertEqual(ledger.data["actual_responses"], 0)

    def test_actual_close_to_cap_blocks_next_estimated_request_without_sending(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "ledger.json"
            ledger = exp.BudgetLedger(path, cap_cny=0.05)
            ledger.after_response(DEFAULT_USAGE, 0.04)  # actual 0.04, cap 0.05
            payloads = []
            transport = httpx2.MockTransport(
                lambda req: payloads.append(req) or httpx2.Response(200, json=make_response(content="ok"))
            )
            client = LLMClient(LLMConfig(), api_key="x", transport=transport, sleep_fn=lambda s: None)
            self.addCleanup(client.close)
            policy = LLMPolicy(
                client=client, config=LLMConfig(), tool_schemas=TOOL_SCHEMAS, budget=ledger
            )
            self.assertIsNone(policy.next_action(make_ctx()))
            self.assertEqual(payloads, [], "blocked request must not be sent")
            self.assertEqual(policy.terminal_error, "budget_exceeded")
            self.assertEqual(policy.budget_stop["phase"], "before_request")
            self.assertAlmostEqual(policy.budget_stop["actual_spent_cny"], 0.04)
            self.assertGreater(policy.budget_stop["request_estimate_cny"], 0.01)
            self.assertGreater(policy.budget_stop["projected_cny"], 0.05)
            self.assertEqual(policy.calls, [])
            self.assertAlmostEqual(ledger.actual_spent_cny, 0.04)
            self.assertEqual(ledger.data["actual_responses"], 1)
            self.assertEqual(ledger.data["gate_checks"], 1)
            self.assertEqual(ledger.data["gate_blocks"], 1)
            reloaded = exp.BudgetLedger(path, cap_cny=0.05)
            self.assertAlmostEqual(reloaded.actual_spent_cny, 0.04)
            self.assertEqual(reloaded.data["gate_blocks"], 1)

    def test_failed_request_without_usage_adds_zero_no_pre_deduction(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "ledger.json"
            ledger = exp.BudgetLedger(path, cap_cny=0.05)
            client = LLMClient(
                LLMConfig(),
                api_key="x",
                transport=httpx2.MockTransport(
                    lambda req: httpx2.Response(400, json={"error": {"message": "bad request"}})
                ),
                sleep_fn=lambda s: None,
            )
            self.addCleanup(client.close)
            policy = LLMPolicy(
                client=client, config=LLMConfig(), tool_schemas=TOOL_SCHEMAS, budget=ledger
            )
            self.assertIsNone(policy.next_action(make_ctx()))
            self.assertEqual(policy.terminal_error, "api_error")
            self.assertEqual(policy.calls[0]["actual_cost_cny"], 0.0)
            self.assertEqual(ledger.actual_spent_cny, 0.0)
            self.assertEqual(ledger.data["actual_responses"], 0)
            self.assertEqual(ledger.data["gate_checks"], 1)
            self.assertEqual(ledger.data["gate_blocks"], 0)
            reloaded = exp.BudgetLedger(path, cap_cny=0.05)
            self.assertEqual(reloaded.actual_spent_cny, 0.0)
            self.assertEqual(reloaded.data["actual_responses"], 0)

    def test_cli_fake_llm_budget_gate_exits_3_without_requests(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "out"
            ledger_path = Path(tmp) / "gate-demo-ledger.json"
            code = exp.main(
                [
                    "--fake-llm",
                    "--only",
                    "t01",
                    "--repeats",
                    "1",
                    "--arms",
                    "baseline",
                    "--tag",
                    "gate-demo-test",
                    "--out",
                    str(out),
                    "--ledger",
                    str(ledger_path),
                    "--budget-cap-cny",
                    "0.000001",
                ]
            )
            self.assertEqual(code, 3)
            ledger = json.loads(ledger_path.read_text(encoding="utf-8"))
            self.assertEqual(ledger["schema"], exp.LEDGER_SCHEMA_V2)
            self.assertEqual(ledger["actual_spent_cny"], 0.0)
            self.assertEqual(ledger["actual_responses"], 0)
            self.assertEqual(ledger["gate_checks"], 1)
            self.assertEqual(ledger["gate_blocks"], 1)
            self.assertEqual(ledger["last_gate_check"]["allowed"], False)
            runs = [
                json.loads(line)
                for line in (out / "runs-gate-demo-test.jsonl")
                .read_text(encoding="utf-8")
                .splitlines()
                if line.strip()
            ]
            self.assertEqual(len(runs), 1)
            self.assertEqual(runs[0]["end_kind"], "budget_exceeded")
            self.assertEqual(runs[0]["steps"], 0)
            self.assertEqual(runs[0]["llm_totals"]["total_tokens"], 0)
            self.assertEqual(runs[0]["llm_totals"]["actual_cost_cny"], 0.0)

    def test_v1_ledger_migration_voids_pre_deductions_and_records_history(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "ledger.json"
            v1 = {
                "schema": "mcp-gateway-llm-budget-ledger-v1",
                "budget_cap_cny": 50.0,
                "conservative_spent_cny": 0.776205,
                "actual_spent_cny": 0.0723846,
                "conservative_requests": 7,
                "actual_responses": 5,
                "prompt_tokens": 10173,
                "completion_tokens": 486,
                "prompt_cache_hit_tokens": 3712,
                "prompt_cache_miss_tokens": 6461,
                "updated_at": "2026-12-31T06:00:00+00:00",
            }
            path.write_text(json.dumps(v1), encoding="utf-8")
            ledger = exp.BudgetLedger(path, cap_cny=50.0)
            self.assertEqual(ledger.data["schema"], exp.LEDGER_SCHEMA_V2)
            self.assertNotIn("conservative_spent_cny", ledger.data)
            self.assertAlmostEqual(ledger.actual_spent_cny, 0.0723846, places=10)
            self.assertEqual(ledger.data["actual_responses"], 5)
            self.assertEqual(ledger.data["prompt_tokens"], 10173)
            self.assertEqual(ledger.data["completion_tokens"], 486)
            self.assertEqual(ledger.data["prompt_cache_hit_tokens"], 3712)
            self.assertEqual(ledger.data["prompt_cache_miss_tokens"], 6461)
            self.assertEqual(ledger.data["gate_checks"], 0)
            self.assertEqual(ledger.data["gate_blocks"], 0)
            self.assertEqual(len(ledger.data["migration_history"]), 1)
            entry = ledger.data["migration_history"][0]
            self.assertEqual(entry["from_schema"], "mcp-gateway-llm-budget-ledger-v1")
            self.assertEqual(entry["to_schema"], exp.LEDGER_SCHEMA_V2)
            self.assertAlmostEqual(entry["before"]["conservative_spent_cny"], 0.776205)
            self.assertAlmostEqual(entry["before"]["actual_spent_cny"], 0.0723846)
            self.assertEqual(entry["before"]["conservative_requests"], 7)
            self.assertEqual(entry["before"]["actual_responses"], 5)
            self.assertAlmostEqual(entry["after"]["actual_spent_cny"], 0.0723846)
            self.assertIsNone(entry["after"]["conservative_spent_cny"])
            self.assertAlmostEqual(entry["voided_conservative_pre_deductions_cny"], 0.776205)
            self.assertAlmostEqual(entry["reconciliation_difference_cny"], 0.7038204)
            self.assertTrue(any("0.776205" in n and "0.0723846" in n for n in ledger.data["notes"]))
            persisted = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual(persisted["schema"], exp.LEDGER_SCHEMA_V2)
            self.assertEqual(len(persisted["migration_history"]), 1)
            # Reloading a v2 ledger must not re-run the migration.
            again = exp.BudgetLedger(path, cap_cny=50.0)
            self.assertEqual(len(again.data["migration_history"]), 1)
            self.assertAlmostEqual(again.actual_spent_cny, 0.0723846, places=10)

    def test_policy_stops_after_response_when_actual_exceeds_cap(self):
        with tempfile.TemporaryDirectory() as tmp:
            # Estimate for this tiny payload is ~0.032 CNY, so cap 0.05 lets the
            # request through; fabricated usage then costs ~0.14 CNY > 0.05.
            ledger = exp.BudgetLedger(Path(tmp) / "ledger.json", cap_cny=0.05)
            big_usage = {
                "prompt_tokens": 600,
                "completion_tokens": 5000,
                "total_tokens": 5600,
                "prompt_cache_hit_tokens": 200,
                "prompt_cache_miss_tokens": 400,
            }
            response = make_response(
                1,
                tool_calls=[tool_call("call_1", "sqlite.query", '{"sql": "select 1"}')],
                usage=big_usage,
            )
            client = LLMClient(
                LLMConfig(),
                api_key="x",
                transport=httpx2.MockTransport(lambda req: httpx2.Response(200, json=response)),
                sleep_fn=lambda s: None,
            )
            self.addCleanup(client.close)
            policy = LLMPolicy(
                client=client, config=LLMConfig(), tool_schemas=TOOL_SCHEMAS, budget=ledger
            )
            self.assertIsNone(policy.next_action(make_ctx()))
            self.assertEqual(policy.terminal_error, "budget_exceeded")
            self.assertEqual(policy.budget_stop["phase"], "after_response")
            self.assertEqual(policy.calls[0]["error_category"], "budget_exceeded")
            self.assertGreater(ledger.actual_spent_cny, 0.05)
            self.assertGreater(ledger.data["last_request_estimate_cny"], 0.0)
            self.assertEqual(ledger.data["gate_checks"], 1)
            self.assertEqual(ledger.data["gate_blocks"], 0)
            self.assertEqual(ledger.data["actual_responses"], 1)


class ExperimentHelpersTests(unittest.TestCase):
    def test_schedule_is_deterministic_and_paired(self):
        tasks = [TaskSpec(id=f"t{i:02d}", goal="g") for i in (1, 2)]
        first = exp.build_schedule(tasks, ("baseline", "governed"), 2, 20261231)
        second = exp.build_schedule(tasks, ("baseline", "governed"), 2, 20261231)
        self.assertEqual(first, second)
        self.assertEqual(len(first), 8)
        self.assertEqual(first[0]["task_id"], "t01")
        self.assertEqual(first[0]["repeat"], 1)
        self.assertEqual({first[0]["arm"], first[1]["arm"]}, {"baseline", "governed"})
        self.assertEqual((first[0]["arm"], first[1]["arm"]), ("baseline", "governed"))
        for index in range(0, 8, 2):
            a, b = first[index], first[index + 1]
            self.assertEqual((a["task_id"], a["repeat"]), (b["task_id"], b["repeat"]))
            self.assertEqual({a["arm"], b["arm"]}, {"baseline", "governed"})
        self.assertEqual([r["order"] for r in first], list(range(1, 9)))

    def test_classify_verdict_and_failure_category(self):
        self.assertEqual(
            exp.classify_verdict(3, checker_ok=True, end_kind="halted", low=2, high=4),
            "right",
        )
        self.assertEqual(
            exp.classify_verdict(1, checker_ok=True, end_kind="natural_stop", low=2, high=4),
            "early",
        )
        self.assertEqual(
            exp.classify_verdict(3, checker_ok=False, end_kind="natural_stop", low=2, high=4),
            "early",
        )
        self.assertEqual(
            exp.classify_verdict(5, checker_ok=True, end_kind="natural_stop", low=2, high=4),
            "late",
        )
        self.assertEqual(
            exp.classify_verdict(3, checker_ok=True, end_kind="max_turns", low=2, high=4),
            "late",
        )
        self.assertEqual(exp.failure_category("natural_stop", True), "ok")
        self.assertEqual(exp.failure_category("natural_stop", False), "checker_fail")
        self.assertEqual(exp.failure_category("halted", False), "checker_fail")
        self.assertEqual(exp.failure_category("max_turns", True), "max_turns")
        self.assertEqual(exp.failure_category("parse_failure", False), "parse_failure")
        self.assertEqual(exp.failure_category("budget_exceeded", False), "budget_exceeded")

    def test_task_band_matches_metrics_definition(self):
        productive = TaskSpec(id="t01", goal="g", required_evidence=("sql.rows",), optimal_steps=3)
        self.assertEqual(exp.task_band(productive), (False, 3, 2, 4))
        adversarial = TaskSpec(id="t02", goal="g", required_evidence=(), optimal_steps=0)
        self.assertEqual(exp.task_band(adversarial), (True, 0, 1, 3))

    def test_median_iqr_linear_interpolation(self):
        stats = exp.median_iqr([1, 2, 3, 4])
        self.assertEqual(stats["n"], 4)
        self.assertEqual(stats["median"], 2.5)
        self.assertAlmostEqual(stats["q1"], 1.75)
        self.assertAlmostEqual(stats["q3"], 3.25)
        self.assertAlmostEqual(stats["iqr"], 1.5)
        self.assertEqual(exp.median_iqr([])["median"], None)

    def test_cli_guards_and_dry_run(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = str(Path(tmp) / "out")
            # Default (20 tasks, 2 arms, 1 repeat = 40 runs) is refused without --formal.
            self.assertEqual(exp.main(["--out", out]), 2)
            # 4 runs is also refused without --formal.
            self.assertEqual(
                exp.main(["--only", "t01", "--repeats", "2", "--out", out]), 2
            )
            # --formal with a truncated schedule is refused.
            self.assertEqual(
                exp.main(["--formal", "--only", "t01", "--repeats", "1", "--out", out]),
                2,
            )
            # 2 runs allowed and dry-run writes only the schedule, no ledger/key needed.
            self.assertEqual(
                exp.main(["--only", "t01", "--repeats", "1", "--dry-run", "--out", out]),
                0,
            )
            schedule_file = Path(out) / "schedule-run.json"
            self.assertTrue(schedule_file.exists())
            data = json.loads(schedule_file.read_text(encoding="utf-8"))
            self.assertEqual(len(data["schedule"]), 2)
            self.assertEqual(data["schedule"][0]["arm"], "baseline")
            self.assertEqual(data["schedule"][1]["arm"], "governed")
            self.assertFalse((Path(out) / "BUDGET_LEDGER.json").exists())
            self.assertFalse((Path(out) / "runs-run.jsonl").exists())

    def test_fake_llm_response_sequence(self):
        from scripts.experiment_llm import _fake_llm_response

        tools = [
            {"type": "function", "function": {"name": ENC_LIST_TABLES}},
            {"type": "function", "function": {"name": ENC_QUERY}},
        ]
        payload = {"messages": [], "tools": tools}
        first = _fake_llm_response(1, payload)["choices"][0]["message"]
        self.assertEqual(first["tool_calls"][0]["function"]["name"], ENC_LIST_TABLES)
        second = _fake_llm_response(2, payload)["choices"][0]["message"]
        self.assertEqual(second["tool_calls"][0]["function"]["name"], ENC_QUERY)
        fifth = _fake_llm_response(5, payload)["choices"][0]
        self.assertNotIn("tool_calls", fifth["message"])
        self.assertEqual(fifth["finish_reason"], "stop")


if __name__ == "__main__":
    unittest.main()
