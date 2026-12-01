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
    Fields, FormError, object_id, one, parse_credit_cuts, parse_edit_form, parse_guide_form,
    parse_issue_form, parse_practice_credit_form, parse_practice_issue_form,
    parse_practice_record_form, parse_pair_form, parse_resolution_form, parse_separate_form,
)
from workspace.issue_page import render_issue_page, render_issue_result
from workspace.practice_page import (
    json_error,
    practice_json,
    render_practice_finished,
    render_practice_lookup,
    render_practice_opened,
    render_practice_page,
    render_practice_result,
    result_json,
)
from workspace.proof_page import render_proof_page, render_resolution_page, render_separation_page
from practice.partition import PracticeNotFound
from practice.service import PracticeService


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
        self.practices = PracticeService(connection)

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
        mode_values = fields.get('mode', [])
        mode = mode_values[0] if mode_values else ''
        if mode == 'practice':
            form = parse_practice_issue_form(fields)
            practice = self.practices.open_practice(form.lesson, form.card_ids, form.omit_ids)
            return render_practice_opened(practice)
        if mode != '':
            raise FormError('mode 只支持 practice；不带 mode 的提交按普通签发办理')
        lesson_id, card_ids = parse_issue_form(fields)
        return render_issue_result(self.issuer.issue_cards(lesson_id, card_ids))

    def practice_lookup_page(self) -> str:
        return render_practice_lookup(
            self.practices.store.list_numbers(), self.practices.store.list_result_numbers()
        )

    def practice_page(self, number: int, message: str = '') -> str:
        practice = self.practices.get(number)
        state = self.practices.state(practice)
        return render_practice_page(practice, state, message)

    def practice_json_view(self, number: int) -> str:
        practice = self.practices.get(number)
        return practice_json(practice, self.practices.state(practice))

    def practice_result_page(self, result_number: int) -> str:
        practice, loaded_number = self.practices.result(result_number)
        return render_practice_result(practice, loaded_number)

    def practice_result_json_view(self, result_number: int) -> str:
        practice, loaded_number = self.practices.result(result_number)
        return result_json(practice, loaded_number)

    def practice_record(self, fields: Fields) -> str:
        number, transcript = parse_practice_record_form(fields)
        practice = self.practices.record_transcript(number, transcript)
        return self.practice_page(practice.number, '实录已收存固定。')

    def practice_credit(self, fields: Fields) -> str:
        form = parse_practice_credit_form(fields)
        practice = self.practices.get(form.number)
        cuts = parse_credit_cuts(fields, len(practice.cards))
        outcome = self.practices.credit(
            form.number, form.card_id, form.start, form.end, cuts
        )
        if outcome.replayed:
            message = '同卡同区间的原核认已复领，未产生新核认项。'
        elif outcome.locked and not practice.locked:
            message = '已核认，并在首认时锁定整段划界；锁定后仍须逐卡核认。'
        else:
            card = outcome.practice.card(form.card_id)
            message = (
                f'已核认 {card.name if card else form.card_id} '
                f'[{form.start}, {form.end})。'
            )
        return self.practice_page(outcome.practice.number, message)

    def practice_finish(self, fields: Fields) -> str:
        number = object_id(fields, 'number')
        practice = self.practices.finish(number)
        return render_practice_finished(practice)

    def practice_error_page(self, fields: Fields, message: str) -> str:
        raw_number = fields.get('number', [''])[0]
        try:
            number = int(raw_number)
            if number >= 1:
                practice = self.practices.get(number)
                state = self.practices.state(practice)
                return render_practice_page(practice, state, message)
        except (FormError, ValueError, PracticeNotFound):
            pass
        return '<h1>连读练习未办理</h1>' + notice(message) + (
            '<p><a href="/practice">打开练习查询</a> · <a href="/issue">回到签发页</a></p>'
        )

    @staticmethod
    def practice_json_error(message: str) -> str:
        return json_error(message)
