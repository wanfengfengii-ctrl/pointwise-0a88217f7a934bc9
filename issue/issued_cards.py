from collections.abc import Sequence
from dataclasses import dataclass
import sqlite3


@dataclass(frozen=True)
class IssuedCard:
    card_id: int
    position: int
    name: str
    text: str


@dataclass(frozen=True)
class IssuedSet:
    number: int
    lesson_id: str
    cards: tuple[IssuedCard, ...]


class IssuedCardStore:
    def __init__(self, connection: sqlite3.Connection):
        self.connection = connection

    def save_snapshot(self, lesson_id: str, cards: Sequence[IssuedCard]) -> IssuedSet:
        cursor = self.connection.execute('INSERT INTO issued_sets(lesson_id) VALUES (?)', (lesson_id,))
        number = cursor.lastrowid
        self.connection.executemany(
            'INSERT INTO issued_cards(number, position, card_id, name, body) VALUES (?, ?, ?, ?, ?)',
            ((number, card.position, card.card_id, card.name, card.text) for card in cards),
        )
        return IssuedSet(number, lesson_id, tuple(cards))

    def load_snapshot(self, number: int) -> IssuedSet | None:
        row = self.connection.execute(
            'SELECT lesson_id FROM issued_sets WHERE number = ?', (number,)
        ).fetchone()
        if row is None:
            return None
        rows = self.connection.execute(
            'SELECT card_id, position, name, body FROM issued_cards WHERE number = ? ORDER BY position',
            (number,),
        )
        return IssuedSet(number, row[0], tuple(IssuedCard(*card) for card in rows))
