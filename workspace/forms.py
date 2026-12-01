from dataclasses import dataclass
import re
from urllib.parse import parse_qs

from drafts.edits import EditCommand
from drafts.ranges import TextRange


class FormError(ValueError):
    pass


Fields = dict[str, list[str]]


@dataclass(frozen=True)
class EditForm:
    kind: str
    object_id: int
    version: int
    command: EditCommand


def decode_fields(encoded: str) -> Fields:
    try:
        return parse_qs(encoded, keep_blank_values=True, strict_parsing=True,
                        encoding='utf-8', errors='strict', max_num_fields=512)
    except (UnicodeError, ValueError) as error:
        raise FormError('无法读取表单编码') from error


def one(fields: Fields, name: str) -> str:
    values = fields.get(name, [])
    if len(values) != 1:
        raise FormError(f'表单须提供一个 {name}')
    return values[0]


def _integer(value: str, name: str, minimum: int | None = None) -> int:
    if re.fullmatch(r'-?[0-9]{1,18}', value) is None:
        raise FormError(f'{name} 必须为整数')
    number = int(value)
    if minimum is not None and number < minimum:
        raise FormError(f'{name} 须大于等于 {minimum}')
    return number


def object_id(fields: Fields, name: str) -> int:
    return _integer(one(fields, name), name, 1)


def parse_guide_form(fields: Fields) -> tuple[str, tuple[str, ...]]:
    return one(fields, 'lesson'), tuple(one(fields, 'keys').split())


def parse_edit_form(fields: Fields) -> EditForm:
    kind = one(fields, 'kind')
    if kind not in {'card', 'proof'}:
        raise FormError('编辑对象必须为原卡或校样')
    version = _integer(one(fields, 'version'), 'version', 0)
    start = _integer(one(fields, 'start'), 'start')
    end = _integer(one(fields, 'end'), 'end')
    replacement = one(fields, 'replacement').replace('\r\n', '\n').replace('\r', '\n')
    if any(ord(character) < 32 and character not in '\n\t' for character in replacement):
        raise FormError('替换文字含有不可显示的控制字符')
    return EditForm(kind, object_id(fields, 'object'), version, EditCommand(TextRange(start, end), replacement))


def parse_pair_form(fields: Fields) -> tuple[str, int, int]:
    return one(fields, 'lesson'), object_id(fields, 'left'), object_id(fields, 'right')


def parse_separate_form(fields: Fields) -> int:
    return object_id(fields, 'proof')


def parse_resolution_form(fields: Fields) -> tuple[int, int]:
    return object_id(fields, 'pending'), object_id(fields, 'target')


def parse_issue_form(fields: Fields) -> tuple[str, tuple[int, ...]]:
    return one(fields, 'lesson'), tuple(_integer(value, 'cards', 1) for value in fields.get('cards', []))
