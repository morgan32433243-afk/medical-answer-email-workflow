from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from typing import Any


@dataclass(frozen=True)
class ConversationMetadata:
    platform: str = "discord"
    conversation_id: str | None = None
    thread_id: str | None = None
    message_id: str | None = None
    channel_id: str | None = None


@dataclass(frozen=True)
class Attachment:
    name: str
    path: str | None = None
    media_type: str | None = None
    embed_in_html: bool = False
    alt_text: str | None = None


@dataclass(frozen=True)
class AnswerJob:
    question: str
    answer_markdown: str
    model: str
    created_at: str
    conversation: ConversationMetadata = field(default_factory=ConversationMetadata)
    attachments: tuple[Attachment, ...] = ()
    job_id: str | None = None

    @classmethod
    def from_mapping(cls, value: dict[str, Any]) -> "AnswerJob":
        conversation = ConversationMetadata(**value.get("conversation", {}))
        attachments = tuple(Attachment(**item) for item in value.get("attachments", []))
        created_at = value.get("created_at") or datetime.now(timezone.utc).isoformat()
        return cls(question=value["question"], answer_markdown=value["answer_markdown"],
                   model=value.get("model", "unknown"), created_at=created_at,
                   conversation=conversation, attachments=attachments, job_id=value.get("job_id"))

    def to_mapping(self) -> dict[str, Any]:
        return asdict(self)
