"""连读练习的业务办理：开练习、收实录、逐卡核认与结课。"""

from dataclasses import dataclass
import sqlite3

from catalog.cues import CueCatalog
from catalog.order import CueOrder
from catalog.selection import CardSelectionError, select_cards_in_order
from drafts.cards import DraftStore
from drafts.ranges import RangeError
from issue.batches import IssueRejected
from issue.eligibility import check_issue_eligibility
from practice.partition import (
    CardReading,
    PracticeConflict,
    PracticeNotFound,
    Span,
    allowed_readings,
    feasible_intervals,
    solve_partition,
)
from practice.store import PracticeCardRecord, PracticeRecord, PracticeStore
from proofs.pending import PendingStore


@dataclass(frozen=True)
class PracticeState:
    compatible: bool | None
    available: tuple[Span, ...]


@dataclass(frozen=True)
class CreditOutcome:
    practice: PracticeRecord
    replayed: bool
    locked: bool


class PracticeService:
    def __init__(self, connection: sqlite3.Connection):
        self.connection = connection
        self.catalog = CueCatalog(connection)
        self.order = CueOrder(connection)
        self.drafts = DraftStore(connection)
        self.pending = PendingStore(connection)
        self.store = PracticeStore(connection)

    def open_practice(
        self, lesson_id: str, card_ids: tuple[int, ...], omit_ids: tuple[int, ...]
    ) -> PracticeRecord:
        selected = select_cards_in_order(self.catalog, self.order, lesson_id, card_ids)
        selected_ids = tuple(cue.card_id for cue in selected)
        eligibility = check_issue_eligibility(self.drafts, self.pending, selected_ids)
        blocked = [state for state in eligibility if not state.ready]
        if blocked:
            cards = '、'.join(
                f'{state.card.cue.name}（原卡 {state.card.card_id}）' for state in blocked
            )
            raise IssueRejected(f'待归属，整件未开连读练习：{cards}')
        omit_set = set(omit_ids)
        unknown_omit = sorted(omit_set - set(selected_ids))
        if unknown_omit:
            raise CardSelectionError(
                f'省首字许可只能发给本次所选原卡：{"、".join(map(str, unknown_omit))}'
            )
        positions = {
            card_id: position
            for position, card_id in enumerate(self.order.list_card_ids(lesson_id), start=1)
        }
        cards = tuple(
            PracticeCardRecord(
                card_id=cue.card_id,
                position=positions[cue.card_id],
                name=cue.name,
                text=self.drafts.get_current(cue.card_id).text,
                omit_first=cue.card_id in omit_set,
            )
            for cue in selected
        )
        return self.store.create(lesson_id, cards)

    def get(self, number: int) -> PracticeRecord:
        return self.store.require(number)

    def state(self, practice: PracticeRecord) -> PracticeState:
        if practice.transcript is None:
            return PracticeState(None, ())
        readings = self._readings(practice)
        credits = {credit.card_id: (credit.start, credit.end) for credit in practice.credits}
        cuts = practice.cuts if practice.locked else None
        compatible = solve_partition(readings, practice.transcript, credits, cuts) is not None
        by_index = feasible_intervals(readings, practice.transcript, credits, cuts)
        available = tuple(
            span for index in sorted(by_index) for span in by_index[index]
        )
        return PracticeState(compatible=compatible, available=available)

    def record_transcript(self, number: int, transcript: str) -> PracticeRecord:
        practice = self.store.require(number)
        if practice.transcript is not None:
            if practice.transcript == transcript:
                return practice  # 同一条实录重投，复领固定件
            raise PracticeConflict('实录收后固定，不能改交另一条无分隔实录')
        self.store.save_transcript(number, transcript)
        return self.store.require(number)

    def credit(
        self,
        number: int,
        card_id: int,
        start: int,
        end: int,
        cuts_request: tuple[int, ...] | None,
    ) -> CreditOutcome:
        practice = self.store.require(number)
        card = practice.card(card_id)
        if card is None:
            raise CardSelectionError('核认原卡不属于本次连读练习')
        if practice.finished:
            existing = practice.credit_for(card_id)
            if existing is not None and (existing.start, existing.end) == (start, end):
                return CreditOutcome(practice, True, practice.locked)
            raise PracticeConflict('练习已结课，实录、划界与核认均已固定')
        if practice.transcript is None:
            raise PracticeConflict('领读员尚未交实录，请先收存无分隔实录')
        transcript = practice.transcript
        if not (0 <= start < end <= len(transcript)):
            raise RangeError(f'核认区间须满足 0 ≤ 起点 < 终点 ≤ {len(transcript)}')
        segment = transcript[start:end]
        if segment not in allowed_readings(card.text, card.omit_first):
            raise PracticeConflict(
                f'{card.name} 的区间 [{start}, {end}) 对应「{segment}」，'
                '既不是该卡冻结全文，也不是获准的省首码点读法'
            )
        existing = practice.credit_for(card_id)
        if existing is not None:
            if (existing.start, existing.end) == (start, end):
                return CreditOutcome(practice, True, practice.locked)
            raise PracticeConflict(
                f'{card.name} 已核认区间 [{existing.start}, {existing.end})，已认不可改'
            )

        readings = self._readings(practice)
        credits_map = {credit.card_id: (credit.start, credit.end) for credit in practice.credits}
        credits_map[card_id] = (start, end)

        cuts: tuple[int, ...] | None = None
        locked_now = practice.locked
        if practice.locked:
            cuts = practice.cuts
            expected = self._locked_span(practice, card_id)
            if (start, end) != expected:
                raise PracticeConflict(
                    f'整段划界已锁定，{card.name} 须逐卡核认锁定区间 '
                    f'[{expected[0]}, {expected[1]})'
                )
        elif cuts_request is not None:
            if practice.credits:
                # 整段锁定只能在首认时选择；首认已过后按逐卡已认区间办理。
                cuts_request = None
            else:
                cuts = cuts_request
                witness = solve_partition(
                    readings, transcript, {card_id: (start, end)}, cuts
                )
                if witness is None:
                    raise PracticeConflict(
                        '所选两个内部卡界不能让冻结顺序中的每张卡都读到非空合法段'
                    )
                self.store.lock_cuts(number, cuts)
                locked_now = True

        if cuts is None:
            if solve_partition(readings, transcript, credits_map, None) is None:
                raise PracticeConflict(
                    '该核认与已认区间不能共同符合一份完整划界；'
                    '请改选页面列出的可认区间，保证每张卡都读到非空一段'
                )
        elif solve_partition(readings, transcript, credits_map, cuts) is None:
            raise PracticeConflict('该核认与已锁定的整段划界不相容')

        self.store.add_credit(number, card_id, start, end)
        return CreditOutcome(self.store.require(number), False, locked_now)

    def finish(self, number: int) -> PracticeRecord:
        practice = self.store.require(number)
        if practice.finished and practice.result_number is not None:
            return practice  # 重复结课复领同一结课件
        missing = [
            card.name for card in practice.cards if practice.credit_for(card.card_id) is None
        ]
        if missing:
            raise PracticeConflict(
                f'还有原卡未逐卡核认：{"、".join(missing)}；三卡核齐才可结课'
            )
        state = self.state(practice)
        if state.compatible is not True:
            raise PracticeConflict('当前已认区间与固定实录之间不存在完整划界，不能结课')
        self.store.create_result(practice.number)
        return self.store.require(number)

    def result(self, result_number: int) -> tuple[PracticeRecord, int]:
        loaded = self.store.get_result(result_number)
        if loaded is None:
            raise PracticeNotFound(f'结课号 {result_number} 未找到')
        return loaded

    @staticmethod
    def _readings(practice: PracticeRecord) -> tuple[CardReading, ...]:
        return tuple(
            CardReading(card.card_id, card.text, card.omit_first) for card in practice.cards
        )

    @staticmethod
    def _locked_span(practice: PracticeRecord, card_id: int) -> tuple[int, int]:
        index = next(i for i, card in enumerate(practice.cards) if card.card_id == card_id)
        length = len(practice.transcript or '')
        boundaries = (0,) + practice.cuts + (length,)
        return boundaries[index], boundaries[index + 1]
