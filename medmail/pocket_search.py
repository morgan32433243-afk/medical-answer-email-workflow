"""Local, bounded Pocket Medicine lookup. Index lives in ignored private data/."""
import argparse
import json
import re
import sqlite3
from pathlib import Path

ALIASES = {
    '低血鈉': 'hyponatremia', '低鈉': 'hyponatremia', '高血鈉': 'hypernatremia',
    '高血鉀': 'hyperkalemia', '低血鉀': 'hypokalemia', '心衰竭': 'heart failure',
    '心衰': 'heart failure', '肺炎': 'pneumonia', '敗血症': 'sepsis',
    '急性腎損傷': 'acute kidney injury', '急性腎衰竭': 'acute kidney injury',
    '腎衰竭': 'renal failure', '肺栓塞': 'pulmonary embolism',
    '心房顫動': 'atrial fibrillation', '房顫': 'atrial fibrillation',
    '糖尿病': 'diabetes', '肝硬化': 'cirrhosis', '氣喘': 'asthma',
    '酸中毒': 'acidosis', '鹼中毒': 'alkalosis', '高血壓': 'hypertension',
}
STOP = {'medical', 'the', 'and', 'for', 'with', 'how', 'what', 'treatment', 'management', 'diagnosis', 'gpt'}

_ABBREVIATION_LINE = re.compile(r'^[A-Z][A-Za-z0-9/&.\-]{1,6}$')
_INDEX_REF = re.compile(r'\b(?:\d{1,2}|[A-Z])-\d{1,2}\b')


def is_back_matter(body):
    """Abbreviation lists and the index mention every term but teach nothing; they
    used to outrank the real chapter (e.g. AKI ranked index pages above 4-x)."""
    lines = [line.strip() for line in body.splitlines()]
    if sum(bool(_ABBREVIATION_LINE.match(line)) for line in lines) >= 15:
        return True
    return len(_INDEX_REF.findall(body)) >= 15


def terms(question):
    q = question.lower()
    result = [v for k, v in ALIASES.items() if k in q]
    result += [x.lower() for x in re.findall(r'[A-Za-z][A-Za-z0-9-]{2,}', q) if x.lower() not in STOP]
    return list(dict.fromkeys(result))[:12]

def search(db, question):
    words = terms(question)
    if not words or not Path(db).is_file():
        return []
    connection = sqlite3.connect(f'file:{Path(db).resolve()}?mode=ro', uri=True)
    try:
        found = {}
        for term in words:
            query = '"' + term.replace('"', '""') + '"'
            for page, body in connection.execute('SELECT page, body FROM pages WHERE pages MATCH ? AND CAST(page AS INTEGER) > 15 ORDER BY rank LIMIT 30', (query,)):
                if page not in found and not is_back_matter(body):
                    match = re.search(re.escape(term), body, re.I)
                    if match:
                        start = max(0, match.start() - 300)
                        found[page] = {'page': page, 'text': body[start:start + 1000]}
                if len(found) >= 3:
                    break
            if len(found) >= 3:
                break
        return list(found.values())
    finally:
        connection.close()

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('db')
    args = parser.parse_args()
    import sys
    question = sys.stdin.read(12000)
    print(json.dumps(search(args.db, question), ensure_ascii=False))

if __name__ == '__main__':
    main()
