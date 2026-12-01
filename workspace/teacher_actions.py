import sqlite3

from catalog.cues import CueCatalog, CueNotFound
from catalog.lessons import LessonStore
from catalog.order import CueOrder
from drafts.cards import DraftCard, DraftConflict, DraftStore
from drafts.edits import commit_card_edit
from drafts.ranges import TextRange
from drafts.revisions import RevisionStore
from issue.batches import IssueService
from issue.eligibility import check_issue_eligibility
from proofs.pairs import ProofConflict, ProofNotFound, ProofStore
from proofs.pending import PendingStore
from proofs.projection import build_proof_view, project_proof_edit
from proofs.resolution import locate_pending_span, resolve_replacement
from proofs.separation import read_separation, separate_proof
from workspace.cards import notice, render_card_page, render_order_page
from workspace.forms import (
    Fields, FormError, object_id, one, parse_edit_form, parse_guide_form, parse_issue_form,
    parse_pair_form, parse_resolution_form, parse_separate_form,
)
from workspace.issue_page import render_issue_page, render_issue_result
from workspace.proof_page import render_proof_page, render_resolution_page, render_separation_page


class TeacherActions:
    def __init__(self, connection: sqlite3.Connection):
        self.lessons = LessonStore(connection)
        self.catalog = CueCatalog(connection)
        self.order = CueOrder(connection)
        self.drafts = DraftStore(connection)
        self.revisions = RevisionStore(connection)
        self.proofs = ProofStore(connection)
        self.pending = PendingStore(connection)
        self.issuer = IssueService(connection)

    def guide_page(self, lesson_id: str) -> str:
        lesson = self.lessons.require_lesson(lesson_id)
        cues = self.catalog.list_for_lesson(lesson_id)
        pending = self.pending.list_open_for_cards(tuple(cue.card_id for cue in cues))
        return render_order_page(lesson, cues, self.order.list_card_ids(lesson_id),
                                 self.proofs.list_open(lesson_id), tuple(item.proof_id for item in pending))

    def guide(self, fields: Fields) -> str:
        lesson_id, keys = parse_guide_form(fields)
        self.order.arrange(lesson_id, keys)
        return self.guide_page(lesson_id)

    def _protected(self, card: DraftCard) -> tuple[TextRange, ...]:
        return tuple(
            locate_pending_span(origin, card, self.revisions)
            for pending in self.pending.list_open_for_cards((card.card_id,))
            for origin in pending.spans if origin.card_id == card.card_id
        )

    def card_page(self, card_id: int, message: str = '', *, open_draft: bool = True) -> str:
        card = self.drafts.open_card(card_id) if open_draft else self.drafts.get_current(card_id)
        return render_card_page(card, self._protected(card), self.proofs.active_for_card(card_id), message)

    def proof_page(self, proof_id: int, message: str = '') -> str:
        proof = self.proofs.get_view(proof_id)
        left, right = (self.catalog.get(card_id) for card_id in proof.card_ids)
        return render_proof_page(build_proof_view(proof), left, right, message)

    def edit(self, fields: Fields) -> str:
        edit = parse_edit_form(fields)
        if edit.kind == 'card':
            card = self.drafts.get_current(edit.object_id)
            if card.revision != edit.version:
                raise DraftConflict('工作稿版本已改变，请核对当前选区')
            if self.proofs.active_for_card(card.card_id) is not None:
                raise ProofConflict('原卡处于并排校样中，请在校样页编辑')
            commit_card_edit(self.drafts, self.revisions, card, edit.command, 'card', self._protected(card))
            return self.card_page(card.card_id)
        proof = self.proofs.get_view(edit.object_id)
        if proof.version != edit.version or proof.separated:
            raise ProofConflict('所见校样已改变，请核对当前校样')
        projected = project_proof_edit(build_proof_view(proof), edit.command)
        self.proofs.record_edit(proof, projected)
        return self.proof_page(proof.proof_id)

    def edit_error(self, fields: Fields, message: str) -> str:
        try:
            kind = one(fields, 'kind')
            identifier = object_id(fields, 'object')
            if kind == 'card':
                return self.card_page(identifier, message, open_draft=False)
            if kind == 'proof':
                return self.proof_page(identifier, message)
        except (FormError, CueNotFound, ProofNotFound):
            pass
        return '<h1>编辑未受理</h1>' + notice(message)

    def pair(self, fields: Fields) -> str:
        proof = self.proofs.open_pair(*parse_pair_form(fields))
        return self.proof_page(proof.proof_id)

    def separate(self, fields: Fields) -> str:
        result = separate_proof(self.proofs, self.drafts, self.revisions,
                                self.pending, parse_separate_form(fields))
        states = check_issue_eligibility(self.drafts, self.pending, result.proof.card_ids)
        return render_separation_page(result, states)

    def separation_page(self, proof_id: int) -> str:
        result = read_separation(self.proofs, self.drafts, self.pending, proof_id)
        states = check_issue_eligibility(self.drafts, self.pending, result.proof.card_ids)
        return render_separation_page(result, states)

    def resolve(self, fields: Fields) -> str:
        pending_id, target = parse_resolution_form(fields)
        result = resolve_replacement(self.pending, self.drafts, self.revisions, pending_id, target)
        states = check_issue_eligibility(self.drafts, self.pending, result.pending.candidates)
        return render_resolution_page(result, states)

    def issue_page(self, lesson_id: str, message: str = '') -> str:
        lesson = self.lessons.require_lesson(lesson_id)
        states = check_issue_eligibility(self.drafts, self.pending, self.order.list_card_ids(lesson_id))
        return render_issue_page(lesson, states, message)

    def issue(self, fields: Fields) -> str:
        lesson_id, card_ids = parse_issue_form(fields)
        return render_issue_result(self.issuer.issue_cards(lesson_id, card_ids))
