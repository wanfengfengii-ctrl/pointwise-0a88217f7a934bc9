from dataclasses import dataclass
import sqlite3


class CatalogError(ValueError):
    pass


class LessonNotFound(LookupError):
    pass


@dataclass(frozen=True)
class Lesson:
    lesson_id: str
    title: str


class LessonStore:
    def __init__(self, connection: sqlite3.Connection):
        self.connection = connection

    def add_if_missing(self, lesson: Lesson) -> bool:
        if not lesson.lesson_id.strip() or not lesson.title.strip():
            raise CatalogError('班次标识和名称不能为空')
        cursor = self.connection.execute(
            'INSERT INTO lessons VALUES (?, ?) ON CONFLICT(lesson_id) DO NOTHING',
            (lesson.lesson_id, lesson.title),
        )
        return cursor.rowcount == 1

    def require_lesson(self, lesson_id: str) -> Lesson:
        row = self.connection.execute(
            'SELECT lesson_id, title FROM lessons WHERE lesson_id = ?', (lesson_id,)
        ).fetchone()
        if row is None:
            raise LessonNotFound(f'未知班次 {lesson_id}')
        return Lesson(*row)
