from collections.abc import Sequence
import sqlite3

from catalog.cues import CueCatalog
from catalog.lessons import CatalogError, LessonStore


class CueOrder:
    def __init__(self, connection: sqlite3.Connection):
        self.connection = connection

    def arrange(self, lesson_id: str, source_keys: Sequence[str]) -> tuple[int, ...]:
        catalog = CueCatalog(self.connection).list_for_lesson(lesson_id)
        if not source_keys or len(set(source_keys)) != len(source_keys):
            raise CatalogError('请选择至少一张原卡且每张只编排一次')
        by_key = {cue.source_key: cue.card_id for cue in catalog}
        missing = [key for key in source_keys if key not in by_key]
        if missing:
            raise CatalogError(f'未知提示条 {", ".join(missing)}')
        card_ids = tuple(by_key[key] for key in source_keys)
        self.connection.execute('DELETE FROM cue_order WHERE lesson_id = ?', (lesson_id,))
        self.connection.executemany(
            'INSERT INTO cue_order(lesson_id, position, card_id) VALUES (?, ?, ?)',
            ((lesson_id, position, card_id) for position, card_id in enumerate(card_ids, 1)),
        )
        return card_ids

    def list_card_ids(self, lesson_id: str) -> tuple[int, ...]:
        LessonStore(self.connection).require_lesson(lesson_id)
        rows = self.connection.execute(
            'SELECT card_id FROM cue_order WHERE lesson_id = ? ORDER BY position',
            (lesson_id,),
        )
        return tuple(card_id for (card_id,) in rows)
