from dataclasses import dataclass
import sqlite3

from catalog.lessons import CatalogError, LessonStore


class CueNotFound(LookupError):
    pass


@dataclass(frozen=True)
class Cue:
    card_id: int
    lesson_id: str
    source_key: str
    name: str
    original: str


class CueCatalog:
    def __init__(self, connection: sqlite3.Connection):
        self.connection = connection

    def register(self, lesson_id: str, source_key: str, name: str, original: str) -> Cue:
        LessonStore(self.connection).require_lesson(lesson_id)
        if not source_key or any(character.isspace() for character in source_key):
            raise CatalogError('提示条标识不能为空或包含空白')
        if not name.strip():
            raise CatalogError('提示条名称不能为空')
        self.connection.execute(
            'INSERT INTO cues(lesson_id, source_key, name, original) VALUES (?, ?, ?, ?) '
            'ON CONFLICT(lesson_id, source_key) DO NOTHING',
            (lesson_id, source_key, name, original),
        )
        row = self.connection.execute(
            'SELECT card_id, lesson_id, source_key, name, original FROM cues '
            'WHERE lesson_id = ? AND source_key = ?',
            (lesson_id, source_key),
        ).fetchone()
        return Cue(*row)

    def get(self, card_id: int) -> Cue:
        row = self.connection.execute(
            'SELECT card_id, lesson_id, source_key, name, original FROM cues WHERE card_id = ?',
            (card_id,),
        ).fetchone()
        if row is None:
            raise CueNotFound(f'未知原卡 {card_id}')
        return Cue(*row)

    def list_for_lesson(self, lesson_id: str) -> tuple[Cue, ...]:
        LessonStore(self.connection).require_lesson(lesson_id)
        rows = self.connection.execute(
            'SELECT card_id, lesson_id, source_key, name, original FROM cues '
            'WHERE lesson_id = ? ORDER BY card_id',
            (lesson_id,),
        )
        return tuple(Cue(*row) for row in rows)
