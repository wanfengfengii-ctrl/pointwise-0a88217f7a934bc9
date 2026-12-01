from collections.abc import Sequence
from dataclasses import dataclass
import sqlite3

from drafts.ranges import TextRange


class PendingNotFound(LookupError):
    pass


class ResolutionConflict(ValueError):
    pass


@dataclass(frozen=True)
class PendingSpan:
    card_id: int
    revision: int
    span: TextRange


@dataclass(frozen=True)
class PendingReplacement:
    pending_id: int
    proof_id: int
    left: PendingSpan
    right: PendingSpan
    replacement: str
    target_id: int | None

    @property
    def candidates(self) -> tuple[int, int]:
        return self.left.card_id, self.right.card_id

    @property
    def spans(self) -> tuple[PendingSpan, PendingSpan]:
        return self.left, self.right


_COLUMNS = (
    'pending_id, proof_id, left_id, right_id, left_revision, right_revision, '
    'left_start, left_end, right_start, right_end, replacement, target_id'
)


def _replacement(row: tuple) -> PendingReplacement:
    pending_id, proof_id, left, right, lv, rv, ls, le, rs, re, text, target = row
    return PendingReplacement(
        pending_id, proof_id, PendingSpan(left, lv, TextRange(ls, le)),
        PendingSpan(right, rv, TextRange(rs, re)), text, target,
    )


class PendingStore:
    def __init__(self, connection: sqlite3.Connection):
        self.connection = connection

    def add(
        self, proof_id: int, left: PendingSpan, right: PendingSpan, replacement: str
    ) -> PendingReplacement:
        cursor = self.connection.execute(
            'INSERT INTO pending_replacements(proof_id, left_id, right_id, left_revision, '
            'right_revision, left_start, left_end, right_start, right_end, replacement) '
            'VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)',
            (proof_id, left.card_id, right.card_id, left.revision, right.revision,
             left.span.start, left.span.end, right.span.start, right.span.end, replacement),
        )
        return self.get(cursor.lastrowid)

    def get(self, pending_id: int) -> PendingReplacement:
        row = self.connection.execute(
            f'SELECT {_COLUMNS} FROM pending_replacements WHERE pending_id = ?', (pending_id,)
        ).fetchone()
        if row is None:
            raise PendingNotFound('待归属改写未找到')
        return _replacement(row)

    def for_proof(self, proof_id: int) -> PendingReplacement | None:
        row = self.connection.execute(
            f'SELECT {_COLUMNS} FROM pending_replacements WHERE proof_id = ?', (proof_id,)
        ).fetchone()
        return None if row is None else _replacement(row)

    def list_open_for_cards(self, card_ids: Sequence[int]) -> tuple[PendingReplacement, ...]:
        if len(card_ids) == 0:
            return ()
        placeholders = ', '.join('?' for _ in card_ids)
        rows = self.connection.execute(
            f'SELECT {_COLUMNS} FROM pending_replacements WHERE target_id IS NULL '
            f'AND (left_id IN ({placeholders}) OR right_id IN ({placeholders})) ORDER BY pending_id',
            (*card_ids, *card_ids),
        )
        return tuple(_replacement(row) for row in rows)

    def mark_resolved(self, pending_id: int, target_id: int) -> PendingReplacement:
        cursor = self.connection.execute(
            'UPDATE pending_replacements SET target_id = ? '
            'WHERE pending_id = ? AND target_id IS NULL AND ? IN (left_id, right_id)',
            (target_id, pending_id, target_id),
        )
        if cursor.rowcount != 1:
            raise ResolutionConflict('待归属改写已结清或所选原卡无效')
        return self.get(pending_id)
