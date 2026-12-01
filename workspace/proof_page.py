from collections.abc import Sequence
from html import escape

from catalog.cues import Cue
from issue.eligibility import IssueEligibility
from proofs.projection import ProofView
from proofs.resolution import ResolutionResult
from proofs.separation import SeparationResult
from workspace.cards import action_form, card_link, draft_body, hidden, notice, selection_fields


def render_proof_page(view: ProofView, left: Cue, right: Cue, message: str = '') -> str:
    proof = view.proof
    header = (f'<h1>校样 {proof.proof_id}</h1>{notice(message)}'
              f'<p>左卡 {card_link(left)}，右卡 {card_link(right)}。'
              f'校样版本 {proof.version}，卡界偏移 {view.boundary}。</p>')
    seam = '<i class="seam" aria-label="卡界"></i>'
    middle = ''
    if view.unassigned is not None:
        middle = f'<strong class="shared">{escape(view.unassigned)}</strong>{seam}'
    text = (f'<div class="body" data-proof-text="{proof.proof_id}" data-boundary="{view.boundary}">'
            f'{escape(view.left)}{seam}{middle}{escape(view.right)}</div>')
    if proof.separated:
        return header + text + f'<p><a href="/separate?proof={proof.proof_id}">打开拆回结果</a></p>'
    fields = hidden('kind', 'proof') + hidden('object', proof.proof_id) + hidden('version', proof.version)
    if view.unassigned is None:
        edit = action_form('proof-edit', '/edit', fields + selection_fields(view.text), '保存校样改写')
    else:
        edit = '<p>跨界替换已整笔受理。请拆回，再为替换文字选择原卡。</p>'
    separate = action_form('separate', '/separate', hidden('proof', proof.proof_id), '拆回原卡')
    return header + text + edit + separate


def _render_cards(states: Sequence[IssueEligibility]) -> str:
    parts = []
    for state in states:
        card = state.card
        status = '可签发' if state.ready else '待归属 · 暂不可签发'
        ready = 'yes' if state.ready else 'no'
        parts.append(
            f'<section><h2>{card_link(card.cue)}</h2>{draft_body(card)}'
            f'<p data-card-status="{card.card_id}" data-ready="{ready}">{status}</p></section>'
        )
    return ''.join(parts)


def render_separation_page(result: SeparationResult, states: Sequence[IssueEligibility]) -> str:
    content = f'<h1>校样 {result.proof.proof_id} 的拆回结果</h1>' + _render_cards(states)
    pending = result.pending
    if pending is None:
        return content + '<p>本次拆回没有待归属改写。</p>'
    if pending.target_id is not None:
        return content + f'<p data-confirmed-for="{pending.target_id}">已归原卡 {pending.target_id}</p>'
    options = ''.join(
        f'<option value="{card.card_id}">{escape(card.cue.name)} · 原卡 {card.card_id}</option>'
        for card in result.cards
    )
    fields = (hidden('pending', pending.pending_id) + '<label>完整替换归入哪张卡 '
              f'<select name="target" required><option value="">请选择</option>{options}</select></label>')
    deletion = '<p>这是一次跨卡删除，仍需确认归属。</p>' if pending.replacement == '' else ''
    return (content + f'<h2>待归属改写 {pending.pending_id}</h2>'
            f'<div class="body" data-replacement="{pending.pending_id}">{escape(pending.replacement)}</div>'
            + deletion + action_form('resolve', '/resolve', fields, '确认归属'))


def render_resolution_page(result: ResolutionResult, states: Sequence[IssueEligibility]) -> str:
    target = next(card for card in result.cards if card.card_id == result.pending.target_id)
    return (f'<h1>已确认归属</h1><p data-confirmed-for="{target.card_id}">'
            f'改写 {result.pending.pending_id} 已归 {card_link(target.cue)}。</p>' + _render_cards(states))
