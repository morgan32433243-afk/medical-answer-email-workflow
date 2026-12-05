"""PDF supplement tests: synthetic PDFs, mocked engines, temporary vault/data only."""
import asyncio
import importlib.util
import json
import os
import subprocess
import tempfile
import types
import unittest
from pathlib import Path
from unittest.mock import patch

from medmail import note_editor
from medmail import pdf_supplement as ps

spec = importlib.util.spec_from_file_location("staged_supplement", "claude_plugin_staged.py")
plugin = importlib.util.module_from_spec(spec)
spec.loader.exec_module(plugin)

HAS_PYPDF = subprocess.run([ps.SYSTEM_PYTHON, "-I", "-c",
                            "import site,sys; sys.path.append(site.getusersitepackages()); import pypdf"],
                           capture_output=True).returncode == 0


def make_pdf(pages):
    """Minimal valid PDF; each item is the ASCII text of one page ('' = no text)."""
    objs = ["<< /Type /Catalog /Pages 2 0 R >>", None, "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]
    kids = []
    for text in pages:
        safe = text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
        stream = f"BT /F1 12 Tf 72 720 Td ({safe}) Tj ET" if text else ""
        objs.append(f"<< /Length {len(stream)} >>\nstream\n{stream}\nendstream")
        content = len(objs)
        objs.append(f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 3 0 R >> >> /Contents {content} 0 R >>")
        kids.append(f"{len(objs)} 0 R")
    objs[1] = f"<< /Type /Pages /Kids [{' '.join(kids)}] /Count {len(kids)} >>"
    out, offsets = b"%PDF-1.4\n", []
    for i, obj in enumerate(objs, 1):
        offsets.append(len(out))
        out += f"{i} 0 obj\n{obj}\nendobj\n".encode()
    xref = len(out)
    out += f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode()
    out += "".join(f"{o:010d} 00000 n \n" for o in offsets).encode()
    out += f"trailer\n<< /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    return out


BODY = "# Hyperkalemia\n\nOriginal content.\n\n## 參考指引與資料來源\n- KDIGO https://kdigo.org/example\n"
NOTE = ("---\nnote_type: \"medical_qa\"\njob_id: \"claude-abc123\"\nquestion: \"高血鉀處置\"\n---\n" + BODY).encode()


def engine_output(body, summary="added"):
    return f"<<<NOTE_BODY>>>\n{body}\n<<<END_NOTE_BODY>>>\n<<<SUMMARY>>>\n{summary}\n<<<END_SUMMARY>>>"


GOOD_BODY = BODY.replace("Original content.", "Original content.\n\n- Calcium gluconate first（PDF 第 1 頁）")


_TEMPS = []


def tearDownModule():
    for tmp in _TEMPS:
        tmp.cleanup()


class Env:
    def __init__(self, pages=("Calcium gluconate stabilizes the membrane",)):
        self.tmp = tempfile.TemporaryDirectory()
        _TEMPS.append(self.tmp)
        base = Path(self.tmp.name)
        self.vault, self.data, self.cache = base / "vault", base / "data", base / "cache"
        (self.vault / "Medicine" / "4-Nephrology").mkdir(parents=True)
        self.cache.mkdir()
        self.note = self.vault / "Medicine" / "4-Nephrology" / "高血鉀.md"
        self.note.write_bytes(NOTE)
        self.pdf = self.cache / "doc_test.pdf"
        self.pdf.write_bytes(make_pdf(list(pages)))

    def run(self, engine, identity="msg-1", job_id="claude-abc123", instruction="補充處置", **kw):
        return ps.supplement(vault=self.vault, data=self.data, job_id=job_id, instruction=instruction,
                             pdf_path=self.pdf, allowed_dir=self.cache, run_engine=engine,
                             engine_label="Fake", identity=identity, **kw)


@unittest.skipUnless(HAS_PYPDF, "system python lacks pypdf")
class ExtractTests(unittest.TestCase):
    def test_pages_and_empty_pages(self):
        env = Env(pages=["alpha one", "", "gamma three", "delta four"])
        pdf = ps.extract_pdf(ps.validate_pdf(env.pdf, env.cache))
        self.assertEqual(pdf.pages, 4)
        self.assertEqual(pdf.ok_pages, [1, 3, 4])
        self.assertEqual(pdf.empty_pages, [2])
        self.assertIn("gamma", pdf.texts[3])

    def test_scanned_like_pdf_refused(self):
        env = Env(pages=["", "", "text"])
        with self.assertRaises(ps.SupplementError) as ctx:
            ps.extract_pdf(env.pdf)
        self.assertEqual(ctx.exception.code, "pdf_mostly_images")
        env = Env(pages=["", ""])
        with self.assertRaises(ps.SupplementError) as ctx:
            ps.extract_pdf(env.pdf)
        self.assertEqual(ctx.exception.code, "pdf_no_text")

    def test_too_many_pages(self):
        env = Env(pages=["a"] * 5)
        with patch.object(ps, "MAX_PAGES", 3), self.assertRaises(ps.SupplementError) as ctx:
            ps.extract_pdf(env.pdf)
        self.assertEqual(ctx.exception.code, "pdf_too_many_pages")

    def test_encrypted_pdf_refused(self):
        env = Env()
        script = ("import sys\nfrom pypdf import PdfReader, PdfWriter\nw=PdfWriter()\n"
                  "[w.add_page(p) for p in PdfReader(sys.argv[1]).pages]\nw.encrypt('secret')\n"
                  "w.write(sys.argv[2])\n")
        enc = env.cache / "enc.pdf"
        script = "import site,sys; sys.path.append(site.getusersitepackages())\n" + script
        subprocess.run([ps.SYSTEM_PYTHON, "-I", "-c", script, str(env.pdf), str(enc)], check=True)
        with self.assertRaises(ps.SupplementError) as ctx:
            ps.extract_pdf(enc)
        self.assertEqual(ctx.exception.code, "pdf_encrypted")

    def test_corrupt_pdf(self):
        env = Env()
        env.pdf.write_bytes(b"%PDF-1.4\ngarbage")
        with self.assertRaises(ps.SupplementError):
            ps.extract_pdf(env.pdf)

    def test_timeout(self):
        env = Env()
        with patch.object(ps.subprocess, "run", side_effect=subprocess.TimeoutExpired("x", 1)):
            with self.assertRaises(ps.SupplementError) as ctx:
                ps.extract_pdf(env.pdf)
        self.assertEqual(ctx.exception.code, "extract_timeout")


class ValidateTests(unittest.TestCase):
    def test_validate_pdf(self):
        env = Env()
        self.assertEqual(ps.validate_pdf(env.pdf, env.cache), env.pdf.resolve())
        fake = env.cache / "fake.pdf"
        fake.write_bytes(b"hello")
        with self.assertRaises(ps.SupplementError) as ctx: ps.validate_pdf(fake, env.cache)
        self.assertEqual(ctx.exception.code, "pdf_not_pdf")
        outside = env.vault / "x.pdf"
        outside.write_bytes(make_pdf(["a"]))
        with self.assertRaises(ps.SupplementError) as ctx: ps.validate_pdf(outside, env.cache)
        self.assertEqual(ctx.exception.code, "pdf_location")
        link = env.cache / "link.pdf"
        link.symlink_to(outside)
        with self.assertRaises(ps.SupplementError) as ctx: ps.validate_pdf(link, env.cache)
        self.assertEqual(ctx.exception.code, "pdf_symlink")
        with self.assertRaises(ps.SupplementError) as ctx: ps.validate_pdf(env.cache / "none.pdf", env.cache)
        self.assertEqual(ctx.exception.code, "pdf_missing")
        with patch.object(ps, "MAX_PDF_BYTES", 10), self.assertRaises(ps.SupplementError) as ctx:
            ps.validate_pdf(env.pdf, env.cache)
        self.assertEqual(ctx.exception.code, "pdf_too_large")

    def test_find_target(self):
        env = Env()
        self.assertEqual(ps.find_target(env.vault, "claude-abc123")[0], "4-Nephrology/高血鉀.md")
        for job, code in (("claude-zzz999", "no_target"), ("../etc", "bad_job_id"), ("", "bad_job_id")):
            with self.assertRaises(ps.SupplementError) as ctx: ps.find_target(env.vault, job)
            self.assertEqual(ctx.exception.code, code)
        (env.vault / "Medicine" / "copy.md").write_bytes(NOTE)
        with self.assertRaises(ps.SupplementError) as ctx: ps.find_target(env.vault, "claude-abc123")
        self.assertEqual(ctx.exception.code, "duplicate_target")

    def test_soap_note_never_targeted(self):
        env = Env()
        env.note.write_bytes(NOTE.replace(b'"medical_qa"', b'"ward_soap_draft"'))
        with self.assertRaises(ps.SupplementError) as ctx: ps.find_target(env.vault, "claude-abc123")
        self.assertEqual(ctx.exception.code, "no_target")

    def test_body_validation(self):
        pdf = ps.PdfText(pages=3, encrypted=False, ok_pages=[1, 2], empty_pages=[3], texts={1: "a", 2: "b"})
        ps.validate_body(BODY, GOOD_BODY, pdf)
        cases = {
            "body_shrunk": "# x（PDF 第 1 頁）\nhttps://kdigo.org/example",
            "sources_removed": GOOD_BODY.replace("https://kdigo.org/example", "") + "padding" * 5,
            "no_citation": BODY + "\nnew line",
            "bad_citation": GOOD_BODY.replace("PDF 第 1 頁", "PDF 第 3 頁"),
            "frontmatter_in_body": "---\n" + GOOD_BODY,
        }
        for code, body in cases.items():
            with self.assertRaises(ps.SupplementError, msg=code) as ctx: ps.validate_body(BODY, body, pdf)
            self.assertEqual(ctx.exception.code, code)
        with self.assertRaises(ps.SupplementError) as ctx:
            ps.validate_body(BODY, GOOD_BODY.replace("PDF 第 1 頁", "PDF 第 1–9 頁"), pdf)
        self.assertEqual(ctx.exception.code, "bad_citation")

    def test_parse_output(self):
        self.assertEqual(ps.parse_output(engine_output("B", "S")), ("B", "S"))
        for bad in ("no markers", engine_output("A") + engine_output("B")):
            with self.assertRaises(ps.SupplementError): ps.parse_output(bad)


def fake_extract(texts):
    def extract(path):
        ok = [i for i, t in enumerate(texts, 1) if t]
        return ps.PdfText(pages=len(texts), encrypted=False, ok_pages=ok,
                          empty_pages=[i for i, t in enumerate(texts, 1) if not t],
                          texts={i: texts[i - 1] for i in ok})
    return extract


class PipelineTests(unittest.TestCase):
    def test_success_preserves_frontmatter_and_undo_works(self):
        env = Env()
        prompts = []
        def engine(prompt):
            prompts.append(prompt)
            return engine_output(GOOD_BODY)
        result = env.run(engine, extract=fake_extract(["Calcium gluconate"]))
        self.assertEqual(result.status, "updated")
        self.assertEqual(result.engine_calls, 1)
        self.assertIn("[PDF 第 1 頁]\nCalcium gluconate", prompts[0])
        self.assertIn("Original content.", prompts[0])
        self.assertIn("預設不要上網搜尋", prompts[0])
        self.assertIn("只有使用者指令明確要求", prompts[0])
        self.assertNotIn("可使用網路搜尋查證", prompts[0])
        text = env.note.read_text(encoding="utf-8")
        self.assertTrue(text.startswith('---\nnote_type: "medical_qa"\njob_id: "claude-abc123"\nquestion: "高血鉀處置"\n'))
        self.assertIn('last_pdf_supplement_pages: "1/1"', text)
        self.assertIn("Calcium gluconate first（PDF 第 1 頁）", text)
        self.assertTrue(Path(result.backup).is_dir())
        state = json.loads(next((env.data / "pdf_supplements").glob("*.json")).read_text())
        self.assertEqual(state["status"], "updated")
        self.assertNotIn("Calcium", json.dumps(state))  # state is content-free
        self.assertEqual(note_editor.undo(env.vault, env.data), ["4-Nephrology/高血鉀.md"])
        self.assertEqual(env.note.read_bytes(), NOTE)

    def test_second_supplement_replaces_metadata_keys(self):
        env = Env()
        env.run(lambda p: engine_output(GOOD_BODY), extract=fake_extract(["x"]))
        env.run(lambda p: engine_output(GOOD_BODY + "\n- more（PDF 第 1 頁）"), identity="msg-2",
                extract=fake_extract(["x"]))
        self.assertEqual(env.note.read_text(encoding="utf-8").count("last_pdf_supplement_at:"), 1)

    def test_replay_refused(self):
        env = Env()
        env.run(lambda p: engine_output(GOOD_BODY), extract=fake_extract(["x"]))
        with self.assertRaises(ps.SupplementError) as ctx:
            env.run(lambda p: self.fail("engine must not run"), extract=fake_extract(["x"]))
        self.assertEqual(ctx.exception.code, "replay")

    def test_concurrent_edit_not_overwritten_and_draft_kept(self):
        env = Env()
        def engine(prompt):
            env.note.write_bytes(NOTE + b"\nedited on phone\n")
            return engine_output(GOOD_BODY)
        with self.assertRaises(ps.SupplementError) as ctx:
            env.run(engine, extract=fake_extract(["x"]))
        self.assertEqual(ctx.exception.code, "concurrent")
        self.assertEqual(env.note.read_bytes(), NOTE + b"\nedited on phone\n")
        draft = next((env.data / "pdf_supplements").glob("*.draft.md"))
        self.assertEqual(oct(draft.stat().st_mode & 0o777), "0o600")

    def test_invalid_output_never_written(self):
        for body in ("tiny（PDF 第 1 頁）", BODY + "no citation"):
            env = Env()
            with self.assertRaises(ps.SupplementError):
                env.run(lambda p, b=body: engine_output(b), extract=fake_extract(["x"]))
            self.assertEqual(env.note.read_bytes(), NOTE)
            self.assertFalse((env.data / "note_last_change.json").exists())

    def test_engine_failure_leaves_note(self):
        env = Env()
        def boom(prompt): raise RuntimeError("Codex generation failed")
        with self.assertRaises(ps.SupplementError) as ctx:
            env.run(boom, extract=fake_extract(["x"]))
        self.assertEqual(ctx.exception.code, "engine_failed")
        self.assertEqual(env.note.read_bytes(), NOTE)

    def test_no_change(self):
        env = Env()
        result = env.run(lambda p: engine_output(BODY, "PDF 無相關內容"), extract=fake_extract(["x"]))
        self.assertEqual(result.status, "no_change")
        self.assertEqual(env.note.read_bytes(), NOTE)

    def test_target_problems_stop_before_engine(self):
        env = Env()
        with self.assertRaises(ps.SupplementError) as ctx:
            env.run(lambda p: self.fail("engine must not run"), job_id="claude-missing1",
                    extract=fake_extract(["x"]))
        self.assertEqual(ctx.exception.code, "no_target")

    def test_long_pdf_is_chunked_and_page_tracked(self):
        env = Env()
        texts = ["page%d " % i + "x" * 50 for i in range(1, 7)]
        prompts = []
        def engine(prompt):
            prompts.append(prompt)
            if "<<<NOTE_BODY>>>" in prompt:  # final integration prompt
                return engine_output(GOOD_BODY)
            return "- point（PDF 第 1 頁）"
        with patch.object(ps, "SINGLE_PASS_CHARS", 100), patch.object(ps, "CHUNK_CHARS", 120):
            result = env.run(engine, extract=fake_extract(texts))
        self.assertEqual(result.engine_calls, 4)  # 3 chunks of 2 pages + final
        self.assertIn("第 1/3 段", prompts[0])
        self.assertIn("[PDF 第 6 頁]", prompts[2])
        self.assertIn("### PDF 第 5–6 頁", prompts[3])

    def test_chunk_failure_aborts(self):
        env = Env()
        calls = []
        def engine(prompt):
            calls.append(1)
            if len(calls) == 2: raise RuntimeError("fail")
            return "points"
        with patch.object(ps, "SINGLE_PASS_CHARS", 10), patch.object(ps, "CHUNK_CHARS", 10):
            with self.assertRaises(ps.SupplementError) as ctx:
                env.run(engine, extract=fake_extract(["aaaaaaaaaaaa", "bbbbbbbbbbbb", "cccccccccccc"]))
        self.assertEqual(ctx.exception.code, "chunk_failed")
        self.assertIn("第 2 頁", ctx.exception.message)
        self.assertEqual(env.note.read_bytes(), NOTE)


class Adapter:
    def __init__(self): self.messages = []
    async def send(self, chat_id, text): self.messages.append(text)
    async def send_document(self, chat_id, path): self.messages.append("DOCUMENT")


class DispatchTests(unittest.IsolatedAsyncioTestCase):
    async def test_job_id_prefix_selects_codex_without_tag(self):
        env = Env()
        env.note.write_bytes(NOTE.replace(b"claude-abc123", b"codex-abc123"))
        env_vars = {"MEDMAIL_DATA_DIR": str(env.data), "MEDMAIL_OBSIDIAN_VAULT": str(env.vault),
                    "MEDMAIL_ATTACHMENT_DIR": str(env.cache)}
        with patch.dict(os.environ, env_vars), \
                patch.object(ps, "extract_pdf", fake_extract(["x"])), \
                patch.object(plugin, "_claude_run", side_effect=AssertionError("wrong engine")), \
                patch.object(plugin, "_codex_run", return_value=engine_output(GOOD_BODY)) as codex:
            adapter = Adapter()
            await plugin._run_supplement_dispatch(adapter, "t", None, "codex-abc123",
                                                  [(str(env.pdf), "application/pdf")], "id-prefix")
            codex.assert_called_once()
        self.assertIn("Codex CLI", "\n".join(adapter.messages))

    def _event(self, text, mid, media=(), types_=()):
        source = types.SimpleNamespace(platform=types.SimpleNamespace(value="discord"), chat_id="thread")
        return types.SimpleNamespace(source=source, text=text, message_id=mid,
                                     media_urls=list(media), media_types=list(types_))

    def _gateway(self, adapter, authorized=True):
        return types.SimpleNamespace(_is_user_authorized=lambda s: authorized,
                                     adapters=types.SimpleNamespace(get=lambda k: adapter))

    async def test_route_selection_auth_and_dedup(self):
        with tempfile.TemporaryDirectory() as d, patch.dict(os.environ, {"MEDMAIL_DATA_DIR": d}):
            adapter = Adapter()
            event = self._event("＃補充G codex-abc123 加入表格", "m1", ["/x/doc.pdf"], ["application/pdf"])
            self.assertIsNone(plugin._on_claude_dispatch(event, self._gateway(adapter, False)))
            with patch.object(plugin, "_run_supplement_dispatch") as run:
                self.assertEqual(plugin._on_claude_dispatch(event, self._gateway(adapter))["reason"], "pdf supplement route")
                self.assertEqual(plugin._on_claude_dispatch(event, self._gateway(adapter))["reason"], "duplicate medical message")
                await asyncio.sleep(0)
                args = run.call_args.args
                self.assertEqual(args[2], "codex")
                self.assertEqual(args[3], "codex-abc123 加入表格")
                self.assertEqual(args[4], [("/x/doc.pdf", "application/pdf")])
            # "#補充" tags do not trigger other routes; "#c" still goes to Claude.
            self.assertIsNone(plugin._SUPPLEMENT_RE.match("#c 高血鉀"))
            self.assertIsNone(plugin._SUPPLEMENT_RE.match("#補充cx abc"))
            self.assertIsNone(plugin._SUPPLEMENT_RE.match("#補充說明 abc"))

    async def test_plain_tag_and_malformed_messages_never_reach_hermes(self):
        with tempfile.TemporaryDirectory() as d, patch.dict(os.environ, {"MEDMAIL_DATA_DIR": d}):
            adapter = Adapter()
            with patch.object(plugin, "_run_supplement_dispatch") as run:
                for i, text in enumerate(("#補充 codex-c921 更新筆記", "#補充", "＃補充 ")):
                    result = plugin._on_claude_dispatch(self._event(text, f"p{i}"), self._gateway(adapter))
                    self.assertEqual(result["reason"], "pdf supplement route", text)
                await asyncio.sleep(0)
                self.assertIsNone(run.call_args_list[0].args[2])  # engine resolved later from job_id
                self.assertEqual(run.call_args_list[0].args[3], "codex-c921 更新筆記")
            await plugin._run_supplement_dispatch(adapter, "t", None, "", [], "help")
            self.assertIn("#補充 <job_id>", adapter.messages[-1])

    def test_engine_follows_job_id_prefix(self):
        self.assertEqual(plugin._supplement_engine("codex-abc"), "codex")
        self.assertEqual(plugin._supplement_engine("claude-abc"), "claude")
        self.assertEqual(plugin._supplement_engine("hermes-abc"), "claude")

    async def test_missing_pdf_and_bad_format(self):
        with tempfile.TemporaryDirectory() as d, patch.dict(os.environ, {"MEDMAIL_DATA_DIR": d}):
            adapter = Adapter()
            with patch.object(plugin, "_claude_run", side_effect=AssertionError("no engine")):
                await plugin._run_supplement_dispatch(adapter, "t", "claude", "claude-abc123 補充", [], "i1")
                await plugin._run_supplement_dispatch(adapter, "t", "claude", "", [("/a.pdf", "application/pdf")], "i2")
                await plugin._run_supplement_dispatch(adapter, "t", "claude", "claude-abc123",
                                                      [("/a.pdf", "application/pdf"), ("/b.pdf", "application/pdf")], "i3")
                await plugin._run_supplement_dispatch(adapter, "t", "claude", "claude-abc123",
                                                      [("/a.png", "image/png")], "i4")
            self.assertIn("沒有收到 PDF", adapter.messages[0])
            self.assertIn("格式", adapter.messages[1])
            self.assertIn("一次只處理一個 PDF", adapter.messages[2])
            self.assertIn("沒有收到 PDF", adapter.messages[3])

    async def test_end_to_end_with_chosen_engine_no_fallback_no_mail(self):
        env = Env()
        env_vars = {"MEDMAIL_DATA_DIR": str(env.data), "MEDMAIL_OBSIDIAN_VAULT": str(env.vault),
                    "MEDMAIL_ATTACHMENT_DIR": str(env.cache), "MEDMAIL_AUTO_SEND": "1"}
        with patch.dict(os.environ, env_vars), \
                patch.object(ps, "extract_pdf", fake_extract(["Calcium gluconate"])), \
                patch.object(plugin, "_claude_run", side_effect=AssertionError("wrong engine")), \
                patch.object(plugin, "_codex_run", return_value=engine_output(GOOD_BODY)) as codex, \
                patch.object(plugin, "_load_workflow_types", side_effect=AssertionError("mail path")):
            adapter = Adapter()
            await plugin._run_supplement_dispatch(adapter, "t", "codex", "claude-abc123 補充處置",
                                                  [(str(env.pdf), "application/pdf")], "id-ok")
            codex.assert_called_once()
        text = "\n".join(adapter.messages)
        self.assertIn("Codex CLI", text)
        self.assertIn("實際執行模型未驗證", text)
        self.assertIn("目標筆記：4-Nephrology/高血鉀.md", text)
        self.assertIn("已讀取文字 1 頁", text)
        self.assertIn("未寄出", text)
        self.assertIn("PDF 第 1 頁", env.note.read_text(encoding="utf-8"))

    async def test_engine_failure_reports_and_does_not_fall_back(self):
        env = Env()
        env_vars = {"MEDMAIL_DATA_DIR": str(env.data), "MEDMAIL_OBSIDIAN_VAULT": str(env.vault),
                    "MEDMAIL_ATTACHMENT_DIR": str(env.cache)}
        with patch.dict(os.environ, env_vars), \
                patch.object(ps, "extract_pdf", fake_extract(["x"])), \
                patch.object(plugin, "_claude_run", side_effect=RuntimeError("Claude generation failed")), \
                patch.object(plugin, "_codex_run", side_effect=AssertionError("must not fall back")):
            adapter = Adapter()
            await plugin._run_supplement_dispatch(adapter, "t", "claude", "claude-abc123 x",
                                                  [(str(env.pdf), "application/pdf")], "id-fail")
        self.assertIn("PDF 補充失敗", adapter.messages[-1])
        self.assertIn("筆記未修改", adapter.messages[-1])
        self.assertEqual(env.note.read_bytes(), NOTE)


class RunnerTests(unittest.TestCase):
    def test_runners_keep_restricted_argv(self):
        result = types.SimpleNamespace(returncode=0, stdout="OUT")
        with patch.object(plugin.subprocess, "run", return_value=result) as run:
            self.assertEqual(plugin._claude_run("p"), "OUT")
        argv = run.call_args.args[0]
        self.assertEqual(argv[argv.index("--tools") + 1], "WebSearch,WebFetch")
        self.assertNotIn("Bash", " ".join(argv))
        self.assertIn("--safe-mode", argv)


class JobIdDisplayTests(unittest.IsolatedAsyncioTestCase):
    async def test_job_id_sent_after_answer(self):
        with tempfile.TemporaryDirectory() as d, patch.dict(os.environ, {"MEDMAIL_DATA_DIR": d, "MEDMAIL_AUTO_SEND": "0", "MEDMAIL_OBSIDIAN_VAULT": "off"}):
            adapter = Adapter()
            with patch.object(plugin, "_claude_answer", return_value="ANSWER"):
                await plugin._run_claude_dispatch(adapter, "chat", "#c test", "b" * 64)
            self.assertEqual(adapter.messages[-1], "#補充 claude-" + "b" * 32)
            self.assertIn("附上 PDF", adapter.messages[-2])


if __name__ == "__main__":
    unittest.main()


def make_pocket_index(path, pages):
    import sqlite3
    con = sqlite3.connect(path)
    con.execute("CREATE VIRTUAL TABLE pages USING fts5(page UNINDEXED, body)")
    con.executemany("INSERT INTO pages VALUES (?, ?)", pages)
    con.commit()
    con.close()


POCKET_PAGES = [(100, "unrelated cardiology text"),
                (304, "ACUTE KIDNEY INJURY\nDefinition: rise in creatinine; prerenal vs intrinsic."),
                (305, "Workup: urine sodium, FENa, renal ultrasound."),
                (717, "\n".join(["AFB", "AFL", "AKI", "ALF", "ALL", "ALS", "AML", "ANA", "ARB", "ARDS", "AS",
                                 "ASA", "ASD", "AST", "AT", "AV", "BUN", "CAD"]) + "\nacute kidney injury")]


class PocketSupplementTests(unittest.TestCase):
    def test_pocket_updates_same_note_with_pocket_pages(self):
        env = Env()
        index = env.data.parent / "pocket.sqlite3"
        make_pocket_index(index, POCKET_PAGES)
        env.note.write_bytes(NOTE.replace("高血鉀處置".encode(), "急性腎損傷".encode()))
        prompts = []
        def engine(prompt):
            prompts.append(prompt)
            return engine_output(BODY.replace("Original content.", "Original content.\n\n- FENa（PDF 第 305 頁）"))
        result = env.run(engine, pocket_index=index)
        self.assertEqual(result.status, "updated")
        self.assertEqual(result.pdf.source, "pocket")
        self.assertEqual(result.pdf.ok_pages[0], 304)
        self.assertNotIn(717, result.pdf.ok_pages)
        self.assertIn("Pocket Medicine 第 9 版", prompts[0])
        self.assertIn("[PDF 第 304 頁]", prompts[0])
        notes = list((env.vault / "Medicine").rglob("*.md"))
        self.assertEqual(len(notes), 1)  # same note, no new note
        text = env.note.read_text(encoding="utf-8")
        self.assertIn('last_pdf_supplement_source: "Pocket Medicine 第 9 版"', text)
        self.assertIn("FENa（PDF 第 305 頁）", text)
        self.assertEqual(note_editor.undo(env.vault, env.data), ["4-Nephrology/高血鉀.md"])

    def test_pocket_citation_outside_provided_pages_rejected(self):
        env = Env()
        index = env.data.parent / "pocket.sqlite3"
        make_pocket_index(index, POCKET_PAGES)
        env.note.write_bytes(NOTE.replace("高血鉀處置".encode(), "急性腎損傷".encode()))
        with self.assertRaises(ps.SupplementError) as ctx:
            env.run(lambda p: engine_output(GOOD_BODY.replace("PDF 第 1 頁", "PDF 第 100 頁")), pocket_index=index)
        self.assertEqual(ctx.exception.code, "bad_citation")

    def test_pocket_no_terms_and_no_hits(self):
        env = Env()
        index = env.data.parent / "pocket.sqlite3"
        make_pocket_index(index, POCKET_PAGES)
        env.note.write_bytes(NOTE.replace("高血鉀處置".encode(), "某罕見主題".encode()))
        with self.assertRaises(ps.SupplementError) as ctx:
            env.run(lambda p: self.fail("engine must not run"), pocket_index=index)
        self.assertEqual(ctx.exception.code, "pocket_no_terms")
        self.assertIn("英文病名", ctx.exception.message)
        with self.assertRaises(ps.SupplementError) as ctx:
            env.run(lambda p: self.fail("engine must not run"), identity="m2", pocket_index=index,
                    instruction="zzzunknownterm")
        self.assertEqual(ctx.exception.code, "pocket_no_hits")

    def test_pocket_missing_index(self):
        env = Env()
        with self.assertRaises(ps.SupplementError) as ctx:
            env.run(lambda p: self.fail("engine must not run"), pocket_index=env.data.parent / "absent.sqlite3")
        self.assertEqual(ctx.exception.code, "pocket_unavailable")


class PocketDispatchTests(unittest.IsolatedAsyncioTestCase):
    async def test_pocket_keyword_dispatch(self):
        env = Env()
        root = env.data.parent / "root"
        (root / "data" / "pocket_medicine").mkdir(parents=True)
        make_pocket_index(root / "data" / "pocket_medicine" / "pages.sqlite3", POCKET_PAGES)
        env.note.write_bytes(NOTE.replace("高血鉀處置".encode(), "急性腎損傷".encode()))
        env_vars = {"MEDMAIL_DATA_DIR": str(env.data), "MEDMAIL_OBSIDIAN_VAULT": str(env.vault),
                    "MEDMAIL_WORKFLOW_ROOT": str(root)}
        body = BODY.replace("Original content.", "Original content.\n\n- FENa（PDF 第 305 頁）")
        with patch.dict(os.environ, env_vars), \
                patch.object(plugin, "_workflow_root", return_value=Path.cwd()), \
                patch.object(plugin, "_claude_run", return_value=engine_output(body)) as claude:
            adapter = Adapter()
            await plugin._run_supplement_dispatch(adapter, "t", None, "claude-abc123 Pocket 加入檢查", [], "pk1")
            claude.assert_called_once()
            self.assertIn("加入檢查", claude.call_args.args[0])
            await plugin._run_supplement_dispatch(adapter, "t", None, "claude-abc123 pocket",
                                                  [(str(env.pdf), "application/pdf")], "pk2")
        text = "\n".join(adapter.messages)
        self.assertIn("Pocket Medicine 補充完成（已更新原筆記，未建立新筆記）", text)
        self.assertIn("搜尋詞：acute kidney injury", text)
        self.assertIn("pocket 模式不使用附件", adapter.messages[-1])


class PocketStatusTests(unittest.TestCase):
    def test_lookup_outcomes_are_recorded(self):
        with tempfile.TemporaryDirectory() as d, patch.dict(os.environ, {"MEDMAIL_DATA_DIR": d, "MEDMAIL_POCKET_ENABLED": "1"}):
            with patch.object(plugin, "_pocket_index", return_value=Path(d) / "absent"):
                plugin._pocket_context("q1")
            self.assertEqual(plugin._POCKET_STATUS.pop("q1"), "本機索引不存在")
            index = Path(d) / "idx"
            index.touch()
            cases = {
                "q2": (json.dumps({"terms": [], "matches": []}), "沒有可搜尋的詞"),
                "q3": (json.dumps({"terms": ["x"], "matches": []}), "沒有找到相關頁面"),
                "q4": (json.dumps({"terms": ["x"], "matches": [{"page": 304, "text": "t"}]}), "PDF 第 304 頁"),
            }
            with patch.object(plugin, "_pocket_index", return_value=index):
                for q, (out, expected) in cases.items():
                    with patch.object(plugin.subprocess, "run", return_value=subprocess.CompletedProcess([], 0, out)):
                        plugin._pocket_context(q)
                    self.assertIn(expected, plugin._POCKET_STATUS.pop(q))
                with patch.object(plugin.subprocess, "run", side_effect=subprocess.TimeoutExpired("x", 5)):
                    plugin._pocket_context("q5")
                self.assertEqual(plugin._POCKET_STATUS.pop("q5"), "搜尋逾時")
            log = (Path(d) / "logs" / "plugin.log").read_text()
            self.assertIn("pocket_lookup result=hit pages=304", log)
            self.assertIn("pocket_lookup result=no_terms", log)

    def test_status_shown_after_answer(self):
        with tempfile.TemporaryDirectory() as d, patch.dict(os.environ, {"MEDMAIL_DATA_DIR": d, "MEDMAIL_AUTO_SEND": "0", "MEDMAIL_OBSIDIAN_VAULT": "off"}):
            adapter = Adapter()
            def answer(question):
                plugin._pocket_status(question, "提供 PDF 第 304 頁片段", "result=hit pages=304")
                return "ANSWER"
            with patch.object(plugin, "_claude_answer", side_effect=answer):
                asyncio.run(plugin._run_claude_dispatch(adapter, "chat", "#c 急性腎損傷", "c" * 64))
            self.assertTrue(any("Pocket Medicine：提供 PDF 第 304 頁片段" in m for m in adapter.messages))
