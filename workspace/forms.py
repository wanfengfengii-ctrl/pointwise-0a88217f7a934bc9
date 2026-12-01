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


@dataclass(frozen=True)
class PracticeIssueForm:
    lesson: str
    card_ids: tuple[int, ...]
    omit_ids: tuple[int, ...]
    mode: str | None


def parse_practice_issue_form(fields: Fields) -> PracticeIssueForm:
    lesson = one(fields, 'lesson')
    mode_values = fields.get('mode', [])
    if len(mode_values) > 1:
        raise FormError('表单须提供一个 mode')
    mode = mode_values[0] if mode_values else None
    if mode is not None and mode != 'practice':
        raise FormError('mode 只支持 practice')
    card_ids = tuple(_integer(value, 'cards', 1) for value in fields.get('cards', []))
    if not card_ids:
        raise FormError('请选择至少一张原卡')
    if len(set(card_ids)) != len(card_ids):
        raise FormError('每张原卡只选一次')
    omit_ids = tuple(_integer(value, 'omit_first', 1) for value in fields.get('omit_first', []))
    if len(set(omit_ids)) != len(omit_ids):
        raise FormError('每张原卡的省首字许可至多提交一次')
    return PracticeIssueForm(lesson, card_ids, omit_ids, mode)


def parse_practice_record_form(fields: Fields) -> tuple[int, str]:
    number = object_id(fields, 'number')
    transcript = one(fields, 'transcript').replace('\r\n', '\n').replace('\r', '\n')
    if any(ord(character) < 32 and character not in '\n\t' for character in transcript):
        raise FormError('实录含有不可显示的控制字符')
    return number, transcript


@dataclass(frozen=True)
class PracticeCreditForm:
    number: int
    card_id: int
    start: int
    end: int


def parse_practice_credit_form(fields: Fields) -> PracticeCreditForm:
    return PracticeCreditForm(
        number=object_id(fields, 'number'),
        card_id=object_id(fields, 'card'),
        start=_integer(one(fields, 'start'), 'start', 0),
        end=_integer(one(fields, 'end'), 'end', 0),
    )


def parse_credit_cuts(fields: Fields, card_count: int) -> tuple[int, ...] | None:
    """解析首认时可选的整段卡界 cut1…cut(n-1)。

    完全未送卡界（或所有卡界留空）表示不锁定整段；部分填写或卡界数量不符
    视为表单错误。
    """
    cut_names = {name for name in fields if re.fullmatch(r'cut[0-9]+', name)}
    if not cut_names:
        return None
    raw: dict[int, str] = {}
    for name in cut_names:
        values = fields[name]
        if len(values) != 1:
            raise FormError(f'表单须提供一个 {name}')
        raw[int(name[3:])] = values[0].strip()
    expected = set(range(1, card_count))
    if set(raw) != expected:
        raise FormError(
            f'三张及以上卡片的整段锁定须按顺序提供 cut1 至 cut{card_count - 1}，'
            f'本次为 {card_count} 张卡'
        )
    texts = [raw[boundary] for boundary in range(1, card_count)]
    if all(text == '' for text in texts):
        return None
    if any(text == '' for text in texts):
        raise FormError('锁定整段划界时须填写全部内部卡界')
    return tuple(_integer(text, f'cut{boundary}', 1)
                 for boundary, text in enumerate(texts, start=1))


def parse_practice_number(fields: Fields, name: str = 'number') -> int:
    return object_id(fields, name)
