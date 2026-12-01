from collections.abc import Sequence
import sqlite3

from catalog.cues import CueCatalog
from catalog.order import CueOrder
from catalog.selection import select_cards_in_order
from drafts.cards import DraftStore
from issue.eligibility import check_issue_eligibility
from issue.issued_cards import IssuedCard, IssuedCardStore, IssuedSet
from proofs.pending import PendingStore


class IssueRejected(ValueError):
    pass


class IssueService:
    def __init__(self, connection: sqlite3.Connection):
        self.catalog = CueCatalog(connection)
        self.order = CueOrder(connection)
        self.drafts = DraftStore(connection)
        self.pending = PendingStore(connection)
        self.issued = IssuedCardStore(connection)

    def issue_cards(self, lesson_id: str, card_ids: Sequence[int]) -> IssuedSet:
        selected = select_cards_in_order(self.catalog, self.order, lesson_id, card_ids)
        eligibility = check_issue_eligibility(
            self.drafts, self.pending, tuple(cue.card_id for cue in selected)
        )
        blocked = [state.card for state in eligibility if not state.ready]
        if blocked:
            cards = '、'.join(f'{card.cue.name}（原卡 {card.card_id}）' for card in blocked)
            raise IssueRejected(f'待归属，整件未签发：{cards}')
        positions = {
            card_id: position for position, card_id in enumerate(self.order.list_card_ids(lesson_id), 1)
        }
        snapshot = tuple(
            IssuedCard(state.card.card_id, positions[state.card.card_id],
                       state.card.cue.name, state.card.text)
            for state in eligibility
        )
        return self.issued.save_snapshot(lesson_id, snapshot)
