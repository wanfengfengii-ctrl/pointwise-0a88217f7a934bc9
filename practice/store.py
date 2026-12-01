"""连读练习的持久化：练习单、冻结卡、核认、锁定卡界与结课件。"""

from dataclasses import dataclass
import sqlite3

from practice.partition import PracticeNotFound


@dataclass(frozen=True)
class PracticeCardRecord:
    card_id: int
    position: int
    name: str
    text: str
    omit_first: bool


@dataclass(frozen=True)
class PracticeCreditRecord:
    card_id: int
    start: int
    end: int


@dataclass(frozen=True)
class PracticeRecord:
    number: int
    lesson_id: str
    locked: bool
    cuts: tuple[int, ...]
    transcript: str | None
    finished: bool
    result_number: int | None
    cards: tuple[PracticeCardRecord, ...]
    credits: tuple[PracticeCreditRecord, ...]

    def card(self, card_id: int) -> PracticeCardRecord | None:
        return next((card for card in self.cards if card.card_id == card_id), None)

    def credit_for(self, card_id: int) -> PracticeCreditRecord | None:
        return next((credit for credit in self.credits if credit.card_id == card_id), None)


class PracticeStore:
    def __init__(self, connection: sqlite3.Connection):
        self.connection = connection

    def create(self, lesson_id: str, cards: tuple[PracticeCardRecord, ...]) -> PracticeRecord:
        cursor = self.connection.execute(
            'INSERT INTO practice_sets(lesson_id) VALUES (?)', (lesson_id,)
        )
        number = cursor.lastrowid
        self.connection.executemany(
            'INSERT INTO practice_cards(practice_number, position, card_id, name, body, omit_first) '
            'VALUES (?, ?, ?, ?, ?, ?)',
            (
                (number, card.position, card.card_id, card.name, card.text,
                 1 if card.omit_first else 0)
                for card in cards
            ),
        )
        return self.get(number)  # type: ignore[return-value]

    def get(self, number: int) -> PracticeRecord | None:
        row = self.connection.execute(
            'SELECT lesson_id, locked, transcript, finished, result_number '
            'FROM practice_sets WHERE practice_number = ?',
            (number,),
        ).fetchone()
        if row is None:
            return None
        lesson_id, locked, transcript, finished, result_number = row
        card_rows = self.connection.execute(
            'SELECT card_id, position, name, body, omit_first FROM practice_cards '
            'WHERE practice_number = ? ORDER BY position',
            (number,),
        ).fetchall()
        cards = tuple(
            PracticeCardRecord(card_id, position, name, body, bool(omit_first))
            for card_id, position, name, body, omit_first in card_rows
        )
        credit_rows = self.connection.execute(
            'SELECT pc.card_id, pc.start_offset, pc.end_offset FROM practice_credits pc '
            'JOIN practice_cards pcc ON pcc.practice_number = pc.practice_number '
            'AND pcc.card_id = pc.card_id '
            'WHERE pc.practice_number = ? ORDER BY pcc.position',
            (number,),
        ).fetchall()
        credits = tuple(PracticeCreditRecord(*item) for item in credit_rows)
        cut_rows = self.connection.execute(
            'SELECT offset FROM practice_cuts WHERE practice_number = ? ORDER BY boundary',
            (number,),
        ).fetchall()
        cuts = tuple(offset for (offset,) in cut_rows)
        return PracticeRecord(
            number=number,
            lesson_id=lesson_id,
            locked=bool(locked),
            cuts=cuts,
            transcript=transcript,
            finished=bool(finished),
            result_number=result_number,
            cards=cards,
            credits=credits,
        )

    def require(self, number: int) -> PracticeRecord:
        practice = self.get(number)
        if practice is None:
            raise PracticeNotFound(f'练习号 {number} 未找到')
        return practice

    def save_transcript(self, number: int, transcript: str) -> None:
        cursor = self.connection.execute(
            'UPDATE practice_sets SET transcript = ? WHERE practice_number = ? '
            'AND transcript IS NULL',
            (transcript, number),
        )
        if cursor.rowcount != 1:
            current = self.get(number)
            if current is None:
                raise PracticeNotFound(f'练习号 {number} 未找到')

    def lock_cuts(self, number: int, cuts: tuple[int, ...]) -> None:
        self.connection.executemany(
            'INSERT INTO practice_cuts(practice_number, boundary, offset) VALUES (?, ?, ?)',
            ((number, boundary, offset) for boundary, offset in enumerate(cuts, start=1)),
        )
        self.connection.execute(
            'UPDATE practice_sets SET locked = 1 WHERE practice_number = ?', (number,)
        )

    def add_credit(self, number: int, card_id: int, start: int, end: int) -> None:
        self.connection.execute(
            'INSERT INTO practice_credits(practice_number, card_id, start_offset, end_offset) '
            'VALUES (?, ?, ?, ?)',
            (number, card_id, start, end),
        )

    def create_result(self, number: int) -> int:
        cursor = self.connection.execute(
            'INSERT INTO practice_results(practice_number) VALUES (?)', (number,)
        )
        result_number = cursor.lastrowid
        self.connection.execute(
            'UPDATE practice_sets SET finished = 1, result_number = ? '
            'WHERE practice_number = ?',
            (result_number, number),
        )
        return result_number

    def get_result(self, result_number: int) -> tuple[PracticeRecord, int] | None:
        row = self.connection.execute(
            'SELECT practice_number FROM practice_results WHERE result_number = ?',
            (result_number,),
        ).fetchone()
        if row is None:
            return None
        practice = self.get(row[0])
        if practice is None:
            return None
        return practice, result_number

    def list_numbers(self) -> tuple[int, ...]:
        rows = self.connection.execute(
            'SELECT practice_number FROM practice_sets ORDER BY practice_number DESC'
        ).fetchall()
        return tuple(number for (number,) in rows)

    def list_result_numbers(self) -> tuple[int, ...]:
        rows = self.connection.execute(
            'SELECT result_number FROM practice_results ORDER BY result_number DESC'
        ).fetchall()
        return tuple(number for (number,) in rows)
