"""Write medical Q&A answers into the Obsidian vault, routed by clinical specialty.

Notes go to the user's numbered specialty folders ``Medicine/<N>-<Specialty>/YYYY/MM/`` but use a
distinct filename (``YYYY-MM-DD_QA_<topic>.md``) and ``note_type: "medical_qa"`` so they never
collide with ward SOAP drafts. The specialty taxonomy is read-only and borrowed from
ward_pipeline_runtime; when it is unavailable every note goes to the Unmapped folder.
"""
from __future__ import annotations

import json
import os
import re
import secrets
from dataclasses import dataclass, replace
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterable

DEFAULT_TAXONOMY_FILE = Path("/Users/morgan/ward_pipeline_runtime/taxonomy/clinical_specialty_map.yml")
UNMAPPED_FOLDER = "Medicine/Unmapped_Clinical_Domain"
NOTE_TYPE = "medical_qa"
_TAIPEI = timezone(timedelta(hours=8))
_MARKER_RE = re.compile(
    r"^\s*[#＃][cg](?=\s|$|[\u3400-\u9fff0-9]|(?-i:[A-Z]))"
    r"|(?:^|\s)(?:[#＃]gpt醫學|[#＃]醫學|[#＃]medical|/medmail|\[medmail\])(?=\s|$)", re.I)
_UNSAFE_RE = re.compile(r'[\\/:*?"<>|#^\[\]{}\x00-\x1f]+')
_ANSWER_SCAN_CHARS = 4000
_MIN_SCORE = 3

# (field, weight when found in the question, weight when found in the answer head)
_FIELD_WEIGHTS = (
    ("strong_keywords", 6, 2),
    ("obsidian_keywords", 4, 1),
    ("aliases", 4, 0),  # aliases are short abbreviations; too noisy inside long answers
    ("weak_clues", 2, 0),
    ("medications", 2, 0),
    ("labs_imaging", 1, 0),
    ("procedures", 1, 0),
)


@dataclass(frozen=True)
class Specialty:
    id: str
    folder: str
    terms: dict[str, tuple[str, ...]]


@dataclass(frozen=True)
class Classification:
    specialty: str
    folder: str
    score: int
    rule: str = ""  # name of a fixed routing rule that decided the specialty, if any


# Fixed routing rules, checked against the QUESTION only, before keyword scoring.
# User decision 2026-12-01: every electrolyte question goes to Nephrology.
_ELECTROLYTE_RE = re.compile(
    r"電解質|(?:低|高)血?(?:鈉|鉀|鈣|鎂|磷)|血(?:鈉|鉀|鈣|鎂|磷)|"
    r"(?<![a-z])(?:hypo|hyper)(?:natremia|kalemia|calcemia|magnesemia|phosphatemia)(?![a-z])|"
    r"(?<![a-z])electrolytes?(?![a-z])",
    re.I,
)
# User decision 2026-12-01: acid-base disorders and blood gas (ABG/VBG) interpretation also go
# to Nephrology, except diabetic
# ketoacidosis (DKA), which stays with keyword scoring (normally Endocrinology).
_ACID_BASE_RE = re.compile(
    r"酸鹼|酸中毒|鹼中毒|陰離子間隙|血液?氣體|動脈血氣|靜脈血氣|血氣分析|"  # not bare 血氣 (血氣胸)
    r"(?<![a-z])(?:acid[- ]?base|acidosis|alkalosis|acidemia|alkalemia|anion[- ]gap|delta[- ](?:gap|ratio)|"
    r"abgs?|vbgs?|(?:arterial |venous )?blood gas(?:es)?)(?![a-z])",
    re.I,
)
_KETOACIDOSIS_RE = re.compile(r"酮酸|ketoacidosis|(?<![a-z])dka(?![a-z])", re.I)
# User decision 2026-12-01: antibiotic selection questions go to Infectious Disease.
_ANTIBIOTIC_RE = re.compile(
    r"抗生素|抗菌藥|"
    r"(?<![a-z])(?:antibiotics?|antimicrobials?|carbapenems?|cephalosporins?|aminoglycosides?|"
    r"fluoroquinolones?|penicillins?|vancomycin|linezolid|daptomycin|colistin|tigecycline|"
    r"[a-z]*cillin|cef[a-z]+|cephalexin|cephalothin|cephazolin|[a-z]*penem|[a-z]*floxacin|[a-z]*micin|"
    r"(?:azithro|clarithro|erythro|clinda|genta|tobra|strepto)mycin|amikacin|"
    r"tmp[- /]?smx|bactrim|metronidazole|doxycycline|minocycline)(?![a-z])",
    re.I,
)
# (name, pattern, exclude pattern or None, specialty id, default folder)
_RULES = (
    ("electrolyte→nephrology", _ELECTROLYTE_RE, None, "nephrology", "Medicine/Nephrology"),
    ("acid-base→nephrology", _ACID_BASE_RE, _KETOACIDOSIS_RE, "nephrology", "Medicine/Nephrology"),
    ("antibiotic→infectious_disease", _ANTIBIOTIC_RE, None, "infectious_disease", "Medicine/Infectious_Disease"),
)


def vault_dir() -> Path | None:
    """Vault root, or None when export is disabled/unconfigured."""
    raw = os.environ.get("MEDMAIL_OBSIDIAN_VAULT") or os.environ.get("OBSIDIAN_VAULT_PATH") or ""
    if not raw.strip() or raw.strip().casefold() in {"0", "off", "false", "no"}:
        return None
    return Path(raw).expanduser()


def taxonomy_file() -> Path:
    return Path(os.environ.get("MEDMAIL_TAXONOMY_FILE", str(DEFAULT_TAXONOMY_FILE))).expanduser()


def _terms(values: Any) -> tuple[str, ...]:
    if not isinstance(values, list):
        return ()
    return tuple(dict.fromkeys(str(v).strip().casefold() for v in values if str(v).strip()))


def specialties_from_mapping(payload: dict[str, Any]) -> tuple[Specialty, ...]:
    items = payload.get("specialties") if isinstance(payload, dict) else None
    if not isinstance(items, dict):
        return ()
    result = []
    for specialty_id, item in items.items():
        if not isinstance(item, dict):
            continue
        folder = str(item.get("obsidian_folder") or "").strip().strip("/")
        if not folder.startswith("Medicine/") or ".." in folder:
            continue
        fields: dict[str, list[str]] = {}
        for name, _, _ in _FIELD_WEIGHTS:
            values = list(_terms(item.get(name)))
            for sub in item.get("subcategories") or []:
                if isinstance(sub, dict):
                    values.extend(_terms(sub.get(name)))
            fields[name] = values
        result.append(Specialty(str(specialty_id), folder,
                                {k: tuple(dict.fromkeys(v)) for k, v in fields.items()}))
    return tuple(result)


def load_specialties(path: Path | None = None) -> tuple[Specialty, ...]:
    """Read the ward taxonomy; any problem yields an empty taxonomy (everything Unmapped)."""
    try:
        import yaml  # available in the Hermes runtime; optional elsewhere
        payload = yaml.safe_load((path or taxonomy_file()).read_text(encoding="utf-8"))
    except Exception:
        return ()
    return specialties_from_mapping(payload or {})


def _contains(text: str, term: str) -> bool:
    if term.isascii():
        return re.search(r"(?<![a-z0-9])" + re.escape(term) + r"(?![a-z0-9])", text) is not None
    return term in text


def classify(question: str, answer: str, specialties: Iterable[Specialty]) -> Classification:
    for name, pattern, exclude, specialty_id, default_folder in _RULES:
        if pattern.search(question or "") and not (exclude and exclude.search(question or "")):
            specs = {spec.id: spec for spec in specialties}
            folder = specs[specialty_id].folder if specialty_id in specs else default_folder
            return Classification(specialty_id, folder, 0, rule=name)
    q = (question or "").casefold()
    a = (answer or "")[:_ANSWER_SCAN_CHARS].casefold()
    scores: list[tuple[int, Specialty]] = []
    for spec in specialties:
        score = 0
        for field, q_weight, a_weight in _FIELD_WEIGHTS:
            for term in spec.terms.get(field, ()):
                if _contains(q, term):
                    score += q_weight
                elif a_weight and _contains(a, term):
                    score += a_weight
        scores.append((score, spec))
    scores.sort(key=lambda pair: pair[0], reverse=True)
    if not scores or scores[0][0] < _MIN_SCORE:
        return Classification("unmapped", UNMAPPED_FOLDER, scores[0][0] if scores else 0)
    if len(scores) > 1 and scores[1][0] == scores[0][0]:
        return Classification("unmapped", UNMAPPED_FOLDER, scores[0][0])
    top_score, top = scores[0]
    return Classification(top.id, top.folder, top_score)


def resolve_folder(vault: Path, classification: Classification) -> Classification:
    """Map a taxonomy folder (``Medicine/Cardiology``) to the user's numbered vault folder
    (``Medicine/1-Cardiology``). The vault is the source of truth: a specialty without a
    numbered folder goes to Unmapped, so adding ``N-Name`` in Obsidian enables it."""
    if classification.folder == UNMAPPED_FOLDER:
        return classification
    parent, _, name = classification.folder.rpartition("/")
    pattern = re.compile(r"^\d+-" + re.escape(name) + r"$", re.I)
    try:
        matches = sorted(d.name for d in (vault / parent).iterdir() if d.is_dir() and pattern.match(d.name))
    except OSError:
        matches = []
    if matches:
        return replace(classification, folder=f"{parent}/{matches[0]}")
    return replace(classification, folder=UNMAPPED_FOLDER)


def topic_from_question(question: str, limit: int = 40) -> str:
    text = _MARKER_RE.sub(" ", question or "")
    text = _UNSAFE_RE.sub(" ", text)
    text = re.sub(r"\s+", "-", text.strip()).strip("-.")
    return text[:limit].rstrip("-.") or "medical-question"


def _local_date(created_at: str) -> datetime:
    try:
        stamp = datetime.fromisoformat(created_at.replace("Z", "+00:00"))
    except Exception:
        stamp = datetime.now(timezone.utc)
    if stamp.tzinfo is None:
        stamp = stamp.replace(tzinfo=timezone.utc)
    return stamp.astimezone(_TAIPEI)


def render_note(*, question: str, answer: str, job_id: str, created_at: str, model: str,
                route: str, mail_trigger: str, classification: Classification) -> str:
    local = _local_date(created_at)
    clean_question = _MARKER_RE.sub(" ", question or "").strip()
    tags = ["medical-qa"] + ([classification.specialty] if classification.specialty != "unmapped" else [])
    front = {
        "note_type": NOTE_TYPE,
        "job_id": job_id,
        "question": clean_question,
        "date": local.strftime("%Y-%m-%d"),
        "created_at": local.isoformat(timespec="seconds"),
        "model": model,
        "route": route,
        "mail_trigger": mail_trigger,
        "specialty": classification.specialty,
        "obsidian_folder": classification.folder,
        "classification_score": classification.score,
        "classification_rule": classification.rule or None,
        "needs_human_review": True,
    }
    lines = ["---"]
    for key, value in front.items():
        if value is None:
            continue
        lines.append(f"{key}: {json.dumps(value, ensure_ascii=False)}")
    lines.append("tags:")
    lines.extend(f"  - {json.dumps(tag, ensure_ascii=False)}" for tag in tags)
    lines.append("---")
    body = (answer or "").strip()
    return "\n".join(lines) + f"\n\n> [!question] 問題\n> {clean_question}\n\n{body}\n"


def _atomic_write(path: Path, text: str) -> None:
    tmp = path.with_name(".%s.%s.tmp" % (path.name, secrets.token_hex(4)))
    try:
        with open(tmp, "w", encoding="utf-8") as handle:
            handle.write(text)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp, path)
    finally:
        if tmp.exists():
            tmp.unlink()


def _note_job_id(path: Path) -> str | None:
    try:
        with path.open(encoding="utf-8") as handle:
            for _, line in zip(range(20), handle):
                if line.startswith("job_id:"):
                    return json.loads(line.split(":", 1)[1].strip())
    except Exception:
        return None
    return None


def write_note(*, question: str, answer: str, job_id: str, created_at: str, model: str,
               route: str, mail_trigger: str, vault: Path | None = None,
               specialties: Iterable[Specialty] | None = None) -> Path | None:
    """Write (or find the existing) note for ``job_id``. Returns None if export is disabled."""
    vault = vault or vault_dir()
    if vault is None:
        return None
    if not vault.is_dir():
        raise FileNotFoundError("Obsidian vault missing")
    specs = load_specialties() if specialties is None else tuple(specialties)
    classification = resolve_folder(vault, classify(question, answer, specs))
    # Find previous exports even after a user moves or renames a note, or while
    # older date-based paths are being migrated.
    medicine = vault / "Medicine"
    if medicine.is_dir():
        for existing in medicine.rglob("*.md"):
            if not existing.is_symlink() and _note_job_id(existing) == job_id:
                return existing
    folder = vault / classification.folder
    folder.mkdir(parents=True, exist_ok=True)
    base = topic_from_question(question)
    for name in (base + ".md", f"{base}_{job_id[-8:]}.md"):
        path = folder / name
        if path.exists():
            if _note_job_id(path) == job_id:
                return path  # replay: already exported
            continue
        _atomic_write(path, render_note(question=question, answer=answer, job_id=job_id,
                                        created_at=created_at, model=model, route=route,
                                        mail_trigger=mail_trigger, classification=classification))
        return path
    raise FileExistsError("note name collision")


def backfill(data_dir: Path, *, vault: Path | None = None, skip_models: Iterable[str] = ("system-test",),
             skip_jobs: Iterable[str] = ()) -> list[tuple[str, str]]:
    """Export every stored job (any state) whose note is missing. Returns (job_id, result)."""
    skip = {m.casefold() for m in skip_models}
    skip_ids = set(skip_jobs)
    specs = load_specialties()
    results = []
    for meta_path in sorted(Path(data_dir).glob("*/*/metadata.json")):
        try:
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
            job_id = str(meta.get("job_id") or meta_path.parent.name)
            if str(meta.get("model", "")).casefold() in skip or job_id in skip_ids:
                results.append((job_id, "skipped"))
                continue
            answer = (meta_path.parent / "answer.md").read_text(encoding="utf-8")
            question = str(meta.get("question", ""))
            explicit = _MARKER_RE.search(question) is not None
            path = write_note(question=question, answer=answer, job_id=job_id,
                              created_at=str(meta.get("created_at", "")), model=str(meta.get("model", "unknown")),
                              route="claude" if job_id.startswith("claude-") else "hermes",
                              mail_trigger="explicit" if explicit else "auto-detected",
                              vault=vault, specialties=specs)
            results.append((job_id, str(path) if path else "disabled"))
        except Exception as exc:
            results.append((meta_path.parent.name, "error: " + type(exc).__name__))
    return results
