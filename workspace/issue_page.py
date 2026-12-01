from collections.abc import Sequence
from html import escape

from catalog.lessons import Lesson
from issue.eligibility import IssueEligibility
from issue.issued_cards import IssuedSet
from workspace.cards import action_form, hidden, notice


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
    return f'<h1>签发 · {escape(lesson.title)}</h1>{notice(message)}{form}'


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
