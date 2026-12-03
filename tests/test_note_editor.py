import tempfile
import types
import unittest
from pathlib import Path
from unittest.mock import patch

from medmail import note_editor

QA = b'---\nnote_type: medical_qa\njob_id: abc\n---\nOriginal\n'
SOAP = b'---\nnote_type: ward_soap_draft\njob_id: xyz\n---\nPrivate\n'

class NoteEditorTests(unittest.TestCase):
    def test_edit_and_undo_and_protection(self):
        with tempfile.TemporaryDirectory() as d:
            vault, data = Path(d) / 'vault', Path(d) / 'data'
            medicine = vault / 'Medicine'
            medicine.mkdir(parents=True)
            (medicine / 'qa.md').write_bytes(QA)
            (medicine / 'soap.md').write_bytes(SOAP)
            def run(cmd, **kw):
                stage = Path(kw['cwd'])
                self.assertFalse((stage / 'soap.md').exists())
                self.assertIn('--restricted', cmd)
                self.assertNotIn('Bash', ' '.join(cmd))
                (stage / 'qa.md').write_bytes(QA + b'Updated\n')
                return types.SimpleNamespace(returncode=0, stdout='Done')
            with patch.object(note_editor.subprocess, 'run', side_effect=run):
                answer, changes = note_editor.edit(vault, data, 'thread', 'update')
            self.assertEqual(answer, 'Done')
            self.assertEqual(len(changes), 1)
            self.assertEqual((medicine / 'soap.md').read_bytes(), SOAP)
            self.assertEqual(note_editor.undo(vault, data), ['qa.md'])
            self.assertEqual((medicine / 'qa.md').read_bytes(), QA)
            note_editor.undo(vault, data)
            self.assertEqual((medicine / 'qa.md').read_bytes(), QA + b'Updated\n')

    def test_invalid_frontmatter_never_applied(self):
        with tempfile.TemporaryDirectory() as d:
            vault, data = Path(d) / 'vault', Path(d) / 'data'
            medicine = vault / 'Medicine'
            medicine.mkdir(parents=True)
            (medicine / 'qa.md').write_bytes(QA)
            def run(cmd, **kw):
                (Path(kw['cwd']) / 'qa.md').write_text('no frontmatter')
                return types.SimpleNamespace(returncode=0, stdout='Done')
            with patch.object(note_editor.subprocess, 'run', side_effect=run):
                with self.assertRaises(ValueError): note_editor.edit(vault, data, 'thread', 'update')
            self.assertEqual((medicine / 'qa.md').read_bytes(), QA)

    def test_undo_rejects_concurrent_change(self):
        with tempfile.TemporaryDirectory() as d:
            vault, data = Path(d) / 'vault', Path(d) / 'data'
            medicine = vault / 'Medicine'
            medicine.mkdir(parents=True)
            p = medicine / 'qa.md'
            p.write_bytes(QA)
            def run(cmd, **kw):
                (Path(kw['cwd']) / 'qa.md').write_bytes(QA + b'edit')
                return types.SimpleNamespace(returncode=0, stdout='Done')
            with patch.object(note_editor.subprocess, 'run', side_effect=run): note_editor.edit(vault, data, 'thread', 'update')
            p.write_bytes(QA + b'external')
            with self.assertRaises(RuntimeError): note_editor.undo(vault, data)
            self.assertEqual(p.read_bytes(), QA + b'external')
