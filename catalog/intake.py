from dataclasses import dataclass
import json
from pathlib import Path
import sqlite3

from catalog.cues import CueCatalog
from catalog.lessons import CatalogError, Lesson, LessonStore
from catalog.order import CueOrder


@dataclass(frozen=True)
class PacketCue:
    source_key: str
    name: str
    original: str


@dataclass(frozen=True)
class LessonPacket:
    lesson: Lesson
    cues: tuple[PacketCue, ...]
    order: tuple[str, ...]


def _text(value: object) -> str:
    if not isinstance(value, str):
        raise CatalogError('课程单的文字字段必须是字符串')
    value = value.replace('\r\n', '\n').replace('\r', '\n')
    if any(ord(character) < 32 and character not in '\n\t' for character in value):
        raise CatalogError('课程单含有不可显示的控制字符')
    return value


def load_lesson_packet(path: str | Path) -> LessonPacket:
    data = json.loads(Path(path).read_text(encoding='utf-8'))
    try:
        lesson = Lesson(_text(data['lesson_id']), _text(data['title']))
        if not isinstance(data['cues'], list) or not isinstance(data['order'], list):
            raise CatalogError('提示条和顺序必须是列表')
        cues = tuple(
            PacketCue(_text(row['key']), _text(row['name']), _text(row['text']))
            for row in data['cues']
        )
        order = tuple(_text(key) for key in data['order'])
    except (KeyError, TypeError) as error:
        raise CatalogError('课程单缺少必要字段') from error
    keys = {cue.source_key for cue in cues}
    if not keys or len(keys) != len(cues) or len(order) != len(keys) or set(order) != keys:
        raise CatalogError('课程单初始顺序必须恰好列出每张具名提示条')
    return LessonPacket(lesson, cues, order)


def initialize_catalog(connection: sqlite3.Connection, packet: LessonPacket) -> Lesson:
    lessons = LessonStore(connection)
    lesson_id = packet.lesson.lesson_id
    if lessons.add_if_missing(packet.lesson):
        catalog = CueCatalog(connection)
        for cue in packet.cues:
            catalog.register(lesson_id, cue.source_key, cue.name, cue.original)
        CueOrder(connection).arrange(lesson_id, packet.order)
    return lessons.require_lesson(lesson_id)
