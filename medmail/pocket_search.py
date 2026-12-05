"""Local, bounded Pocket Medicine lookup. Index lives in ignored private data/."""
import argparse
import json
import re
import sqlite3
from pathlib import Path

ALIASES = {  # Chinese topic -> English term used in Pocket Medicine (verified against the index)
    '低血鈉': 'hyponatremia', '低鈉': 'hyponatremia', '高血鈉': 'hypernatremia', '高血鉀': 'hyperkalemia',
    '低血鉀': 'hypokalemia', '心衰竭': 'heart failure', '心衰': 'heart failure', '肺炎': 'pneumonia',
    '敗血症': 'sepsis', '急性腎損傷': 'acute kidney injury', '急性腎衰竭': 'acute kidney injury', '腎衰竭': 'renal failure',
    '肺栓塞': 'pulmonary embolism', '心房顫動': 'atrial fibrillation', '房顫': 'atrial fibrillation', '糖尿病': 'diabetes',
    '肝硬化': 'cirrhosis', '氣喘': 'asthma', '酸中毒': 'acidosis', '鹼中毒': 'alkalosis',
    '高血壓': 'hypertension', '急性冠心症': 'acute coronary syndrome', '心肌梗塞': 'myocardial infarction', '穩定型心絞痛': 'stable angina',
    '心絞痛': 'angina', '心包膜炎': 'pericarditis', '心包膜填塞': 'tamponade', '主動脈剝離': 'aortic dissection',
    '主動脈狹窄': 'aortic stenosis', '二尖瓣逆流': 'mitral regurgitation', '感染性心內膜炎': 'endocarditis', '心內膜炎': 'endocarditis',
    '心肌病變': 'cardiomyopathy', '昏厥': 'syncope', '暈厥': 'syncope', '心室頻脈': 'ventricular tachycardia',
    '心搏過緩': 'bradycardia', '高血脂': 'dyslipidemia', '肺高壓': 'pulmonary hypertension', '深部靜脈栓塞': 'deep vein thrombosis',
    '靜脈栓塞': 'venous thromboembolism', '慢性阻塞性肺病': 'copd', '肺阻塞': 'copd', '急性呼吸窘迫': 'ards',
    '間質性肺病': 'interstitial lung disease', '肋膜積水': 'pleural effusion', '胸水': 'pleural effusion', '氣胸': 'pneumothorax',
    '咳血': 'hemoptysis', '肺結節': 'pulmonary nodule', '休克': 'shock', '呼吸衰竭': 'respiratory failure',
    '類肉瘤': 'sarcoidosis', '腸胃道出血': 'gastrointestinal bleeding', '消化道出血': 'gastrointestinal bleeding', '上消化道出血': 'gastrointestinal bleeding',
    '胰臟炎': 'pancreatitis', '膽道炎': 'cholangitis', '膽囊炎': 'cholecystitis', '腹水': 'ascites',
    '肝性腦病': 'hepatic encephalopathy', '肝腦病變': 'hepatic encephalopathy', '急性肝衰竭': 'acute liver failure', '肝炎': 'hepatitis',
    'B型肝炎': 'hepatitis b', 'C型肝炎': 'hepatitis c', '發炎性腸道疾病': 'inflammatory bowel disease', '腹瀉': 'diarrhea',
    '食道靜脈瘤': 'varices', '靜脈瘤': 'varices', '肝功能異常': 'abnormal liver tests', '自發性細菌性腹膜炎': 'spontaneous bacterial peritonitis',
    '消化性潰瘍': 'peptic ulcer', '慢性腎臟病': 'chronic kidney disease', '腎病症候群': 'nephrotic syndrome', '腎絲球腎炎': 'glomerulonephritis',
    '腎結石': 'nephrolithiasis', '低血鈣': 'hypocalcemia', '高血鈣': 'hypercalcemia', '低血鎂': 'hypomagnesemia',
    '高血磷': 'phosphate', '低血磷': 'phosphate', '代謝性酸中毒': 'metabolic acidosis', '代謝性鹼中毒': 'metabolic alkalosis',
    '透析': 'dialysis', '腎小管酸中毒': 'renal tubular acidosis', '貧血': 'anemia', '缺鐵性貧血': 'iron deficiency',
    '血小板低下': 'thrombocytopenia', '血小板減少': 'thrombocytopenia', '瀰漫性血管內凝血': 'disseminated intravascular coagulation', '血栓性血小板低下紫斑': 'thrombotic thrombocytopenic purpura',
    '溶血性貧血': 'hemolytic anemia', '嗜中性球低下發燒': 'neutropenic fever', '發燒性嗜中性球低下': 'neutropenic fever', '多發性骨髓瘤': 'multiple myeloma',
    '白血病': 'leukemia', '淋巴瘤': 'lymphoma', '腫瘤溶解症候群': 'tumor lysis syndrome', '抗凝血': 'anticoagulation',
    '輸血': 'transfusion', '肝素誘發血小板低下': 'heparin-induced thrombocytopenia', '泌尿道感染': 'urinary tract infection', '腦膜炎': 'meningitis',
    '蜂窩性組織炎': 'cellulitis', '骨髓炎': 'osteomyelitis', '菌血症': 'bacteremia', '結核': 'tuberculosis',
    '愛滋': 'hiv', '不明熱': 'fever of unknown origin', '困難梭狀桿菌': 'clostridioides difficile', '糖尿病酮酸中毒': 'diabetic ketoacidosis',
    '酮酸中毒': 'diabetic ketoacidosis', '高滲透壓高血糖': 'hyperosmolar', '甲狀腺亢進': 'hyperthyroidism', '甲狀腺機能亢進': 'hyperthyroidism',
    '甲狀腺低下': 'hypothyroidism', '甲狀腺機能低下': 'hypothyroidism', '腎上腺功能不全': 'adrenal insufficiency', '庫欣': 'cushing',
    '低血糖': 'hypoglycemia', '骨質疏鬆': 'osteoporosis', '副甲狀腺': 'parathyroid', '嗜鉻細胞瘤': 'pheochromocytoma',
    '類風濕性關節炎': 'rheumatoid arthritis', '紅斑性狼瘡': 'systemic lupus erythematosus', '狼瘡': 'lupus', '痛風': 'gout',
    '血管炎': 'vasculitis', '巨細胞動脈炎': 'giant cell arteritis', '僵直性脊椎炎': 'ankylosing spondylitis', '硬皮症': 'systemic sclerosis',
    '中風': 'stroke', '腦中風': 'stroke', '癲癇': 'seizure', '譫妄': 'delirium',
    '意識改變': 'altered mental status', '頭痛': 'headache', '重症肌無力': 'myasthenia gravis', '巴金森': 'parkinson',
    '失智': 'dementia', '暈眩': 'dizziness', '脊髓壓迫': 'spinal cord compression',
}
STOP = {'medical', 'pocket', 'medicine', 'the', 'and', 'for', 'with', 'how', 'what', 'treatment', 'management', 'diagnosis', 'gpt'}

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
    # Most specific Chinese topic first; drop keys contained in a longer match
    # (糖尿病酮酸中毒 must not also search 糖尿病 and 酸中毒).
    keys = sorted((k for k in ALIASES if k.lower() in q), key=len, reverse=True)
    keys = [k for k in keys if not any(k != other and k in other for other in keys)]
    result = [ALIASES[k] for k in keys]
    result += [x.lower() for x in re.findall(r'[A-Za-z][A-Za-z0-9-]{2,}', q) if x.lower() not in STOP]
    return list(dict.fromkeys(result))[:12]

def search(db, question):
    """Up to three ~1000-character excerpts from the best chapter pages."""
    words, pages = chapter_pages(db, question, max_pages=3, section_pages=3)
    result = []
    for page in pages:
        body, match = page['text'], None
        for term in words:
            match = re.search(re.escape(term), body, re.I)
            if match:
                break
        start = max(0, match.start() - 300) if match else 0
        result.append({'page': page['page'], 'text': body[start:start + 1000]})
    return result


def chapter_pages(db, question, max_hits=4, max_pages=8, gap=2, section_pages=5):
    """Full text of the best-matching body pages for supplementing a note.

    Returns (terms, pages) where pages is a sorted list of {'page', 'text'}. A topic
    heading page plus the following pages are preferred; otherwise the best-ranked
    pages are used, with small gaps (<= ``gap`` pages) filled so text reads in order.
    """
    words = terms(question)
    if not words or not Path(db).is_file():
        return words, []
    connection = sqlite3.connect(f'file:{Path(db).resolve()}?mode=ro', uri=True)
    try:
        # Pocket Medicine opens each topic with an ALL-CAPS heading line; when one
        # exists, read that page and the next few in order (the chapter itself).
        wanted = set()
        for term in words:
            query = '"' + term.replace('"', '""') + '"'
            heading = re.compile(r'(?:^|\n)\s*' + re.escape(term.upper()) + r'\b')
            starts = sorted(int(page) for page, body in connection.execute(
                'SELECT page, body FROM pages WHERE pages MATCH ? AND CAST(page AS INTEGER) > 15', (query,))
                if heading.search(body) and not is_back_matter(body))
            if starts:  # the most specific term with a chapter heading wins
                wanted.update(range(starts[0], starts[0] + section_pages))
                break
        if wanted:
            return words, _bodies(connection, sorted(wanted)[:max_pages])
        hits = []
        for term in words:
            query = '"' + term.replace('"', '""') + '"'
            for page, body in connection.execute('SELECT page, body FROM pages WHERE pages MATCH ? AND CAST(page AS INTEGER) > 15 ORDER BY rank LIMIT 30', (query,)):
                page = int(page)
                if page not in hits and not is_back_matter(body):
                    hits.append(page)
                if len(hits) >= max_hits:
                    break
            if len(hits) >= max_hits:
                break
        wanted = set(hits)
        ordered = sorted(hits)
        for left, right in zip(ordered, ordered[1:]):
            if 1 < right - left <= gap + 1:
                wanted.update(range(left + 1, right))
        return words, _bodies(connection, sorted(wanted)[:max_pages])
    finally:
        connection.close()


def _bodies(connection, pages):
    result = []
    for page in pages:
        row = connection.execute('SELECT body FROM pages WHERE CAST(page AS INTEGER) = ?', (page,)).fetchone()
        if row and row[0].strip() and not is_back_matter(row[0]):
            result.append({'page': page, 'text': row[0]})
    return result


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('db')
    args = parser.parse_args()
    import sys
    question = sys.stdin.read(12000)
    print(json.dumps({'terms': terms(question), 'matches': search(args.db, question)}, ensure_ascii=False))

if __name__ == '__main__':
    main()
