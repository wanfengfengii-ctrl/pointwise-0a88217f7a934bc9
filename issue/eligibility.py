from collections.abc import Sequence
from dataclasses import dataclass

from drafts.cards import DraftCard, DraftStore
from proofs.pending import PendingStore


@dataclass(frozen=True)
class IssueEligibility:
    card: DraftCard
    pending_ids: tuple[int, ...]

    @property
    def ready(self) -> bool:
        return not self.pending_ids


def check_issue_eligibility(
    drafts: DraftStore, pending: PendingStore, card_ids: Sequence[int]
) -> tuple[IssueEligibility, ...]:
    blocking: dict[int, list[int]] = {card_id: [] for card_id in card_ids}
    for replacement in pending.list_open_for_cards(card_ids):
        for card_id in replacement.candidates:
            if card_id in blocking:
                blocking[card_id].append(replacement.pending_id)
    return tuple(
        IssueEligibility(drafts.get_current(card_id), tuple(blocking[card_id]))
        for card_id in card_ids
    )
