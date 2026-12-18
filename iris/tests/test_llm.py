"""Shared model-call helpers, without any API call."""
import asyncio
import unittest

from iris.llm import parse_json, respond


class LLMTests(unittest.TestCase):
    def test_parse_json_accepts_plain_and_fenced(self):
        self.assertEqual(parse_json('{"items": []}'), {"items": []})
        self.assertEqual(parse_json('```json\n{"items": [1]}\n```'), {"items": [1]})
        with self.assertRaises(ValueError):
            parse_json("not json")

    def test_respond_never_stores_and_rejects_incomplete(self):
        sent = []

        async def send(path, payload, timeout):
            sent.append(payload)
            return {"status": "completed", "output": [{"content": [{"type": "output_text", "text": " hi "}]}],
                    "usage": {"input_tokens": 3}}

        text, usage = asyncio.run(respond(model="m", input_data=[], timeout=5, send=send))
        self.assertEqual((text, usage), ("hi", {"input_tokens": 3}))
        self.assertFalse(sent[0]["store"])

        async def incomplete(path, payload, timeout):
            return {"status": "incomplete"}
        with self.assertRaises(ValueError):
            asyncio.run(respond(model="m", input_data=[], timeout=5, send=incomplete))


if __name__ == "__main__":
    unittest.main()
