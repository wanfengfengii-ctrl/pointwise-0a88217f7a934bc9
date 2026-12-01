from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from drafts.edits import EditCommand, prepare_replacement
from drafts.ranges import RangeError, TextRange, intersect_ranges, replace_text

if TYPE_CHECKING:
    from proofs.pairs import PairedProof


@dataclass(frozen=True)
class ProjectedEdit:
    selection: TextRange
    replacement: str
    left: TextRange | None
    right: TextRange | None

    @property
    def crosses(self) -> bool:
        return self.left is not None and self.right is not None


@dataclass(frozen=True)
class ProofView:
    proof: PairedProof
    left: str
    right: str
    unassigned: str | None

    @property
    def boundary(self) -> int:
        return len(self.left)

    @property
    def text(self) -> str:
        return self.left + (self.unassigned or '') + self.right


def build_proof_view(proof: PairedProof) -> ProofView:
    left, right = proof.left_text, proof.right_text
    for edit in proof.edits:
        if edit.crosses:
            return ProofView(proof, left[:edit.left.start], right[edit.right.end:], edit.replacement)
        if edit.left is not None:
            left = replace_text(left, edit.left, edit.replacement)
        if edit.right is not None:
            right = replace_text(right, edit.right, edit.replacement)
    return ProofView(proof, left, right, None)


def project_proof_edit(view: ProofView, command: EditCommand) -> ProjectedEdit:
    if view.proof.separated or view.unassigned is not None:
        raise RangeError('本校样当前不可编辑')
    prepare_replacement(view.text, command)
    span = command.span
    boundary = view.boundary
    if span.length == 0:
        if span.start == boundary:
            raise RangeError('卡界上的插入位置没有唯一原卡')
        if span.start < boundary:
            return ProjectedEdit(span, command.replacement, span, None)
        return ProjectedEdit(span, command.replacement, None, span.shifted(-boundary))
    left = intersect_ranges(span, TextRange(0, boundary))
    right = intersect_ranges(span, TextRange(boundary, len(view.text)))
    if right is not None:
        right = right.shifted(-boundary)
    return ProjectedEdit(span, command.replacement, left, right)
