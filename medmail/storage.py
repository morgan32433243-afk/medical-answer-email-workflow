from __future__ import annotations

import json, os, re, secrets
from datetime import datetime, timezone
from pathlib import Path

from .models import AnswerJob
from .render import markdown_to_html


class JobStore:
    STATES = ("pending", "submitting", "submitted", "sent", "failed")

    def __init__(self, root: str | Path):
        self.root = Path(root)
        for name in (*self.STATES, "logs"):
            (self.root / name).mkdir(parents=True, exist_ok=True)

    @staticmethod
    def new_id() -> str:
        return datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ-") + secrets.token_hex(8)

    @staticmethod
    def _validate_id(job_id: str) -> str:
        if not isinstance(job_id, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,127}", job_id):
            raise ValueError("invalid job_id")
        if job_id in {".", ".."}:
            raise ValueError("invalid job_id")
        return job_id

    def _atomic(self, path: Path, value: str) -> None:
        tmp = path.with_name(".%s.%s.tmp" % (path.name, secrets.token_hex(4)))
        with open(tmp, "w", encoding="utf-8") as f:
            f.write(value); f.flush(); os.fsync(f.fileno())
        os.replace(tmp, path)

    def create(self, job: AnswerJob) -> str:
        job_id = self._validate_id(job.job_id or self.new_id())
        folder = self.root / "pending" / job_id
        if any((self.root / state / job_id).exists() for state in self.STATES):
            raise FileExistsError(job_id)
        folder.mkdir()
        data = job.to_mapping(); data["job_id"] = job_id; data["status"] = "pending"; data["artifacts"] = {"markdown": "answer.md", "html": "report.html"}
        try:
            self._atomic(folder / "answer.md", job.answer_markdown)
            self._atomic(folder / "report.html", markdown_to_html(job.answer_markdown, job.question))
            self._atomic(folder / "metadata.json", json.dumps(data, ensure_ascii=False, indent=2))
        except Exception:
            self.fail(job_id, "artifact creation failed")
            raise
        return job_id

    def locate(self, job_id: str) -> tuple[str, Path]:
        job_id = self._validate_id(job_id)
        matches = [
            (state, self.root / state / job_id)
            for state in self.STATES
            if (self.root / state / job_id).is_dir()
        ]
        if len(matches) != 1: raise FileNotFoundError(job_id)
        return matches[0]

    def metadata(self, job_id: str) -> dict:
        _, folder = self.locate(job_id)
        return json.loads((folder / "metadata.json").read_text(encoding="utf-8"))

    def move(self, job_id: str, state: str) -> Path:
        if state not in self.STATES:
            raise ValueError("invalid job state")
        old_state, folder = self.locate(job_id)
        if old_state == state: return folder
        destination = self.root / state / job_id
        os.replace(folder, destination)
        data = json.loads((destination / "metadata.json").read_text(encoding="utf-8")); data["status"] = state
        self._atomic(destination / "metadata.json", json.dumps(data, ensure_ascii=False, indent=2))
        return destination

    def fail(self, job_id: str, reason: str) -> Path:
        folder = self.move(job_id, "failed")
        self._atomic(folder / "error.txt", reason + "\n")
        return folder

    def retry(self, job_id: str) -> Path:
        state, _ = self.locate(job_id)
        if state != "failed": raise ValueError("only failed jobs may be retried")
        return self.move(job_id, "pending")
