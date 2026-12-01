import asyncio
import importlib.util
import os
import tempfile
import types
from pathlib import Path
import unittest
from unittest.mock import patch

spec = importlib.util.spec_from_file_location("staged_route", "claude_plugin_staged.py")
plugin = importlib.util.module_from_spec(spec)
spec.loader.exec_module(plugin)


class Adapter:
    def __init__(self): self.messages = []
    async def send(self, chat_id, text): self.messages.append(text)
    async def send_document(self, chat_id, path): self.messages.append("DOCUMENT")


class RouteTests(unittest.IsolatedAsyncioTestCase):
    async def test_authorization_and_duplicate_and_generation(self):
        with tempfile.TemporaryDirectory() as d, patch.dict(os.environ, {"MEDMAIL_DATA_DIR": d, "MEDMAIL_AUTO_SEND": "0", "MEDMAIL_OBSIDIAN_VAULT": d}):
            adapter = Adapter()
            platform = types.SimpleNamespace(value="discord")
            # SimpleNamespace is unhashable; the adapter map accepts any key.
            gateway = types.SimpleNamespace(_is_user_authorized=lambda source: False, adapters=types.SimpleNamespace(get=lambda key: adapter))
            source = types.SimpleNamespace(platform=platform, chat_id="chat")
            event = types.SimpleNamespace(source=source, text="#醫學 test", message_id="message")
            self.assertIsNone(plugin._on_claude_dispatch(event, gateway))
            gateway._is_user_authorized = lambda source: True
            with patch.object(plugin, "_claude_answer", return_value="CLAUDE RESULT"):
                self.assertEqual(plugin._on_claude_dispatch(event, gateway)["action"], "skip")
                self.assertEqual(plugin._on_claude_dispatch(event, gateway)["reason"], "duplicate medical message")
                for _ in range(100):
                    if any("郵件狀態" in x for x in adapter.messages): break
                    await asyncio.sleep(.01)
            self.assertIn("CLAUDE RESULT", adapter.messages)
            self.assertIn("DOCUMENT", adapter.messages)
            self.assertTrue(any("disabled" in x for x in adapter.messages))
            notes = list(Path(d).glob("Medicine/*/*/*/*_QA_test.md"))
            self.assertEqual(len(notes), 1)
            self.assertIn('route: "claude"', notes[0].read_text(encoding="utf-8"))

    async def test_failure_does_not_mail(self):
        with tempfile.TemporaryDirectory() as d, patch.dict(os.environ, {"MEDMAIL_DATA_DIR": d, "MEDMAIL_AUTO_SEND": "1", "MEDMAIL_OBSIDIAN_VAULT": d}):
            adapter = Adapter()
            with patch.object(plugin, "_claude_answer", side_effect=RuntimeError("offline")), patch.object(plugin, "_load_workflow_types") as loader:
                await plugin._run_claude_dispatch(adapter, "chat", "#醫學 test", "a" * 64)
                loader.assert_not_called()
            self.assertTrue(any("失敗" in x for x in adapter.messages))

