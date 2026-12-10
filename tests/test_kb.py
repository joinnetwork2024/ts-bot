"""Tests for the KB retrieval tool (review round 2 batch 2). Stdlib only.

Run from the repo root:  python3 -m unittest discover -s tests -v
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "app", "agent"))

from kb import format_chunks, resolve_kb_id, resolve_kb_region, retrieve_from_kb

# Test-only KB id. The real id lives in TSBOT_KB_ID, never in the repo.
KB_ID = "TESTKB123"


def _result(text, uri="s3://corpus-bucket/01-dx-failure.md", score=0.87):
    return {
        "content": {"text": text},
        "location": {"s3Location": {"uri": uri}},
        "score": score,
    }


class FakeKBClient:
    """Stand-in for the bedrock-agent-runtime client."""

    def __init__(self, results=None, error=None):
        self.results = results if results is not None else []
        self.error = error
        self.calls = []

    def retrieve(self, **kwargs):
        self.calls.append(kwargs)
        if self.error is not None:
            raise self.error
        return {"retrievalResults": self.results}


class TestRetrieveFromKb(unittest.TestCase):
    def setUp(self):
        self._old_kb_id = os.environ.get("TSBOT_KB_ID")
        os.environ["TSBOT_KB_ID"] = KB_ID

    def tearDown(self):
        if self._old_kb_id is None:
            os.environ.pop("TSBOT_KB_ID", None)
        else:
            os.environ["TSBOT_KB_ID"] = self._old_kb_id

    def test_missing_kb_id_raises_clear_error(self):
        os.environ.pop("TSBOT_KB_ID", None)
        client = FakeKBClient()
        with self.assertRaises(ValueError):
            retrieve_from_kb("dx", client=client)
        self.assertEqual(client.calls, [])
    def test_calls_retrieve_with_kb_id_query_and_top_k(self):
        client = FakeKBClient(results=[_result("dx failed")])
        retrieve_from_kb("Direct Connect down", client=client)
        self.assertEqual(len(client.calls), 1)
        call = client.calls[0]
        self.assertEqual(call["knowledgeBaseId"], KB_ID)
        self.assertEqual(call["retrievalQuery"], {"text": "Direct Connect down"})
        self.assertEqual(
            call["retrievalConfiguration"]["vectorSearchConfiguration"][
                "numberOfResults"
            ],
            5,
        )

    def test_custom_top_k_is_passed_through(self):
        client = FakeKBClient()
        retrieve_from_kb("vpc", top_k=3, client=client)
        self.assertEqual(
            client.calls[0]["retrievalConfiguration"]["vectorSearchConfiguration"][
                "numberOfResults"
            ],
            3,
        )

    def test_kb_id_override_is_respected(self):
        client = FakeKBClient()
        retrieve_from_kb("vpc", client=client, kb_id="OTHER123")
        self.assertEqual(client.calls[0]["knowledgeBaseId"], "OTHER123")

    def test_maps_results_to_text_source_score(self):
        client = FakeKBClient(
            results=[_result("first", score=0.9), _result("second", score=0.4)]
        )
        chunks = retrieve_from_kb("dx", client=client)
        self.assertEqual(len(chunks), 2)
        self.assertEqual(chunks[0]["text"], "first")
        self.assertEqual(
            chunks[0]["source"], "s3://corpus-bucket/01-dx-failure.md"
        )
        self.assertEqual(chunks[0]["score"], 0.9)
        self.assertEqual(chunks[1]["score"], 0.4)

    def test_empty_results_returns_empty_list(self):
        client = FakeKBClient(results=[])
        self.assertEqual(retrieve_from_kb("nothing matches", client=client), [])

    def test_missing_fields_do_not_crash(self):
        client = FakeKBClient(results=[{}])
        chunks = retrieve_from_kb("x", client=client)
        self.assertEqual(chunks, [{"text": "", "source": "", "score": 0.0}])

    def test_client_error_propagates_for_the_tool_wrapper(self):
        client = FakeKBClient(error=RuntimeError("AccessDenied"))
        with self.assertRaises(RuntimeError):
            retrieve_from_kb("dx", client=client)


class TestResolveKbIdAndRegion(unittest.TestCase):
    def test_missing_kb_id_returns_none(self):
        old = os.environ.pop("TSBOT_KB_ID", None)
        try:
            self.assertIsNone(resolve_kb_id())
        finally:
            if old is not None:
                os.environ["TSBOT_KB_ID"] = old

    def test_env_kb_id_override(self):
        os.environ["TSBOT_KB_ID"] = "OVERRIDE1"
        try:
            self.assertEqual(resolve_kb_id(), "OVERRIDE1")
        finally:
            del os.environ["TSBOT_KB_ID"]

    def test_default_region(self):
        old_region = os.environ.pop("AWS_REGION", None)
        old_kb_region = os.environ.pop("TSBOT_KB_REGION", None)
        try:
            self.assertEqual(resolve_kb_region(), "us-east-1")
        finally:
            if old_region is not None:
                os.environ["AWS_REGION"] = old_region
            if old_kb_region is not None:
                os.environ["TSBOT_KB_REGION"] = old_kb_region

    def test_aws_region_used_when_set(self):
        os.environ["AWS_REGION"] = "eu-west-2"
        old_kb_region = os.environ.pop("TSBOT_KB_REGION", None)
        try:
            self.assertEqual(resolve_kb_region(), "eu-west-2")
        finally:
            del os.environ["AWS_REGION"]
            if old_kb_region is not None:
                os.environ["TSBOT_KB_REGION"] = old_kb_region

    def test_kb_region_env_wins_over_aws_region(self):
        os.environ["AWS_REGION"] = "eu-west-2"
        os.environ["TSBOT_KB_REGION"] = "us-west-2"
        try:
            self.assertEqual(resolve_kb_region(), "us-west-2")
        finally:
            del os.environ["AWS_REGION"]
            del os.environ["TSBOT_KB_REGION"]


class TestFormatChunks(unittest.TestCase):
    def test_empty_chunks_message(self):
        self.assertEqual(
            format_chunks([]),
            "No matching troubleshooting records found in the knowledge base.",
        )

    def test_chunks_render_text_source_and_score(self):
        out = format_chunks(
            [{"text": "dx failed", "source": "s3://b/01.md", "score": 0.87}]
        )
        self.assertIn("dx failed", out)
        self.assertIn("s3://b/01.md", out)
        self.assertIn("0.87", out)

    def test_unknown_source_when_missing(self):
        out = format_chunks([{"text": "t", "source": "", "score": 0.5}])
        self.assertIn("unknown", out)


if __name__ == "__main__":
    unittest.main()
