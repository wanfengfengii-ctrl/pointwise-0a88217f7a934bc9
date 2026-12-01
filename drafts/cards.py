from dataclasses import dataclass
import sqlite3

from catalog.cues import Cue, CueCatalog


class DraftConflict(ValueError):
    pass


@dataclass(frozen=True)
class DraftCard:
    cue: Cue
    text: str
    revision: int

    @property
    def card_id(self) -> int:
        return self.cue.card_id


class DraftStore:
    def __init__(self, connection: sqlite3.Connection):
        self.connection = connection
        self.catalog = CueCatalog(connection)

    def open_card(self, card_id: int) -> DraftCard:
        card = self.get_current(card_id)
        self.connection.execute(
            'INSERT INTO draft_cards(card_id, body, revision) VALUES (?, ?, 0) '
            'ON CONFLICT(card_id) DO NOTHING',
            (card_id, card.cue.original),
        )
        return card

    def get_current(self, card_id: int) -> DraftCard:
        cue = self.catalog.get(card_id)
        row = self.connection.execute(
            'SELECT body, revision FROM draft_cards WHERE card_id = ?', (card_id,)
        ).fetchone()
        if row is None:
            return DraftCard(cue, cue.original, 0)
        return DraftCard(cue, *row)

    def write_current(self, card: DraftCard, text: str) -> DraftCard:
        cursor = self.connection.execute(
            'UPDATE draft_cards SET body = ?, revision = revision + 1 '
            'WHERE card_id = ? AND revision = ?',
            (text, card.card_id, card.revision),
        )
        if cursor.rowcount != 1:
            raise DraftConflict('工作稿已改变，请重新打开后办理')
        return DraftCard(card.cue, text, card.revision + 1)
