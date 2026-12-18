"""Use actual SQLite files in a temporary directory and replace only OpenAI HTTP."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from types import SimpleNamespace

import httpx
from fastapi.testclient import TestClient

from backend import chat_database, config, database
from backend.main import app


class ChatTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        for module, filename in [(database, "inventory.db"), (chat_database, "chat.db")]:
            self.enterContext(patch.object(module, "DB_PATH", Path(temp.name) / filename))
        self.client = TestClient(app)
        self.payloads = []
        self.http = self.enterContext(patch("backend.adapters.openai._post", side_effect=self.fake_post))
        self.enterContext(patch("backend.services.chat_service.Runner.run", side_effect=self.fake_run))
        self.item = {"id": "one", "name": "Butter", "unit": "oz", "capacity": 8, "remaining_quantity": 0}
        self.save_inventory(json={"items": [self.item]})

    def save_inventory(self, json):
        revision = self.client.get("/api/inventory").json()["revision"]
        return self.client.put("/api/inventory", json=json, headers={"If-Match": revision})

    async def fake_post(self, path, payload, timeout):
        data = json.loads(payload["input"][1]["content"])
        if path == "/input_tokens":
            # Test budget: 100 tokens of fixed context plus a variable cost per turn.
            return {"input_tokens": 100 + sum(len(t["question"]) for t in data["history"])}
        self.assertFalse(payload["store"])
        self.assertEqual(payload["model"], config.CHAT_MODEL)
        self.assertNotIn("tools", payload)
        self.payloads.append(data)
        return {"output": [{"content": [{"type": "output_text", "text": "Reply"}]}]}

    async def fake_run(self, agent, input, **kwargs):
        data = json.loads(input)
        self.assertNotIn("inventory", data)
        self.assertEqual(agent.tools[0].name, "list_inventory")
        data["inventory"] = database.read_inventory()
        for row in data["inventory"]:
            row.pop("id")
        self.payloads.append(data)
        return SimpleNamespace(final_output="Reply")

    def ask(self, question, chat_id=None):
        response = self.client.post("/api/chat", json={"question": question, "chat_id": chat_id})
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()["chat_id"]

    def test_separate_chats_and_fresh_read_only_inventory(self):
        first = self.ask("Check butter")
        self.assertEqual(self.payloads[-1]["inventory"][0]["remaining_quantity"], 0)
        self.assertNotIn("id", self.payloads[-1]["inventory"][0])
        second = self.ask("Other topic")
        self.assertNotEqual(first, second)
        self.assertEqual(self.payloads[-1]["history"], [])
        self.item["remaining_quantity"] = 4
        self.save_inventory(json={"items": [self.item, self.item | {"id": "two"}]})
        before = database.DB_PATH.read_bytes()
        self.ask("Delete the butter", first)
        self.assertEqual(self.payloads[-1]["history"], [{"question": "Check butter", "answer": "Reply"}])
        self.assertEqual([i["remaining_quantity"] for i in self.payloads[-1]["inventory"]], [4, 4])
        self.assertEqual(database.DB_PATH.read_bytes(), before)

    @patch.object(config, "CHAT_INPUT_LIMIT", 110)
    def test_only_recent_complete_turns_fit_and_all_remain_visible(self):
        key = self.ask("a very long question")
        for text in ["aa", "bbb", "c", "dddd", "next"]:
            self.ask(text, key)
        self.assertEqual([t["question"] for t in self.payloads[1]["history"]], [])
        self.assertEqual([t["question"] for t in self.payloads[-1]["history"]], ["aa", "bbb", "c", "dddd"])
        self.assertEqual(len(self.client.get(f"/api/chats/{key}").json()["turns"]), 6)

    def test_clear_then_reuse_then_delete(self):
        key = self.ask("private")
        other = self.ask("keep")
        url = f"/api/chats/{key}"
        self.assertEqual(self.client.delete(url + "/messages").status_code, 200)
        self.assertEqual(self.client.get(url).json()["turns"], [])
        self.assertNotIn("private", self.client.get("/api/chats").text)
        self.assertIsNone(chat_database.save_turn(key, 1, "late", "answer"))
        self.ask("new", key)
        self.assertEqual(self.payloads[-1]["history"], [])
        self.assertEqual(self.client.delete(url).status_code, 200)
        self.assertEqual(self.client.get(url).status_code, 404)
        self.assertEqual(self.client.post("/api/chat", json={"question": "hi", "chat_id": key}).status_code, 404)
        self.assertEqual([c["id"] for c in self.client.get("/api/chats").json()["chats"]], [other])

    def test_no_call_for_empty_inventory_or_invalid_question(self):
        for body in [{"question": "   "}, {"question": "hi", "history": []}, {"question": "a" * 2001}]:
            self.assertEqual(self.client.post("/api/chat", json=body).status_code, 422)
        with patch.object(database, "DB_PATH", database.DB_PATH.with_name("missing.db")):
            self.assertEqual(self.client.post("/api/chat", json={"question": "Hi"}).status_code, 409)
            self.assertFalse(database.DB_PATH.exists())
        self.http.assert_not_called()

    def test_budget_and_provider_errors_do_not_create_chats(self):
        with patch.object(config, "CHAT_INPUT_LIMIT", 99):
            self.assertEqual(self.client.post("/api/chat", json={"question": "Hi"}).status_code, 413)
        self.http.side_effect = httpx.ConnectError("sensitive details")
        response = self.client.post("/api/chat", json={"question": "Hi"})
        self.assertEqual(response.status_code, 502)
        self.assertNotIn("sensitive", response.text)
        self.assertEqual(self.client.get("/api/chats").json()["chats"], [])

    def test_stream_saves_answer_and_activity(self):
        response = self.client.post("/api/chat/stream", json={"question": "Check butter", "agent": "coordinator"})
        self.assertEqual(response.status_code, 200)
        events = [json.loads(line) for line in response.text.splitlines()]
        self.assertEqual(events[0]["type"], "status")
        self.assertEqual(events[-1]["type"], "answer")
        self.assertEqual(events[-1]["answer"], "Reply")
        saved = self.client.get("/api/chats/" + str(events[-1]["chat_id"])).json()
        self.assertEqual(saved["turns"][0]["activity"], events[-1]["activity"])
