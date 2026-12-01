from __future__ import annotations

import importlib.util
import os
import tempfile
import unittest
from pathlib import Path


PLUGIN_DIR = Path(__file__).resolve().parent
SPEC = importlib.util.spec_from_file_location(
    "medical_answer_export_tested",
    PLUGIN_DIR / "__init__.py",
    submodule_search_locations=[str(PLUGIN_DIR)],
)
assert SPEC and SPEC.loader
plugin = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(plugin)


class MedicalAnswerExportPluginTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.old_data = os.environ.get("MEDMAIL_DATA_DIR")
        self.old_root = os.environ.get("MEDMAIL_WORKFLOW_ROOT")
        self.old_auto_send = os.environ.get("MEDMAIL_AUTO_SEND")
        self.old_config = os.environ.get("MEDMAIL_CONFIG")
        os.environ["MEDMAIL_DATA_DIR"] = self.temp.name
        os.environ["MEDMAIL_WORKFLOW_ROOT"] = "/Users/morgan/medical-answer-email-workflow"
        os.environ["MEDMAIL_AUTO_SEND"] = "0"
        os.environ.pop("MEDMAIL_CONFIG", None)
        self.old_vault = os.environ.get("MEDMAIL_OBSIDIAN_VAULT")
        self.vault = Path(self.temp.name) / "vault"
        self.vault.mkdir()
        os.environ["MEDMAIL_OBSIDIAN_VAULT"] = str(self.vault)
        with plugin._lock:
            plugin._turns.clear()

    def tearDown(self):
        if self.old_data is None:
            os.environ.pop("MEDMAIL_DATA_DIR", None)
        else:
            os.environ["MEDMAIL_DATA_DIR"] = self.old_data
        if self.old_root is None:
            os.environ.pop("MEDMAIL_WORKFLOW_ROOT", None)
        else:
            os.environ["MEDMAIL_WORKFLOW_ROOT"] = self.old_root
        if self.old_auto_send is None:
            os.environ.pop("MEDMAIL_AUTO_SEND", None)
        else:
            os.environ["MEDMAIL_AUTO_SEND"] = self.old_auto_send
        if self.old_config is None:
            os.environ.pop("MEDMAIL_CONFIG", None)
        else:
            os.environ["MEDMAIL_CONFIG"] = self.old_config
        if self.old_vault is None:
            os.environ.pop("MEDMAIL_OBSIDIAN_VAULT", None)
        else:
            os.environ["MEDMAIL_OBSIDIAN_VAULT"] = self.old_vault
        self.temp.cleanup()

    def test_obsidian_failure_does_not_block_reply(self):
        os.environ["MEDMAIL_OBSIDIAN_VAULT"] = str(Path(self.temp.name) / "missing-vault")
        plugin._on_pre_llm_call(session_id="s-fail", user_message="#醫學 高血鉀", platform="discord")
        result = plugin._on_transform_llm_output(
            response_text="answer", session_id="s-fail", model="m", platform="discord")
        self.assertIn("MEDIA:", result)
        log = (Path(self.temp.name) / "logs" / "plugin.log").read_text(encoding="utf-8")
        self.assertIn("obsidian_failed", log)
        self.assertIn("obsidian=failed", log)

    def test_setup_discussion_does_not_trigger(self):
        text = "我想把醫學問題整理起來寄信，請接上 Hermes plugin workflow"
        self.assertFalse(plugin._is_medical_question(text))

    def test_synthetic_clinical_question_triggers(self):
        text = "請整理成人高血鉀的鑑別診斷、緊急處置與監測重點，使用表格呈現。"
        self.assertTrue(plugin._is_medical_question(text))

    def test_explicit_marker_triggers_uncommon_topic(self):
        self.assertTrue(plugin._is_medical_question("#醫學 請回答這個罕見疾病問題"))

    def test_standalone_drug_name_triggers(self):
        self.assertTrue(plugin._is_medical_question("Vancomycin"))

    def test_medical_pre_hook_injects_detailed_clinical_context(self):
        result = plugin._on_pre_llm_call(
            session_id="prompt-test",
            user_message="低血鈉",
            platform="discord",
        )
        self.assertIsInstance(result, dict)
        context = (result or {}).get("context", "")
        self.assertIn("資深內科主治醫師", context)
        self.assertIn("Differential diagnosis", context)
        self.assertIn("轉 ICU 時機", context)
        self.assertIn("醫學主題預設採詳細", context)
        self.assertIn("明確要求「快速」", context)

    def test_nonmedical_pre_hook_does_not_inject_context(self):
        result = plugin._on_pre_llm_call(
            session_id="prompt-nonmedical",
            user_message="幫我整理明天的行程",
            platform="discord",
        )
        self.assertIsNone(result)

    def test_non_discord_is_ignored(self):
        plugin._on_pre_llm_call(session_id="s-cli", user_message="#醫學 test", platform="cli")
        result = plugin._on_transform_llm_output(
            response_text="answer", session_id="s-cli", model="m", platform="cli"
        )
        self.assertIsNone(result)
        self.assertFalse((Path(self.temp.name) / "pending").exists())

    def test_discord_medical_turn_creates_artifacts_and_media_tag(self):
        question = "[microgg] 請整理成人高血鉀的鑑別診斷、緊急處置與監測重點，使用表格呈現。"
        answer = "| 項目 | 重點 |\n|---|---|\n| ECG | 立即監測 |"
        plugin._on_pre_llm_call(
            session_id="discord-thread-test",
            user_message=question,
            platform="discord",
            sender_id="u1",
        )
        result = plugin._on_transform_llm_output(
            response_text=answer,
            session_id="discord-thread-test",
            model="test-model",
            platform="discord",
        )
        self.assertIsInstance(result, str)
        self.assertIn("MEDIA:", result)
        pending = list((Path(self.temp.name) / "pending").glob("hermes-*"))
        self.assertEqual(len(pending), 1)
        self.assertTrue((pending[0] / "answer.md").is_file())
        html = (pending[0] / "report.html").read_text(encoding="utf-8")
        self.assertIn("<table>", html)
        self.assertIn("醫療內容需由醫師確認", html)
        notes = list(self.vault.glob("Medicine/*/*/*/*_QA_*.md"))
        self.assertEqual(len(notes), 1)
        self.assertIn('mail_trigger: "auto-detected"', notes[0].read_text(encoding="utf-8"))

    def test_replay_is_idempotent(self):
        kwargs = dict(
            session_id="same-session",
            user_message="#醫學 請列出高血鉀的診斷與治療",
            platform="discord",
        )
        for _ in range(2):
            plugin._on_pre_llm_call(**kwargs)
            result = plugin._on_transform_llm_output(
                response_text="same answer", session_id="same-session", model="m", platform="discord"
            )
            self.assertIn("MEDIA:", result or "")
        pending = list((Path(self.temp.name) / "pending").glob("hermes-*"))
        self.assertEqual(len(pending), 1)

    def test_explicit_marker_auto_submits_once_and_replay_does_not_resend(self):
        os.environ["MEDMAIL_AUTO_SEND"] = "1"
        original_loader = plugin._load_workflow_types
        AnswerJob, ConversationMetadata, JobStore, _Adapter, _load_config = original_loader()
        calls = []

        class FakeAdapter:
            def send(self, **kwargs):
                calls.append(kwargs)
                return "accepted"

        plugin._load_workflow_types = lambda: (
            AnswerJob,
            ConversationMetadata,
            JobStore,
            FakeAdapter,
            lambda _path: {"recipient": "hospital@example.test", "sender": "gmail@example.test"},
        )
        try:
            kwargs = dict(
                session_id="mail-once",
                user_message="#醫學 請整理高血鉀處置",
                platform="discord",
            )
            for _ in range(2):
                plugin._on_pre_llm_call(**kwargs)
                result = plugin._on_transform_llm_output(
                    response_text="完整回答", session_id="mail-once", model="m", platform="discord"
                )
                self.assertIn("MEDIA:", result or "")
            self.assertEqual(1, len(calls))
            self.assertEqual("gmail@example.test", calls[0]["sender"])
            self.assertEqual("hospital@example.test", calls[0]["recipient"])
            submitted = list((Path(self.temp.name) / "submitted").glob("hermes-*"))
            self.assertEqual(1, len(submitted))
            self.assertFalse(list((Path(self.temp.name) / "pending").glob("hermes-*")))
        finally:
            plugin._load_workflow_types = original_loader

    def test_auto_detected_question_without_marker_is_not_emailed(self):
        os.environ["MEDMAIL_AUTO_SEND"] = "1"
        original_loader = plugin._load_workflow_types
        AnswerJob, ConversationMetadata, JobStore, _Adapter, _load_config = original_loader()
        calls = []

        class FakeAdapter:
            def send(self, **kwargs):
                calls.append(kwargs)

        plugin._load_workflow_types = lambda: (
            AnswerJob,
            ConversationMetadata,
            JobStore,
            FakeAdapter,
            lambda _path: {"recipient": "hospital@example.test", "sender": "gmail@example.test"},
        )
        try:
            plugin._on_pre_llm_call(
                session_id="implicit-medical",
                user_message="請整理成人高血鉀的診斷與治療",
                platform="discord",
            )
            result = plugin._on_transform_llm_output(
                response_text="完整回答", session_id="implicit-medical", model="m", platform="discord"
            )
            self.assertIn("MEDIA:", result or "")
            self.assertEqual([], calls)
            self.assertEqual(1, len(list((Path(self.temp.name) / "pending").glob("hermes-*"))))
        finally:
            plugin._load_workflow_types = original_loader

    def test_mail_failure_still_returns_html_and_never_auto_retries(self):
        os.environ["MEDMAIL_AUTO_SEND"] = "1"
        original_loader = plugin._load_workflow_types
        AnswerJob, ConversationMetadata, JobStore, _Adapter, _load_config = original_loader()
        calls = []

        class FailingAdapter:
            def send(self, **kwargs):
                calls.append(kwargs)
                raise RuntimeError("synthetic mail failure")

        plugin._load_workflow_types = lambda: (
            AnswerJob,
            ConversationMetadata,
            JobStore,
            FailingAdapter,
            lambda _path: {"recipient": "hospital@example.test", "sender": "gmail@example.test"},
        )
        try:
            kwargs = dict(
                session_id="mail-failure",
                user_message="#醫學 請整理低血鈉處置",
                platform="discord",
            )
            for _ in range(2):
                plugin._on_pre_llm_call(**kwargs)
                result = plugin._on_transform_llm_output(
                    response_text="完整回答", session_id="mail-failure", model="m", platform="discord"
                )
                self.assertIn("MEDIA:", result or "")
            self.assertEqual(1, len(calls))
            failed = list((Path(self.temp.name) / "failed").glob("hermes-*"))
            self.assertEqual(1, len(failed))
            self.assertTrue((failed[0] / "error.txt").is_file())
        finally:
            plugin._load_workflow_types = original_loader

    def test_failure_preserves_original_response(self):
        os.environ["MEDMAIL_WORKFLOW_ROOT"] = str(Path(self.temp.name) / "missing")
        plugin._on_pre_llm_call(
            session_id="failure-session",
            user_message="#醫學 請列出高血鉀處置",
            platform="discord",
        )
        result = plugin._on_transform_llm_output(
            response_text="original", session_id="failure-session", model="m", platform="discord"
        )
        self.assertIsNone(result)


if __name__ == "__main__":
    unittest.main()
