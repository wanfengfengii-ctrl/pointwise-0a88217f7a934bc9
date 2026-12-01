from dataclasses import dataclass
import sqlite3

from catalog.cues import CueCatalog
from catalog.order import CueOrder
from catalog.selection import select_adjacent_cards
from drafts.cards import DraftStore
from drafts.ranges import TextRange
from proofs.pending import PendingStore
from proofs.projection import ProjectedEdit


class ProofNotFound(LookupError):
    pass


class ProofConflict(ValueError):
    pass


@dataclass(frozen=True)
class PairedProof:
    proof_id: int
    lesson_id: str
    left_id: int
    right_id: int
    left_revision: int
    right_revision: int
    left_text: str
    right_text: str
    version: int
    separated: bool
    edits: tuple[ProjectedEdit, ...]

    @property
    def card_ids(self) -> tuple[int, int]:
        return self.left_id, self.right_id


def _span(start: int | None, end: int | None) -> TextRange | None:
    if start is None or end is None:
        return None
    return TextRange(start, end)


def _offsets(span: TextRange | None) -> tuple[int | None, int | None]:
    if span is None:
        return None, None
    return span.start, span.end


class ProofStore:
    def __init__(self, connection: sqlite3.Connection):
        self.connection = connection

    def open_pair(self, lesson_id: str, first: int, second: int) -> PairedProof:
        catalog = CueCatalog(self.connection)
        order = CueOrder(self.connection)
        left, right = select_adjacent_cards(catalog, order, lesson_id, first, second)
        card_ids = left.card_id, right.card_id
        if any(self.active_for_card(card_id) for card_id in card_ids):
            raise ProofConflict('原卡已有开放的校样，请先拆回')
        if PendingStore(self.connection).list_open_for_cards(card_ids):
            raise ProofConflict('请先确认原卡的待归属改写')
        drafts = DraftStore(self.connection)
        left_draft, right_draft = (drafts.open_card(card_id) for card_id in card_ids)
        cursor = self.connection.execute(
            'INSERT INTO proofs(lesson_id, left_id, right_id, left_revision, right_revision, '
            'left_text, right_text) VALUES (?, ?, ?, ?, ?, ?, ?)',
            (lesson_id, *card_ids, left_draft.revision, right_draft.revision,
             left_draft.text, right_draft.text),
        )
        return self.get_view(cursor.lastrowid)

    def get_view(self, proof_id: int) -> PairedProof:
        row = self.connection.execute(
            'SELECT proof_id, lesson_id, left_id, right_id, left_revision, right_revision, '
            'left_text, right_text, version, separated FROM proofs WHERE proof_id = ?',
            (proof_id,),
        ).fetchone()
        if row is None:
            raise ProofNotFound('校样未找到')
        rows = self.connection.execute(
            'SELECT start_offset, end_offset, replacement, left_start, left_end, right_start, right_end '
            'FROM proof_edits WHERE proof_id = ? ORDER BY version',
            (proof_id,),
        )
        edits = tuple(
            ProjectedEdit(TextRange(start, end), replacement, _span(ls, le), _span(rs, re))
            for start, end, replacement, ls, le, rs, re in rows
        )
        return PairedProof(*row[:-1], bool(row[-1]), edits)

    def active_for_card(self, card_id: int) -> int | None:
        row = self.connection.execute(
            'SELECT proof_id FROM proofs WHERE separated = 0 AND (left_id = ? OR right_id = ?)',
            (card_id, card_id),
        ).fetchone()
        return None if row is None else row[0]

    def list_open(self, lesson_id: str) -> tuple[int, ...]:
        rows = self.connection.execute(
            'SELECT proof_id FROM proofs WHERE lesson_id = ? AND separated = 0 ORDER BY proof_id',
            (lesson_id,),
        )
        return tuple(proof_id for (proof_id,) in rows)

    def record_edit(self, proof: PairedProof, edit: ProjectedEdit) -> PairedProof:
        if proof.edits and proof.edits[-1].crosses:
            raise ProofConflict('跨界改写已受理，请拆回后办理')
        cursor = self.connection.execute(
            'UPDATE proofs SET version = version + 1 '
            'WHERE proof_id = ? AND version = ? AND separated = 0',
            (proof.proof_id, proof.version),
        )
        if cursor.rowcount != 1:
            raise ProofConflict('校样已改变，请重新打开')
        self.connection.execute(
            'INSERT INTO proof_edits VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)',
            (proof.proof_id, proof.version + 1, edit.selection.start, edit.selection.end,
             edit.replacement, *_offsets(edit.left), *_offsets(edit.right)),
        )
        return self.get_view(proof.proof_id)

    def mark_separated(self, proof: PairedProof) -> None:
        cursor = self.connection.execute(
            'UPDATE proofs SET separated = 1 WHERE proof_id = ? AND version = ? AND separated = 0',
            (proof.proof_id, proof.version),
        )
        if cursor.rowcount != 1:
            raise ProofConflict('校样已改变，请重新打开')
