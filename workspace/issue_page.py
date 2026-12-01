from collections.abc import Sequence
from html import escape

from catalog.lessons import Lesson
from issue.eligibility import IssueEligibility
from issue.issued_cards import IssuedSet
from workspace.cards import action_form, hidden, notice


def render_practice_issue_form(lesson: Lesson, states: Sequence[IssueEligibility]) -> str:
    choices = []
    for state in states:
        cue = state.card.cue
        ready = state.ready
        status = '可开练习' if ready else '待归属 · 暂不可开'
        disabled = '' if ready else ' disabled'
        choices.append(
            '<label class="practice-choice" data-practice-card="'
            f'{cue.card_id}" data-practice-ready="{"yes" if ready else "no"}">'
            f'<input type="checkbox" name="cards" value="{cue.card_id}" checked{disabled}> '
            f'{escape(cue.name)} · 原卡 {cue.card_id} · {status} '
            '<span class="omit-permission">'
            f'<label><input type="checkbox" name="omit_first" value="{cue.card_id}"> '
            '获准省首字（可读全文或省略首个码点）</label></span></label>'
        )
    fields = (
        hidden('lesson', lesson.lesson_id)
        + hidden('mode', 'practice')
        + '<fieldset><legend>参加连读练习的原卡（沿用当前领读顺序冻结）</legend>'
        + ''.join(choices)
        + '</fieldset>'
    )
    return (
        '<section id="practice-launch"><h2>开连读练习</h2>'
        '<p>为同班所选原卡开通连读练习：沿用上方签发资格与当前领读顺序，'
        '冻结原卡号、当次正文和逐卡省首字许可。每张勾选的原卡可再单独勾省首字许可；'
        '开通后凭练习号交无分隔实录并逐卡核认，规则见练习页。</p>'
        + action_form('practice-issue', '/issue', fields, '开连读练习')
        + '</section>'
    )


def render_issue_page(lesson: Lesson, states: Sequence[IssueEligibility], message: str = '') -> str:
    choices = []
    for state in states:
        cue = state.card.cue
        ready = 'yes' if state.ready else 'no'
        status = '可签发' if state.ready else '待归属 · 暂不可签发'
        disabled = '' if state.ready else ' disabled'
        choices.append(
            f'<label data-card-status="{cue.card_id}" data-ready="{ready}">'
            f'<input type="checkbox" name="cards" value="{cue.card_id}"{disabled}> '
            f'{escape(cue.name)} · 原卡 {cue.card_id} · {status}</label>'
        )
    form = action_form('issue', '/issue', hidden('lesson', lesson.lesson_id) + ''.join(choices), '签发所选原卡')
    return (
        f'<h1>签发 · {escape(lesson.title)}</h1>{notice(message)}'
        f'<section id="ordinary-issue"><h2>普通签发</h2>{form}</section>'
        + render_practice_issue_form(lesson, states)
    )


def render_issue_result(issued: IssuedSet) -> str:
    return (f'<h1>签发成功</h1><p>领取号 <a data-number="{issued.number}" '
            f'href="/read?number={issued.number}">{issued.number}</a></p>')


def render_reader_page(issued: IssuedSet | None = None) -> str:
    field = '<label>领取号 <input name="number" type="number" min="1" required></label>'
    lookup = f'<form id="read" action="/read" method="get">{field}<button>领取</button></form>'
    if issued is None:
        return '<h1>按号领取领读卡</h1>' + lookup
    cards = ''.join(
        f'<section><h2>{card.position}. {escape(card.name)} · 原卡 {card.card_id}</h2>'
        f'<div class="body" data-issued="{card.card_id}" data-position="{card.position}">'
        f'{escape(card.text)}</div></section>'
        for card in issued.cards
    )
    return f'<h1>领读签件 {issued.number}</h1><p>班次 {escape(issued.lesson_id)}</p>{cards}{lookup}'
