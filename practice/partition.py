"""连读练习的码点划界规则。

实录是一条无分隔字符串，位置一律按 Unicode 码点计，区间为零基半开
``[start, end)``。练习卡按冻结顺序排列，每张卡允许的实录段只能是：

* 冻结正文全文；
* 若该卡在开练习时获准省首字，则为冻结正文去掉第一个码点后的后缀。

每一段都必须非空。已核认区间把对应卡的段两端固定；教师在首认时锁定的
整段卡界则把所有内部边界固定。求解器判断当前状态是否仍能把整条实录完整
划给冻结顺序中的各卡，并枚举每张未核认卡当前可办的区间。
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass

UNSET = None


class PracticeNotFound(LookupError):
    pass


class PracticeConflict(ValueError):
    pass


@dataclass(frozen=True)
class CardReading:
    card_id: int
    text: str
    omit_first: bool


@dataclass(frozen=True)
class Span:
    card_id: int
    start: int
    end: int

    def as_tuple(self) -> tuple[int, int]:
        return self.start, self.end


def allowed_readings(text: str, omit_first: bool) -> tuple[str, ...]:
    """返回该卡可被实录认成的全部非空文字（全文恒在，省首读法需许可）。"""
    readings = [text]
    if omit_first and len(text) >= 2:
        suffix = text[1:]
        if suffix:
            readings.append(suffix)
    return tuple(readings)


def _credit_map(credits: Mapping[int, tuple[int, int]] | Sequence[Span]) -> dict[int, tuple[int, int]]:
    if isinstance(credits, Mapping):
        return dict(credits)
    return {item.card_id: (item.start, item.end) for item in credits}


def solve_partition(
    cards: Sequence[CardReading],
    transcript: str,
    credits: Mapping[int, tuple[int, int]] | Sequence[Span] = (),
    locked_cuts: Sequence[int] | None = None,
) -> tuple[tuple[int, int], ...] | None:
    """求一份完整划界；无解返回 ``None``。

    返回值按卡顺序给出每卡的实录区间。已核认卡的区间必须与其核认一致；
    ``locked_cuts`` 为长度 ``n-1`` 的内部卡界（码点偏移），给出时整段唯一。
    """
    credit_by_card = _credit_map(credits)
    length = len(transcript)
    count = len(cards)

    if locked_cuts is not None:
        cuts = tuple(locked_cuts)
        if len(cuts) != count - 1:
            return None
        boundaries = (0,) + cuts + (length,)
        if any(boundaries[i] >= boundaries[i + 1] for i in range(count)):
            return None
        spans: list[tuple[int, int]] = []
        for index, card in enumerate(cards):
            start, end = boundaries[index], boundaries[index + 1]
            if transcript[start:end] not in allowed_readings(card.text, card.omit_first):
                return None
            credited = credit_by_card.get(card.card_id)
            if credited is not None and credited != (start, end):
                return None
            spans.append((start, end))
        if set(credit_by_card) - {card.card_id for card in cards}:
            return None
        return tuple(spans)

    # 动态规划：处理完前 index 张卡后，当前卡界位于 pos。
    memo: dict[tuple[int, int], tuple[tuple[int, int], ...] | None] = {}

    def search(index: int, pos: int) -> tuple[tuple[int, int], ...] | None:
        key = (index, pos)
        if key in memo:
            return memo[key]
        if index == count:
            result: tuple[tuple[int, int], ...] | None = () if pos == length else None
            memo[key] = result
            return result
        card = cards[index]
        credited = credit_by_card.get(card.card_id)
        candidates: list[tuple[int, int, str]] = []
        if credited is not None:
            start, end = credited
            if pos != start or end <= start or end > length:
                memo[key] = None
                return None
            segment = transcript[start:end]
            if segment not in allowed_readings(card.text, card.omit_first):
                memo[key] = None
                return None
            candidates.append((start, end, segment))
        else:
            for reading in allowed_readings(card.text, card.omit_first):
                end = pos + len(reading)
                if end <= length and transcript[pos:end] == reading:
                    candidates.append((pos, end, reading))
        for start, end, _segment in candidates:
            witness = search(index + 1, end)
            if witness is not None:
                result = ((start, end),) + witness
                memo[key] = result
                return result
        memo[key] = None
        return None

    return search(0, 0)


def has_partition(
    cards: Sequence[CardReading],
    transcript: str,
    credits: Mapping[int, tuple[int, int]] | Sequence[Span] = (),
    locked_cuts: Sequence[int] | None = None,
) -> bool:
    return solve_partition(cards, transcript, credits, locked_cuts) is not None


def feasible_intervals(
    cards: Sequence[CardReading],
    transcript: str,
    credits: Mapping[int, tuple[int, int]] | Sequence[Span] = (),
    locked_cuts: Sequence[int] | None = None,
) -> dict[int, tuple[Span, ...]]:
    """每张未核认卡当前可办的全部区间（至少能扩展成一份完整划界）。"""
    credit_by_card = _credit_map(credits)
    length = len(transcript)
    result: dict[int, list[Span]] = {}

    if locked_cuts is not None:
        cuts = tuple(locked_cuts)
        boundaries = (0,) + cuts + (length,)
        for index, card in enumerate(cards):
            if card.card_id in credit_by_card:
                continue
            start, end = boundaries[index], boundaries[index + 1]
            if (
                start < end
                and transcript[start:end] in allowed_readings(card.text, card.omit_first)
            ):
                result[index] = [Span(card.card_id, start, end)]
        return {index: tuple(spans) for index, spans in result.items()}

    for index, card in enumerate(cards):
        if card.card_id in credit_by_card:
            continue
        found: set[tuple[int, int]] = set()
        for reading in allowed_readings(card.text, card.omit_first):
            width = len(reading)
            for start in range(0, length - width + 1):
                end = start + width
                if transcript[start:end] != reading:
                    continue
                trial = dict(credit_by_card)
                trial[card.card_id] = (start, end)
                if solve_partition(cards, transcript, trial, None) is not None:
                    found.add((start, end))
        result[index] = tuple(Span(card.card_id, start, end) for start, end in sorted(found))
    return {index: tuple(spans) for index, spans in result.items() if spans}
