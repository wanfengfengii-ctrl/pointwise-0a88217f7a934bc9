from issue.issued_cards import IssuedCardStore, IssuedSet


class IssuedSetNotFound(LookupError):
    pass


def read_issued_set(store: IssuedCardStore, number: int) -> IssuedSet:
    snapshot = store.load_snapshot(number)
    if snapshot is None:
        raise IssuedSetNotFound(f'领取号 {number} 未找到')
    return snapshot
