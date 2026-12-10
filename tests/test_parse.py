"""Tests for parse_payload (review round 1). Stdlib only.

Run from the repo root:  python3 -m unittest discover -s tests -v
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "app", "agent"))

from parse import parse_payload


def _msg(role="user", text="hello"):
    return {"role": role, "content": [{"text": text}]}


def _tool_use_msg():
    return {"role": "assistant", "content": [{"toolUse": {"toolUseId": "1", "name": "x", "input": {}}}]}

class TestParsePayload(unittest.TestCase):
    def test_plain_prompt(self):
        prompt, actor = parse_payload({"prompt": "hi"})
        self.assertEqual(prompt, "hi")
        self.assertEqual(actor, "default")

    def test_actor_id(self):
        _, actor = parse_payload({"prompt": "hi", "actorId": "user-1"})
        self.assertEqual(actor, "user-1")

    def test_empty_actor_id_defaults(self):
        _, actor = parse_payload({"prompt": "hi", "actorId": ""})
        self.assertEqual(actor, "default")

    def test_messages_take_precedence(self):
        messages, _ = parse_payload({"prompt": "ignored", "messages": [_msg()]})
        self.assertEqual(messages, [_msg()])

    def test_trailing_tool_use_stripped(self):
        messages, _ = parse_payload({"messages": [_msg(), _tool_use_msg()]})
        self.assertEqual(messages, [_msg()])

    def test_all_tool_use_messages_rejected(self):
        with self.assertRaises(ValueError):
            parse_payload({"messages": [_tool_use_msg()]})

    def test_empty_prompt_rejected(self):
        for bad in ("", "   ", "\n\t"):
            with self.assertRaises(ValueError, msg=repr(bad)):
                parse_payload({"prompt": bad})

    def test_empty_messages_rejected(self):
        with self.assertRaises(ValueError):
            parse_payload({"messages": []})

    def test_empty_content_block_rejected(self):
        with self.assertRaises(ValueError):
            parse_payload({"messages": [{"role": "user", "content": []}]})

    def test_non_dict_payload(self):
        with self.assertRaises(ValueError):
            parse_payload("hello")

    def test_non_string_prompt(self):
        with self.assertRaises(ValueError):
            parse_payload({"prompt": 42})

    def test_non_string_actor_id(self):
        with self.assertRaises(ValueError):
            parse_payload({"prompt": "hi", "actorId": 7})

    def test_messages_not_a_list(self):
        with self.assertRaises(ValueError):
            parse_payload({"messages": "nope"})

    def test_message_not_an_object(self):
        with self.assertRaises(ValueError):
            parse_payload({"messages": ["nope"]})

    def test_content_not_a_list(self):
        with self.assertRaises(ValueError):
            parse_payload({"messages": [{"role": "user", "content": "nope"}]})


if __name__ == "__main__":
    unittest.main()
