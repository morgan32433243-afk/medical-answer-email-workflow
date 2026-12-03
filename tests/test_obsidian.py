import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from medmail import obsidian
from medmail.models import AnswerJob
from medmail.storage import JobStore

TAXONOMY = {"specialties": {
    "pulmonology": {"obsidian_folder": "Medicine/Pulmonology",
                    "strong_keywords": ["interstitial lung disease", "間質性肺病"], "aliases": ["ild"]},
    "nephrology": {"obsidian_folder": "Medicine/Nephrology",
                   "strong_keywords": ["hyperkalemia", "高血鉀"], "aliases": ["aki"]},
    "bad": {"obsidian_folder": "../outside", "strong_keywords": ["anything"]},
}}
SPECS = obsidian.specialties_from_mapping(TAXONOMY)


def _vault(d):
    vault = Path(d)
    for name in ("2-Pulmonology", "4-Nephrology"):
        (vault / "Medicine" / name).mkdir(parents=True)
    return vault


def _write(vault, **kw):
    args = dict(question="#醫學 間質性肺病診斷以及治療", answer="# ILD\n內容", job_id="claude-abc12345",
                created_at="2026-12-01T11:30:46+00:00", model="m", route="claude",
                mail_trigger="explicit", vault=vault, specialties=SPECS)
    args.update(kw)
    return obsidian.write_note(**args)


class ObsidianTests(unittest.TestCase):
    def test_unsafe_taxonomy_folder_is_ignored(self):
        self.assertEqual({s.id for s in SPECS}, {"pulmonology", "nephrology"})

    def test_classifies_by_question_and_falls_back_to_unmapped(self):
        self.assertEqual(obsidian.classify("高血鉀處置", "", SPECS).folder, "Medicine/Nephrology")
        self.assertEqual(obsidian.classify("ILD workup", "", SPECS).specialty, "pulmonology")
        self.assertEqual(obsidian.classify("類固醇換算", "", SPECS).folder, obsidian.UNMAPPED_FOLDER)
        self.assertEqual(obsidian.classify("ILD 與 AKI", "", SPECS).specialty, "unmapped")  # tie
        self.assertEqual(obsidian.classify("interstitial lung disease", "", ()).specialty, "unmapped")
        self.assertEqual(obsidian.classify("kidney", "", SPECS).specialty, "unmapped")  # 'aki' not a word match

    def test_note_path_frontmatter_and_idempotent_replay(self):
        with tempfile.TemporaryDirectory() as d:
            vault = _vault(d)
            path = _write(vault)
            self.assertEqual(path.relative_to(vault).as_posix(),
                             "Medicine/2-Pulmonology/間質性肺病診斷以及治療.md")
            text = path.read_text(encoding="utf-8")
            self.assertIn('note_type: "medical_qa"', text)
            self.assertIn('question: "間質性肺病診斷以及治療"', text)
            self.assertIn('specialty: "pulmonology"', text)
            self.assertIn('obsidian_folder: "Medicine/2-Pulmonology"', text)
            self.assertIn("# ILD", text)
            self.assertEqual(_write(vault), path)  # replay returns the same note
            other = _write(vault, job_id="claude-zzzz9999")
            self.assertTrue(other.name.endswith("_zzzz9999.md"))
            self.assertEqual(len(list(path.parent.iterdir())), 2)

    def test_local_date_uses_taipei_and_topic_is_filesystem_safe(self):
        with tempfile.TemporaryDirectory() as d:
            path = _write(_vault(d), question="a/b:c? 高血鉀 #醫學", created_at="2026-12-31T17:00:00+00:00")
            self.assertEqual(path.parent.relative_to(d).as_posix(), "Medicine/4-Nephrology")
            self.assertEqual(path.name, "a-b-c-高血鉀.md")
            self.assertIn('date: "2027-01-01"', path.read_text(encoding="utf-8"))

    def test_replay_finds_moved_or_legacy_note_by_job_id(self):
        with tempfile.TemporaryDirectory() as d:
            vault = _vault(d)
            original = _write(vault)
            legacy = original.parent / "2026" / "12" / "renamed.md"
            legacy.parent.mkdir(parents=True)
            original.rename(legacy)
            self.assertEqual(_write(vault), legacy)
            self.assertFalse(original.exists())

    def test_specialty_without_numbered_folder_goes_to_unmapped(self):
        with tempfile.TemporaryDirectory() as d:
            vault = Path(d)
            (vault / "Medicine" / "Pulmonology").mkdir(parents=True)  # unnumbered is not a match
            path = _write(vault)
            self.assertEqual(path.parent.relative_to(vault).as_posix(), "Medicine/Unmapped_Clinical_Domain")
            self.assertIn('specialty: "pulmonology"', path.read_text(encoding="utf-8"))
            self.assertFalse((vault / "Medicine" / "Pulmonology" / "2026").exists())

    def test_electrolyte_questions_always_route_to_nephrology(self):
        endo = obsidian.specialties_from_mapping({"specialties": {
            "endocrinology": {"obsidian_folder": "Medicine/Endocrinology", "strong_keywords": ["siadh", "低血鈉"]},
            "nephrology": {"obsidian_folder": "Medicine/Nephrology", "strong_keywords": ["aki"]},
        }})
        for q in ("低血鈉鑑別診斷以及處理流程", "高血鉀處置", "低鉀怎麼補", "高鈣血症", "血磷偏高", "電解質異常",
                  "hyponatremia workup", "Hypercalcemia", "electrolyte replacement"):
            c = obsidian.classify(q, "SIADH 腎上腺 甲狀腺 " * 50, endo)
            self.assertEqual((c.specialty, c.folder, c.rule), ("nephrology", "Medicine/Nephrology", "electrolyte→nephrology"), q)
        for q in ("鈣離子通道阻斷劑的選擇", "低血糖處置", "SIADH 診斷"):
            self.assertNotEqual(obsidian.classify(q, "", endo).rule, "electrolyte→nephrology", q)
        self.assertEqual(obsidian.classify("低血鈉", "", ()).folder, "Medicine/Nephrology")  # no taxonomy

    def test_acid_base_questions_route_to_nephrology_except_dka(self):
        specs = obsidian.specialties_from_mapping({"specialties": {
            "endocrinology": {"obsidian_folder": "Medicine/Endocrinology", "strong_keywords": ["dka", "酮酸中毒", "ketoacidosis"]},
            "nephrology": {"obsidian_folder": "Medicine/Nephrology", "strong_keywords": ["aki"]},
        }})
        for q in ("酸鹼不平衡判讀", "代謝性酸中毒鑑別診斷", "呼吸性鹼中毒", "陰離子間隙怎麼算",
                  "metabolic acidosis workup", "Acid-base interpretation", "anion gap", "乳酸中毒處置",
                  "ABG 判讀", "abg怎麼看", "VBG 可以取代 ABG 嗎", "serial ABGs", "動脈血氣體分析", "血液氣體判讀",
                  "血氣分析步驟", "arterial blood gas interpretation"):
            c = obsidian.classify(q, "", specs)
            self.assertEqual((c.folder, c.rule), ("Medicine/Nephrology", "acid-base→nephrology"), q)
        for q in ("糖尿病酮酸中毒處置", "DKA 輸液", "diabetic ketoacidosis"):
            c = obsidian.classify(q, "", specs)
            self.assertEqual(c.specialty, "endocrinology", q)
            self.assertEqual(c.rule, "", q)
        self.assertEqual(obsidian.classify("DKA 合併高血鉀", "", specs).rule, "electrolyte→nephrology")
        for q in ("血氣胸處置", "Rabgap", "abgx"):
            self.assertNotEqual(obsidian.classify(q, "", specs).rule, "acid-base→nephrology", q)

    def test_antibiotic_questions_route_to_infectious_disease(self):
        specs = obsidian.specialties_from_mapping({"specialties": {
            "pulmonology": {"obsidian_folder": "Medicine/Pulmonology", "strong_keywords": ["肺炎", "pneumonia"]},
            "infectious_disease": {"obsidian_folder": "Medicine/Infectious_Disease", "strong_keywords": ["sepsis"]},
        }})
        for q in ("社區型肺炎經驗性抗生素選擇", "抗菌藥物怎麼選", "pneumonia antibiotic choice",
                  "Vancomycin 劑量", "Piperacillin-tazobactam 的使用時機", "meropenem vs cefepime",
                  "levofloxacin 副作用", "TMP-SMX 預防", "azithromycin 與 QT", "cephalexin 劑量",
                  "cephalosporin 過敏"):
            c = obsidian.classify(q, "", specs)
            self.assertEqual((c.folder, c.rule), ("Medicine/Infectious_Disease", "antibiotic→infectious_disease"), q)
        for q in ("社區型肺炎診斷", "抗凝血劑選擇", "抗病毒藥物", "cephalgia 頭痛", "cephalic vein 置管"):
            self.assertNotEqual(obsidian.classify(q, "", specs).rule, "antibiotic→infectious_disease", q)
        # earlier rules win when both apply
        self.assertEqual(obsidian.classify("高血鉀與 TMP-SMX", "", specs).rule, "electrolyte→nephrology")

    def test_rule_survives_folder_resolution_and_is_recorded(self):
        with tempfile.TemporaryDirectory() as d:
            path = _write(_vault(d), question="#c 低血鈉處置", job_id="claude-na000001")
            self.assertEqual(path.parent.relative_to(d).as_posix(), "Medicine/4-Nephrology")
            text = path.read_text(encoding="utf-8")
            self.assertIn('classification_rule: "electrolyte→nephrology"', text)
            other = _write(_vault(Path(d, "v2")), job_id="claude-x0000001")
            self.assertNotIn("classification_rule", other.read_text(encoding="utf-8"))

    def test_disabled_without_vault_and_missing_vault_raises(self):
        with patch.dict(os.environ, {"MEDMAIL_OBSIDIAN_VAULT": "off", "OBSIDIAN_VAULT_PATH": "/x"}):
            self.assertIsNone(_write(None))
        with self.assertRaises(FileNotFoundError):
            _write(Path("/nonexistent/vault"))

    def test_backfill_skips_test_jobs(self):
        with tempfile.TemporaryDirectory() as d:
            data, vault = Path(d, "data"), _vault(Path(d, "vault"))
            store = JobStore(data)
            for job_id, model in (("hermes-1", "gpt"), ("hermes-2", "system-test"), ("hermes-3", "gpt")):
                store.create(AnswerJob(question="高血鉀", answer_markdown="ans", model=model,
                                       created_at="2026-12-01T00:00:00+00:00", job_id=job_id))
            store.move("hermes-1", "submitted")
            with patch.object(obsidian, "load_specialties", return_value=SPECS):
                results = dict(obsidian.backfill(data, vault=vault, skip_jobs=["hermes-3"]))
            self.assertEqual(results["hermes-2"], "skipped")
            self.assertEqual(results["hermes-3"], "skipped")
            self.assertTrue(Path(results["hermes-1"]).is_file())


if __name__ == "__main__":
    unittest.main()
