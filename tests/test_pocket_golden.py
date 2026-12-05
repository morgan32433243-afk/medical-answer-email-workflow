"""Regression checks against the private Pocket Medicine index (skipped when absent).

These catch silent retrieval failures such as the 2026-12-05 one, where AKI matched
the abbreviation list and index instead of the chapter, so the engine ignored it.
Expected pages are PDF page numbers of chapter headings in Pocket Medicine 9th ed.
Only page numbers are asserted; no book text is stored in this file.
"""
import unittest
from pathlib import Path

from medmail import pocket_search

INDEX = Path(__file__).resolve().parent.parent / "data" / "pocket_medicine" / "pages.sqlite3"

# question -> PDF page of the chapter heading that must come first
GOLDEN = {
    "#g 急性腎損傷": 304,
    "低血鈉": 291,
    "高血鉀處置": 302,
    "肝硬化": 261,
    "糖尿病酮酸中毒": 538,
    "腸胃道出血": 218,
    "代謝性酸中毒": 283,
    "心衰竭": 61,
    "肺炎": 435,
    "敗血症": 207,
    "心房顫動": 124,
    "TTP": 361,
}


@unittest.skipUnless(INDEX.is_file(), "private Pocket Medicine index not present")
class PocketGoldenTests(unittest.TestCase):
    def test_topics_land_on_their_chapter(self):
        for question, page in GOLDEN.items():
            with self.subTest(question=question):
                _, pages = pocket_search.chapter_pages(INDEX, question)
                self.assertTrue(pages, "no pages")
                self.assertEqual(pages[0]["page"], page)
                excerpts = pocket_search.search(INDEX, question)
                self.assertEqual(excerpts[0]["page"], page)

    def test_every_alias_finds_body_pages(self):
        for chinese, english in pocket_search.ALIASES.items():
            with self.subTest(alias=chinese):
                words, pages = pocket_search.chapter_pages(INDEX, english)
                self.assertTrue(pages, f"{chinese} -> {english} finds nothing")

    def test_back_matter_never_returned(self):
        for question in list(GOLDEN) + ["acute kidney injury", "AKI", "CKD"]:
            for page in pocket_search.chapter_pages(INDEX, question)[1]:
                self.assertFalse(716 <= page["page"] <= 762, (question, page["page"]))


if __name__ == "__main__":
    unittest.main()
