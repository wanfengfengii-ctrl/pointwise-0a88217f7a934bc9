from dataclasses import dataclass

from drafts.cards import DraftCard, DraftStore
from drafts.edits import EditCommand, commit_card_edits
from drafts.revisions import RevisionStore
from proofs.pairs import PairedProof, ProofConflict, ProofStore
from proofs.pending import PendingReplacement, PendingSpan, PendingStore


@dataclass(frozen=True)
class SeparationResult:
    proof: PairedProof
    cards: tuple[DraftCard, DraftCard]
    pending: PendingReplacement | None


def read_separation(
    proofs: ProofStore, drafts: DraftStore, pending: PendingStore, proof_id: int
) -> SeparationResult:
    proof = proofs.get_view(proof_id)
    if not proof.separated:
        raise ProofConflict('校样尚未拆回')
    left, right = (drafts.get_current(card_id) for card_id in proof.card_ids)
    return SeparationResult(proof, (left, right), pending.for_proof(proof_id))


def separate_proof(
    proofs: ProofStore, drafts: DraftStore, revisions: RevisionStore,
    pending: PendingStore, proof_id: int,
) -> SeparationResult:
    proof = proofs.get_view(proof_id)
    if proof.separated:
        return read_separation(proofs, drafts, pending, proof_id)
    left, right = (drafts.get_current(card_id) for card_id in proof.card_ids)
    if (left.revision, right.revision) != (proof.left_revision, proof.right_revision):
        raise ProofConflict('开样所见工作稿已改变')

    for edit in proof.edits:
        if edit.crosses:
            pending.add(
                proof_id, PendingSpan(left.card_id, left.revision, edit.left),
                PendingSpan(right.card_id, right.revision, edit.right), edit.replacement,
            )
        elif edit.left is not None:
            (left,) = commit_card_edits(
                drafts, revisions, ((left, EditCommand(edit.left, edit.replacement)),),
                f'proof:{proof_id}',
            )
        elif edit.right is not None:
            (right,) = commit_card_edits(
                drafts, revisions, ((right, EditCommand(edit.right, edit.replacement)),),
                f'proof:{proof_id}',
            )
    proofs.mark_separated(proof)
    return read_separation(proofs, drafts, pending, proof_id)
