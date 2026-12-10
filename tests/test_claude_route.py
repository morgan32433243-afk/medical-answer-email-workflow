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
            notes = list(Path(d).glob("Medicine/*/test.md"))
            self.assertEqual(len(notes), 1)
            self.assertIn('route: "claude"', notes[0].read_text(encoding="utf-8"))

    async def test_failure_does_not_mail(self):
        with tempfile.TemporaryDirectory() as d, patch.dict(os.environ, {"MEDMAIL_DATA_DIR": d, "MEDMAIL_AUTO_SEND": "1", "MEDMAIL_OBSIDIAN_VAULT": d}):
            adapter = Adapter()
            with patch.object(plugin, "_claude_answer", side_effect=RuntimeError("offline")), patch.object(plugin, "_load_workflow_types") as loader:
                await plugin._run_claude_dispatch(adapter, "chat", "#醫學 test", "a" * 64)
                loader.assert_not_called()
            self.assertTrue(any("失敗" in x for x in adapter.messages))



class ClaudeCommandTests(unittest.TestCase):
    def test_only_web_tools_are_enabled_and_guideline_prompt_is_sent(self):
        result = types.SimpleNamespace(returncode=0, stdout="ANSWER")
        with patch.object(plugin, "_pocket_context", return_value=""), patch.object(plugin.subprocess, "run", return_value=result) as run:
            self.assertEqual(plugin._claude_answer("#醫學 AKI"), "ANSWER")
        argv = run.call_args.args[0]
        self.assertEqual(argv[argv.index("--tools") + 1], "WebSearch,WebFetch")
        self.assertEqual(argv[argv.index("--allowedTools") + 1], "WebSearch,WebFetch")
        for flag in ("--safe-mode", "--strict-mcp-config", "--no-session-persistence"):
            self.assertIn(flag, argv)
        self.assertNotIn("Bash", " ".join(argv))
        prompt = run.call_args.kwargs["input"]
        self.assertIn("## 參考指引", prompt)
        self.assertIn("內科專科考試重點", prompt)
        self.assertIn("不得假稱曾查閱或引用歷屆試題", prompt)
        self.assertNotIn("情境練習", prompt)
        self.assertIn("AKI", prompt)


class CodexRouteTests(unittest.IsolatedAsyncioTestCase):
    async def test_gpt_marker_routes_to_codex(self):
        with tempfile.TemporaryDirectory() as d, patch.dict(os.environ, {"MEDMAIL_DATA_DIR": d, "MEDMAIL_AUTO_SEND": "0", "MEDMAIL_OBSIDIAN_VAULT": d}):
            adapter = Adapter()
            gateway = types.SimpleNamespace(_is_user_authorized=lambda source: True, adapters=types.SimpleNamespace(get=lambda key: adapter))
            source = types.SimpleNamespace(platform=types.SimpleNamespace(value="discord"), chat_id="chat")
            event = types.SimpleNamespace(source=source, text="#gpt醫學 敗血症", message_id="m-gpt")
            with patch.object(plugin, "_codex_answer", return_value="CODEX RESULT") as codex, \
                 patch.object(plugin, "_claude_answer") as claude:
                result = plugin._on_claude_dispatch(event, gateway)
                self.assertEqual(result, {"action": "skip", "reason": "Codex medical route"})
                for _ in range(100):
                    if any("郵件狀態" in x for x in adapter.messages): break
                    await asyncio.sleep(.01)
                codex.assert_called_once()
                claude.assert_not_called()
            self.assertIn("CODEX RESULT", adapter.messages)
            self.assertTrue(any(x.startswith("GPT（Codex） 已完成") for x in adapter.messages))
            self.assertEqual([p.name[:6] for p in Path(d, "pending").iterdir()], ["codex-"])
            notes = list(Path(d).glob("Medicine/*/敗血症.md"))
            self.assertEqual(len(notes), 1)
            text = notes[0].read_text(encoding="utf-8")
            self.assertIn('route: "codex"', text)
            self.assertIn('mail_trigger: "explicit"', text)


class CodexCommandTests(unittest.TestCase):
    def test_codex_is_read_only_web_search_without_shell(self):
        def fake_run(argv, **kwargs):
            Path(argv[argv.index("-o") + 1]).write_text("GPT ANSWER", encoding="utf-8")
            return types.SimpleNamespace(returncode=0)
        with patch.object(plugin, "_pocket_context", return_value=""), patch.object(plugin.subprocess, "run", side_effect=fake_run) as run:
            self.assertEqual(plugin._codex_answer("#gpt醫學 AKI"), "GPT ANSWER")
        argv = run.call_args.args[0]
        self.assertEqual(argv[1], "exec")
        self.assertEqual(argv[argv.index("-s") + 1], "read-only")
        for flag in ("--ignore-user-config", "--ephemeral", 'web_search="live"', 'approval_policy="never"',
                     'model_reasoning_effort="medium"', "gpt-6.2-sol"):
            self.assertIn(flag, argv)
        disabled = {argv[i + 1] for i, a in enumerate(argv) if a == "--disable"}
        self.assertTrue({"shell_tool", "unified_exec", "plugins", "computer_use", "browser_use"} <= disabled)
        self.assertFalse(any("dangerously" in a for a in argv))
        self.assertIn("## 參考指引", run.call_args.kwargs["input"])
        self.assertIn("內科專科考試重點", run.call_args.kwargs["input"])
        self.assertNotIn("情境練習", run.call_args.kwargs["input"])

    def test_codex_failure_raises(self):
        with patch.object(plugin, "_pocket_context", return_value=""), patch.object(plugin.subprocess, "run", return_value=types.SimpleNamespace(returncode=1)):
            with self.assertRaises(RuntimeError):
                plugin._codex_answer("x")


class AutoDetectedRouteTests(unittest.IsolatedAsyncioTestCase):
    def _gateway(self, adapter):
        return types.SimpleNamespace(_is_user_authorized=lambda source: True,
                                     adapters=types.SimpleNamespace(get=lambda key: adapter))

    def _event(self, text, message_id):
        source = types.SimpleNamespace(platform=types.SimpleNamespace(value="discord"), chat_id="chat")
        return types.SimpleNamespace(source=source, text=text, message_id=message_id)

    async def test_unmarked_medical_question_goes_to_codex_without_mail(self):
        with tempfile.TemporaryDirectory() as d, patch.dict(os.environ, {"MEDMAIL_DATA_DIR": d, "MEDMAIL_AUTO_SEND": "1", "MEDMAIL_OBSIDIAN_VAULT": d}):
            adapter = Adapter()
            with patch.object(plugin, "_codex_answer", return_value="AUTO RESULT") as codex, \
                 patch.object(plugin, "_claude_answer") as claude, \
                 patch.object(plugin, "_load_workflow_types", wraps=plugin._load_workflow_types), \
                 patch("medmail.mail.MacOSMailAdapter.send") as mail_send:
                result = plugin._on_claude_dispatch(self._event("[microgg] 高血鉀的緊急處置", "m-auto"), self._gateway(adapter))
                self.assertEqual(result, {"action": "skip", "reason": "Codex medical route (auto-detected)"})
                for _ in range(100):
                    if any("郵件狀態" in x for x in adapter.messages): break
                    await asyncio.sleep(.01)
                codex.assert_called_once()
                claude.assert_not_called()
                mail_send.assert_not_called()
            self.assertTrue(any("not_sent" in x for x in adapter.messages))
            self.assertEqual([p.name[:6] for p in Path(d, "pending").iterdir()], ["codex-"])
            notes = list(Path(d).glob("Medicine/*/*.md"))
            self.assertEqual(len(notes), 1)
            self.assertIn('mail_trigger: "auto-detected"', notes[0].read_text(encoding="utf-8"))

    def test_non_medical_and_slash_commands_stay_with_hermes(self):
        adapter = Adapter()
        for text in ("幫我整理明天的行程", "/skill vancomycin", "我想把醫學問題寄信，請接上 Hermes plugin workflow"):
            self.assertIsNone(plugin._on_claude_dispatch(self._event(text, "m-" + text), self._gateway(adapter)))


class ShortTagTests(unittest.TestCase):
    def test_short_tags_pick_engine_and_count_as_explicit(self):
        for text, gpt in (("#c 低血鈉", False), ("#c低血鈉", False), ("#cAKI", False), ("#g低血鈉", True), ("#gAKI", True), ("#C 低血鈉", False), ("＃c 低血鈉", False),
                          ("#g 低血鈉", True), ("#G 低血鈉", True), ("＃g 低血鈉", True),
                          ("＃醫學 低血鈉", False), ("#gpt醫學 低血鈉", True), ("#醫學 低血鈉", False)):
            self.assertTrue(plugin._is_explicit_medmail(text), text)
            self.assertEqual(bool(plugin._GPT_RE.match(text)), gpt, text)

    def test_short_tags_only_at_start(self):
        for text in ("請看 #c 這個", "#cardiology", "#go 吃飯", "C diff 感染", "c 低血鈉"):
            self.assertFalse(plugin._is_explicit_medmail(text), text)

    def test_obsidian_strips_short_tags(self):
        from medmail import obsidian
        self.assertEqual(obsidian.topic_from_question("#g 低血鈉處置"), "低血鈉處置")
        self.assertEqual(obsidian.topic_from_question("#c低血鈉處置"), "低血鈉處置")
        self.assertEqual(obsidian.topic_from_question("＃c 低血鈉 處置"), "低血鈉-處置")
        self.assertEqual(obsidian.topic_from_question("#cardiology 心衰竭"), "cardiology-心衰竭")


class ShortTagDispatchTests(unittest.IsolatedAsyncioTestCase):
    async def test_short_tags_route_and_mail(self):
        with tempfile.TemporaryDirectory() as d, patch.dict(os.environ, {"MEDMAIL_DATA_DIR": d, "MEDMAIL_AUTO_SEND": "0", "MEDMAIL_OBSIDIAN_VAULT": d}):
            adapter = Adapter()
            gateway = types.SimpleNamespace(_is_user_authorized=lambda s: True, adapters=types.SimpleNamespace(get=lambda k: adapter))
            source = types.SimpleNamespace(platform=types.SimpleNamespace(value="discord"), chat_id="chat")
            with patch.object(plugin, "_run_claude_dispatch") as run, patch.object(plugin.asyncio, "get_running_loop") as loop:
                r1 = plugin._on_claude_dispatch(types.SimpleNamespace(source=source, text="#c低血鈉", message_id="1"), gateway)
                r2 = plugin._on_claude_dispatch(types.SimpleNamespace(source=source, text="＃g低血鈉", message_id="2"), gateway)
            self.assertEqual(r1["reason"], "Claude medical route")
            self.assertEqual(r2["reason"], "Codex medical route")
            calls = run.call_args_list
            self.assertEqual(calls[0].args[4], "claude"); self.assertTrue(calls[0].kwargs["send_mail"])
            self.assertEqual(calls[1].args[4], "codex"); self.assertTrue(calls[1].kwargs["send_mail"])

class NoteDispatchTests(unittest.IsolatedAsyncioTestCase):
    async def test_note_route_authorized_and_deduplicated(self):
        with tempfile.TemporaryDirectory() as d, patch.dict(os.environ, {'MEDMAIL_DATA_DIR': d}):
            adapter = Adapter()
            gateway = types.SimpleNamespace(_is_user_authorized=lambda source: True, adapters=types.SimpleNamespace(get=lambda key: adapter))
            source = types.SimpleNamespace(platform=types.SimpleNamespace(value='discord'), chat_id='thread')
            event = types.SimpleNamespace(source=source, text='#筆記 修改低血鈉', message_id='note1')
            with patch.object(plugin, '_run_note_dispatch') as dispatch:
                self.assertEqual(plugin._on_claude_dispatch(event, gateway)['reason'], 'note route')
                self.assertEqual(plugin._on_claude_dispatch(event, gateway)['reason'], 'duplicate medical message')
                await asyncio.sleep(0)
                dispatch.assert_awaited_once_with(adapter, 'thread', '修改低血鈉', 'note')
