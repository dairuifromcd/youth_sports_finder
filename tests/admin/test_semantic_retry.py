"""Offline regressions for one-shot semantic truncation retry."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from scripts.v2 import semantic_api


ROOT = Path(__file__).resolve().parents[2]
OUTPUT = ROOT / "output"
CONTEXT = {
    "target": "Retry Fixture Juniors",
    "evaluationDate": "2026-12-11",
    "sources": [
        {
            "id": "fixture-source",
            "url": "https://fixture.example.test/club",
            "text": "Retry Fixture Juniors offer junior basketball teams.",
        }
    ],
    "links": [],
}
SOURCE_HASHES = {"fixture-source": "fixture-source-hash"}
INCOMPLETE_ANSWER = '{"status":"ok","claims":['
COMPLETE_ANSWER = {"status": "ok", "claims": []}


def completion(*, finish_reason, content, completion_tokens):
    return json.dumps(
        {
            "id": "chat-fixture",
            "object": "chat.completion",
            "created": 1_765_414_800,
            "model": "DeepSeek-V4.1-Flash-1017",
            "system_fingerprint": "fixture-revision",
            "choices": [
                {
                    "index": 0,
                    "message": {"role": "assistant", "content": content},
                    "finish_reason": finish_reason,
                }
            ],
            "usage": {
                "prompt_tokens": 100,
                "prompt_cache_hit_tokens": 20,
                "prompt_cache_miss_tokens": 80,
                "completion_tokens": completion_tokens,
                "completion_tokens_details": {"reasoning_tokens": 4},
            },
        }
    )


class SemanticTruncationRetryTests(unittest.TestCase):
    def setUp(self):
        OUTPUT.mkdir(exist_ok=True)
        self.storage = TemporaryDirectory(dir=OUTPUT, prefix="semantic-retry-test-")
        self.addCleanup(self.storage.cleanup)
        self.private = Path(self.storage.name) / "private"
        self.private.mkdir()

        no_network = patch(
            "socket.socket.connect",
            side_effect=AssertionError("network disabled"),
        )
        no_network.start()
        self.addCleanup(no_network.stop)

    def analyze(self, responses, *, request_limit=100, usd_limit=1.0, transfer_ok=True):
        settings = semantic_api.Settings(
            retry_truncated=True,
            max_tokens=2048,
            timeout=1,
        )
        with (
            patch.object(
                semantic_api.Settings,
                "budget",
                return_value=(self.private, request_limit, usd_limit),
            ),
            patch.object(
                semantic_api,
                "credential",
                return_value="offline-fixture-credential",
            ) as credential,
            patch.object(
                semantic_api,
                "invoke",
                side_effect=[(200, None, 0.1, response) for response in responses],
            ) as invoke,
            patch.object(semantic_api.time, "sleep"),
        ):
            result = semantic_api.analyze(
                CONTEXT,
                SOURCE_HASHES,
                settings,
                live=True,
                transfer_ok=transfer_ok,
            )
        return result, credential, invoke

    def attempt_records(self):
        return [
            json.loads(path.read_text())
            for path in sorted(self.private.glob("attempt-*.json"))
        ]

    def test_length_retry_uses_same_context_without_thinking_and_returns_complete_json(self):
        responses = [
            completion(
                finish_reason="length",
                content=INCOMPLETE_ANSWER,
                completion_tokens=20,
            ),
            completion(
                finish_reason="stop",
                content=json.dumps(COMPLETE_ANSWER),
                completion_tokens=8,
            ),
        ]

        (metadata, answer), credential, invoke = self.analyze(responses)

        self.assertEqual(metadata["status"], "live_ok")
        self.assertEqual(answer, COMPLETE_ANSWER)
        self.assertEqual(credential.call_count, 1)
        self.assertEqual(invoke.call_count, 2)

        first_payload = invoke.call_args_list[0].args[0]
        retry_payload = invoke.call_args_list[1].args[0]
        self.assertEqual(first_payload["thinking"], {"type": "enabled"})
        self.assertEqual(retry_payload["thinking"], {"type": "disabled"})
        self.assertNotIn("reasoning_effort", retry_payload)
        self.assertEqual(
            first_payload["messages"][1],
            retry_payload["messages"][1],
        )
        self.assertEqual(
            json.loads(retry_payload["messages"][1]["content"]),
            CONTEXT,
        )
        self.assertEqual(
            first_payload["max_tokens"],
            retry_payload["max_tokens"],
        )

        records = self.attempt_records()
        self.assertEqual(len(records), 2)
        self.assertEqual(records[0]["status"], "truncated")
        self.assertEqual(records[0]["finishReason"], "length")
        self.assertEqual(records[0]["usage"]["outputTokens"], 20)
        self.assertEqual(records[1]["status"], "ok")
        self.assertEqual(records[1]["finishReason"], "stop")
        self.assertEqual(records[1]["usage"]["outputTokens"], 8)
        self.assertEqual(len(metadata["attempts"]), 2)
        self.assertEqual(metadata["attempts"][0]["finishReason"], "length")
        self.assertEqual(metadata["attempts"][1]["finishReason"], "stop")
        self.assertTrue(
            all("answer" not in attempt for attempt in metadata["attempts"])
        )

    def test_exhausted_one_request_budget_does_not_replay_truncated_response(self):
        responses = [
            completion(
                finish_reason="length",
                content=INCOMPLETE_ANSWER,
                completion_tokens=20,
            )
        ]

        (metadata, answer), _, invoke = self.analyze(
            responses,
            request_limit=1,
        )

        self.assertEqual(metadata["status"], "budget_limit")
        self.assertIsNone(answer)
        self.assertEqual(invoke.call_count, 1)
        records = self.attempt_records()
        self.assertEqual(len(records), 1)
        self.assertEqual(records[0]["status"], "truncated")
        self.assertEqual(records[0]["finishReason"], "length")
        self.assertEqual(len(metadata["attempts"]), 1)

    def test_unapproved_transfer_does_not_attempt_or_retry(self):
        (metadata, answer), credential, invoke = self.analyze(
            [],
            transfer_ok=False,
        )

        self.assertEqual(metadata["status"], "transfer_not_approved")
        self.assertIsNone(answer)
        self.assertEqual(credential.call_count, 0)
        self.assertEqual(invoke.call_count, 0)
        self.assertEqual(self.attempt_records(), [])


if __name__ == "__main__":
    unittest.main()
