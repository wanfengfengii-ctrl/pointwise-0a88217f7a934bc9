from dataclasses import dataclass
import sqlite3

from drafts.cards import DraftCard
from drafts.ranges import TextRange


@dataclass(frozen=True)
class DraftRevision:
    card_id: int
    version: int
    span: TextRange
    replacement: str
    source: str


class RevisionStore:
    def __init__(self, connection: sqlite3.Connection):
        self.connection = connection

    def append(self, card: DraftCard, span: TextRange, replacement: str, source: str) -> None:
        self.connection.execute(
            'INSERT INTO draft_revisions VALUES (?, ?, ?, ?, ?, ?)',
            (card.card_id, card.revision, span.start, span.end, replacement, source),
        )

    def changes_after(self, card_id: int, version: int) -> tuple[DraftRevision, ...]:
        rows = self.connection.execute(
            'SELECT version, start_offset, end_offset, replacement, source '
            'FROM draft_revisions WHERE card_id = ? AND version > ? ORDER BY version',
            (card_id, version),
        )
        return tuple(
            DraftRevision(card_id, revision, TextRange(start, end), replacement, source)
            for revision, start, end, replacement, source in rows
        )
