from collections.abc import Sequence

from catalog.cues import Cue, CueCatalog
from catalog.order import CueOrder


class CardSelectionError(ValueError):
    pass


def select_cards_in_order(
    catalog: CueCatalog, order: CueOrder, lesson_id: str, card_ids: Sequence[int]
) -> tuple[Cue, ...]:
    ordered = order.list_card_ids(lesson_id)
    requested = set(card_ids)
    if not requested or len(requested) != len(card_ids):
        raise CardSelectionError('请选择至少一张原卡且每张只选一次')
    if not requested.issubset(ordered):
        raise CardSelectionError('原卡必须属于本班当前领读顺序')
    return tuple(catalog.get(card_id) for card_id in ordered if card_id in requested)


def select_adjacent_cards(
    catalog: CueCatalog, order: CueOrder, lesson_id: str, first: int, second: int
) -> tuple[Cue, Cue]:
    if first == second:
        raise CardSelectionError('并排需要两张不同的原卡')
    left, right = select_cards_in_order(catalog, order, lesson_id, (first, second))
    ordered = order.list_card_ids(lesson_id)
    if ordered.index(right.card_id) != ordered.index(left.card_id) + 1:
        raise CardSelectionError('两张原卡在当前领读顺序中不相邻')
    return left, right
