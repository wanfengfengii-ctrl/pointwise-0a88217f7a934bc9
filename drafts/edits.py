from collections.abc import Sequence
from dataclasses import dataclass

from drafts.cards import DraftCard, DraftStore
from drafts.ranges import RangeError, TextRange, replace_text, validate_range
from drafts.revisions import RevisionStore


@dataclass(frozen=True)
class EditCommand:
    span: TextRange
    replacement: str


def prepare_replacement(
    text: str, command: EditCommand, protected: Sequence[TextRange] = ()
) -> str:
    span = validate_range(text, command.span)
    for blocked in protected:
        if span.start < blocked.end and span.end > blocked.start:
            raise RangeError('选区包含待归属文字，请选择未争议部分')
    return replace_text(text, span, command.replacement)


def commit_card_edit(
    drafts: DraftStore, revisions: RevisionStore, card: DraftCard, command: EditCommand,
    source: str, protected: Sequence[TextRange] = (),
) -> DraftCard:
    updated_text = prepare_replacement(card.text, command, protected)
    drafts.open_card(card.card_id)
    updated = drafts.write_current(card, updated_text)
    revisions.append(updated, command.span, command.replacement, source)
    return updated


def commit_card_edits(
    drafts: DraftStore, revisions: RevisionStore,
    edits: Sequence[tuple[DraftCard, EditCommand]], source: str,
) -> tuple[DraftCard, ...]:
    return tuple(
        commit_card_edit(drafts, revisions, card, command, source)
        for card, command in edits
    )
