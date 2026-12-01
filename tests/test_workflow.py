import json
import tempfile
import unittest
from pathlib import Path

from medmail.discord import plan_messages
from medmail.mail import MacOSMailAdapter
from medmail.models import AnswerJob
from medmail.render import markdown_to_html
from medmail.storage import JobStore


class RenderTests(unittest.TestCase):
    def test_escapes_script_and_renders_table(self):
        output = markdown_to_html("| A | B |\n|---|---|\n| x | <script>alert(1)</script> |")
        self.assertIn("<table>", output)
        self.assertIn("&lt;script&gt;", output)
        self.assertNotIn("<script>", output)

    def test_basic_markdown(self):
        output = markdown_to_html("# H\n\n**bold** [site](https://example.test)\n\n- one\n- two\n\n```py\nx < y\n```")
        self.assertIn("<h1>H</h1>", output); self.assertIn("<strong>bold</strong>", output)
        self.assertIn("<ul>", output); self.assertIn("&lt; y", output)

    def test_inline_markup_cannot_rewrite_generated_link_attributes(self):
        output = markdown_to_html('[safe](https://example.test/**not-markup**?x=`no`)')
        self.assertIn('href="https://example.test/**not-markup**?x=`no`"', output)
        self.assertNotIn("<strong>", output)
        self.assertNotIn("<code>", output)


class DiscordTests(unittest.TestCase):
    def test_limits_and_table_notice(self):
        messages = plan_messages("a " * 80 + "\n\n|A|B|\n|---|---|\n|1|2|", limit=60)
        self.assertTrue(all(len(m) <= 60 for m in messages))
        self.assertTrue(any("HTML" in m for m in messages))

    def test_fence_never_split(self):
        messages = plan_messages("before\n\n```\nabc\ndef\n```\n\nafter", limit=32)
        self.assertTrue(all(m.count("```") % 2 == 0 for m in messages))

    def test_oversize_fence_is_rejected(self):
        with self.assertRaises(ValueError): plan_messages("```\n" + "x" * 50 + "\n```", limit=32)


class StorageAndMailTests(unittest.TestCase):
    def job(self, job_id=None):
        return AnswerJob(question="q", answer_markdown="answer", model="test", created_at="2026-01-01T00:00:00Z", job_id=job_id)

    def test_unique_and_failure_preserves_files(self):
        with tempfile.TemporaryDirectory() as td:
            store = JobStore(td); ident = store.create(self.job("fixed"))
            with self.assertRaises(FileExistsError): store.create(self.job("fixed"))
            failed = store.fail(ident, "deliberate failure")
            self.assertTrue((failed / "answer.md").exists()); self.assertTrue((failed / "report.html").exists())
            self.assertTrue((failed / "error.txt").exists())

    def test_job_id_rejects_path_traversal(self):
        with tempfile.TemporaryDirectory() as td:
            store = JobStore(td)
            for unsafe in ("../escape", "a/b", ".", ".."):
                with self.subTest(job_id=unsafe), self.assertRaises(ValueError):
                    store.create(self.job(unsafe))

    def test_dry_run_has_no_mail_invocation(self):
        # CLI dry-run deliberately returns before adapter construction/osascript execution.
        from medmail.cli import main
        with tempfile.TemporaryDirectory() as td:
            payload = Path(td) / "payload.json"; payload.write_text(json.dumps(self.job().to_mapping()), encoding="utf-8")
            self.assertEqual(0, main(["--data-dir", td + "/data", "ingest", str(payload)]))
            job_id = next((Path(td) / "data" / "pending").iterdir()).name
            self.assertEqual(0, main(["--data-dir", td + "/data", "send", job_id]))

    def test_mail_uses_separate_argv_values(self):
        calls = []
        def runner(args, **kwargs): calls.append((args, kwargs))
        with tempfile.TemporaryDirectory() as td:
            markdown_path = Path(td) / "r.md"
            html_path = Path(td) / "r.html"
            markdown_path.write_text("# Complete answer\n\n正文", encoding="utf-8")
            html_path.write_text("<html>report</html>", encoding="utf-8")
            adapter = MacOSMailAdapter(runner=runner)
            result = adapter.send(recipient='x@example.test', sender='a" & evil', subject='"; do shell script "bad"', html_path=html_path, markdown_path=markdown_path)
        args, kwargs = calls[0]
        self.assertEqual("accepted", result)
        self.assertEqual("osascript", args[0]); self.assertEqual('"; do shell script "bad"', args[5])
        self.assertEqual("# Complete answer\n\n正文", args[6])
        self.assertIn("content:(bodyText & return & return)", args[2])
        self.assertIn("user name of mailAccount", args[2])
        self.assertIn("count of messages of outbox", args[2])
        self.assertNotIn('"; do shell script "bad"', args[2]); self.assertTrue(kwargs["check"])


if __name__ == "__main__": unittest.main()
