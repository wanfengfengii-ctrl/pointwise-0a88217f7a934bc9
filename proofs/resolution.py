from dataclasses import dataclass

from drafts.cards import DraftCard, DraftStore
from drafts.edits import EditCommand, commit_card_edits
from drafts.ranges import TextRange, validate_range
from drafts.revisions import RevisionStore
from proofs.pending import PendingReplacement, PendingSpan, PendingStore, ResolutionConflict


@dataclass(frozen=True)
class ResolutionResult:
    pending: PendingReplacement
    cards: tuple[DraftCard, ...]


def locate_pending_span(
    origin: PendingSpan, current: DraftCard, revisions: RevisionStore
) -> TextRange:
    span = origin.span
    version = origin.revision
    for change in revisions.changes_after(origin.card_id, version):
        if change.version != version + 1:
            raise ResolutionConflict('原卡的修订链不连续')
        if change.span.end <= span.start:
            span = span.shifted(len(change.replacement) - change.span.length)
        elif change.span.start < span.end:
            raise ResolutionConflict('已有修订与待归属范围相交')
        version = change.version
    if current.card_id != origin.card_id or current.revision != version:
        raise ResolutionConflict('当前稿与待归属范围无法对应')
    return validate_range(current.text, span)


def resolve_replacement(
    pending: PendingStore, drafts: DraftStore, revisions: RevisionStore,
    pending_id: int, target_id: int,
) -> ResolutionResult:
    item = pending.get(pending_id)
    if item.target_id is not None:
        raise ResolutionConflict('该改写已结清，请打开拆回结果查看去向')
    if target_id not in item.candidates:
        raise ResolutionConflict('请选择本次改写的候选原卡')
    edits = []
    for origin in item.spans:
        card = drafts.get_current(origin.card_id)
        span = locate_pending_span(origin, card, revisions)
        replacement = item.replacement if card.card_id == target_id else ''
        edits.append((card, EditCommand(span, replacement)))
    cards = commit_card_edits(drafts, revisions, edits, f'resolution:{pending_id}')
    return ResolutionResult(pending.mark_resolved(pending_id, target_id), cards)
