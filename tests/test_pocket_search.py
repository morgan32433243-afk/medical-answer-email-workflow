import importlib.util
import json
import sqlite3
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from medmail import pocket_search

spec = importlib.util.spec_from_file_location('pocket_plugin', 'claude_plugin_staged.py')
plugin = importlib.util.module_from_spec(spec)
spec.loader.exec_module(plugin)

class PocketTests(unittest.TestCase):
    def test_chinese_lookup_and_missing_or_unmatched(self):
        with tempfile.TemporaryDirectory() as d:
            db = Path(d) / 'index.db'
            con = sqlite3.connect(db)
            con.execute('CREATE VIRTUAL TABLE pages USING fts5(page UNINDEXED, body)')
            con.execute('INSERT INTO pages VALUES (?, ?)', (22, 'Hyponatremia: clinical context.'))
            con.commit()
            con.close()
            self.assertEqual(pocket_search.search(db, '低血鈉的治療')[0]['page'], 22)
            self.assertEqual(pocket_search.search(db, '肺炎'), [])
            self.assertEqual(pocket_search.search(Path(d) / 'absent', '低血鈉'), [])

    def test_abbreviation_and_index_pages_are_skipped(self):
        abbreviations = '\n'.join(['AFB', 'AFL', 'AKI', 'ALF', 'ALL', 'ALS', 'AML', 'ANA', 'ARB', 'ARDS',
                                    'AS', 'ASA', 'ASD', 'AST', 'AT', 'AV', 'BUN', 'CAD', 'CHF', 'CKD'])
        abbreviations += '\nacute kidney injury\nacute liver failure'
        index = 'INDEX\n' + '\n'.join(f'term {i}, 4-{i}' for i in range(1, 17)) + '\nacute kidney injury, 4-3'
        chapter = 'ACUTE KIDNEY INJURY\nDefinition: rise in creatinine. 4-3'
        self.assertTrue(pocket_search.is_back_matter(abbreviations))
        self.assertTrue(pocket_search.is_back_matter(index))
        self.assertFalse(pocket_search.is_back_matter(chapter))
        with tempfile.TemporaryDirectory() as d:
            db = Path(d) / 'index.db'
            con = sqlite3.connect(db)
            con.execute('CREATE VIRTUAL TABLE pages USING fts5(page UNINDEXED, body)')
            con.executemany('INSERT INTO pages VALUES (?, ?)', [(717, abbreviations), (740, index), (305, chapter)])
            con.commit()
            con.close()
            self.assertEqual([m['page'] for m in pocket_search.search(db, '急性腎損傷')], [305])

    def test_timeout_and_errors_are_fail_open(self):
        with tempfile.TemporaryDirectory() as d, patch.dict('os.environ', {'MEDMAIL_WORKFLOW_ROOT': d, 'MEDMAIL_POCKET_ENABLED': '1'}):
            index = Path(d) / 'data/pocket_medicine/pages.sqlite3'
            index.parent.mkdir(parents=True)
            index.touch()
            for error in (subprocess.TimeoutExpired('lookup', 5), OSError('failed'), ValueError('bad')):
                with patch.object(plugin.subprocess, 'run', side_effect=error):
                    self.assertEqual(plugin._pocket_context('低血鈉'), '')
            with patch.object(plugin.subprocess, 'run', return_value=subprocess.CompletedProcess([], 0, json.dumps([{'page': 12, 'text': 'example'}]))):
                context = plugin._pocket_context('低血鈉')
                self.assertIn('PDF 第 12 頁', context)
                self.assertIn('主要來源', context)

    def test_disabled_does_not_launch_search(self):
        with patch.dict('os.environ', {'MEDMAIL_POCKET_ENABLED': '0'}), patch.object(plugin.subprocess, 'run') as run:
            self.assertEqual(plugin._pocket_context('低血鈉'), '')
            run.assert_not_called()

    def test_both_engines_proceed_when_lookup_times_out(self):
        def run(argv, **kwargs):
            if 'pocket_search.py' in str(argv):
                raise subprocess.TimeoutExpired('lookup', 5)
            if '-o' in argv:
                Path(argv[argv.index('-o') + 1]).write_text('CODEx result')
            return subprocess.CompletedProcess(argv, 0, stdout='Claude result')
        with tempfile.TemporaryDirectory() as d, patch.dict('os.environ', {'MEDMAIL_WORKFLOW_ROOT': d, 'MEDMAIL_POCKET_ENABLED': '1'}):
            index = Path(d) / 'data/pocket_medicine/pages.sqlite3'
            index.parent.mkdir(parents=True)
            index.touch()
            with patch.object(plugin.subprocess, 'run', side_effect=run):
                self.assertEqual(plugin._claude_answer('低血鈉'), 'Claude result')
                self.assertEqual(plugin._codex_answer('低血鈉'), 'CODEx result')
