"""Questions and their answers."""

import json
from dataclasses import asdict, dataclass

from app.storage.database import Database, format_time, utc_now


@dataclass(frozen=True)
class Source:
    """A copy of the cited chunk, so that old answers keep their sources."""

    number: int
    item_id: int
    type: str
    title: str | None
    url: str | None
    snippet: str
    score: float


@dataclass(frozen=True)
class Message:
    id: int
    question: str
    answered: bool
    answer: str
    sources: list[Source]
    created_at: str


class MessageStore:
    def __init__(self, database: Database) -> None:
        self._database = database

    def add(self, question: str, answered: bool, answer: str, sources: list[Source]) -> Message:
        created_at = format_time(utc_now())
        sources_json = json.dumps([asdict(source) for source in sources])
        with self._database.transaction() as connection:
            cursor = connection.execute(
                "INSERT INTO messages (question, answered, answer, sources, created_at) VALUES (?, ?, ?, ?, ?)",
                (question, answered, answer, sources_json, created_at),
            )
        return Message(cursor.lastrowid, question, answered, answer, sources, created_at)
