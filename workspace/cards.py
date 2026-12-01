from collections.abc import Sequence
from html import escape

from catalog.cues import Cue
from catalog.lessons import Lesson
from drafts.cards import DraftCard
from drafts.ranges import TextRange


_STYLE = '''
:root { color-scheme: light; font: 16px/1.55 system-ui, sans-serif; color: #20302a; background: #f4f7f3; }
body { max-width: 58rem; margin: 2rem auto; padding: 0 1rem; }
nav { display: flex; gap: 1rem; margin-bottom: 1.6rem; }
h1, h2 { line-height: 1.2; }
a { color: #12594a; }
section, form, .notice { background: white; border: 1px solid #c9d6ce; border-radius: .55rem; padding: 1rem; margin: 1rem 0; }
label, textarea { display: block; margin: .45rem 0; }
input, select, textarea, button { font: inherit; }
textarea { width: min(100%, 36rem); box-sizing: border-box; }
button { background: #12594a; color: white; border: 0; border-radius: .3rem; padding: .45rem .9rem; cursor: pointer; }
.body { white-space: pre-wrap; overflow-wrap: anywhere; padding: .65rem; background: #eef4ef; font-size: 1.25rem; min-height: 1.5em; }
.seam { border-inline-start: 2px solid #12594a; }
.shared { background: #ffe8a4; }
.positions { display: flex; flex-wrap: wrap; gap: .3rem; margin: .7rem 0; }
.positions span { border: 1px solid #c9d6ce; padding: .1rem .4rem; }
.positions small { margin-inline-end: .35rem; color: #43584c; }
.available { display: flex; flex-wrap: wrap; gap: .4rem; margin: .5rem 0; }
.interval-chip { background: #e3efe9; color: #12594a; border: 1px solid #9fc3b6; border-radius: 999px; padding: .25rem .7rem; font-size: .95rem; }
.interval-chip:hover { background: #cfe4db; }
.credited { background: #e7f0e2; border-left: 4px solid #4a7c3a; padding: .5rem .8rem; }
.lock-cuts { border: 1px dashed #9fc3b6; border-radius: .5rem; padding: .6rem 1rem; margin: .6rem 0; }
.practice-choice { display: block; padding: .35rem 0; }
button:disabled { background: #8aa39a; cursor: not-allowed; }
[role=alert] { border-color: #a04727; }
'''


def layout(content: str) -> str:
    return (
        '<!doctype html><html lang="zh-Hans"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width, initial-scale=1">'
        '<title>青禾朗读提示卡工作台</title><style>' + _STYLE + '</style></head>'
        '<body><nav><a href="/">领读编排</a><a href="/issue">签发</a>'
        '<a href="/read">按号领取</a><a href="/practice">连读练习</a></nav>'
        '<main>' + content + '</main></body></html>'
    )


def notice(message: str) -> str:
    return f'<p class="notice" role="alert">{escape(message)}</p>' if message else ''


def hidden(name: str, value: str | int) -> str:
    return f'<input type="hidden" name="{escape(name)}" value="{escape(str(value))}">'


def action_form(form_id: str, action: str, fields: str, button: str) -> str:
    return (f'<form id="{form_id}" method="post" action="{action}">{fields}'
            f'<button type="submit">{escape(button)}</button></form>')


def card_link(cue: Cue) -> str:
    return f'<a href="/card?card={cue.card_id}">{escape(cue.name)} · 原卡 {cue.card_id}</a>'


def draft_body(card: DraftCard) -> str:
    return (f'<div class="body" data-draft="{card.card_id}" data-revision="{card.revision}">'
            f'{escape(card.text)}</div>')


def selection_fields(text: str) -> str:
    symbols = {' ': '␠', '\n': '↵', '\t': '⇥'}
    positions = ''.join(
        f'<span><small>{index}</small>{escape(symbols.get(character, character))}</span>'
        for index, character in enumerate(text)
    )
    length = len(text)
    return (
        '<p>按下列字符前的编号填写起点和终点，终点字符不计入选区。'
        '␠ 表示空格，↵ 表示换行，⇥ 表示制表符。</p>'
        f'<div class="positions">{positions}<span><small>{length}</small>末尾</span></div>'
        f'<label>起点 <input type="number" name="start" min="0" max="{length}" required></label>'
        f'<label>终点 <input type="number" name="end" min="0" max="{length}" required></label>'
        '<label>替换文字（留空表示删除）<textarea name="replacement" rows="3"></textarea></label>'
    )


def render_order_page(
    lesson: Lesson, cues: Sequence[Cue], ordered_ids: Sequence[int],
    open_proofs: Sequence[int] = (), pending_proofs: Sequence[int] = (),
) -> str:
    by_id = {cue.card_id: cue for cue in cues}
    ordered = [by_id[card_id] for card_id in ordered_ids]
    listing = ''.join(f'<li data-order="{cue.card_id}">{card_link(cue)}</li>' for cue in ordered)
    keys = ' '.join(cue.source_key for cue in ordered)
    catalog = ''.join(f'<li>{card_link(cue)}（{escape(cue.source_key)}）</li>' for cue in cues)
    lesson_field = hidden('lesson', lesson.lesson_id)
    guide = action_form(
        'guide', '/guide', lesson_field + '<label>提示条标识，按领读顺序用空格隔开 '
        f'<input name="keys" value="{escape(keys)}" required></label>', '保存领读顺序',
    )
    pair = ''
    if len(ordered) >= 2:
        options = []
        for label, name, default in (('第一张', 'left', 0), ('第二张', 'right', 1)):
            choices = ''.join(
                f'<option value="{cue.card_id}"{" selected" if index == default else ""}>'
                f'{escape(cue.name)} · 原卡 {cue.card_id}</option>'
                for index, cue in enumerate(ordered)
            )
            options.append(f'<label>{label} <select name="{name}">{choices}</select></label>')
        pair = action_form('pair', '/pair', lesson_field + ''.join(options), '并排校样')
    review_links = ''.join(f'<li><a href="/pair?proof={i}">打开校样 {i}</a></li>' for i in open_proofs)
    review_links += ''.join(
        f'<li><a href="/separate?proof={i}">处理校样 {i} 的待归属改写</a></li>'
        for i in pending_proofs
    )
    reviews = f'<h2>等待办理的校样</h2><ul>{review_links}</ul>' if review_links else ''
    return (f'<h1>{escape(lesson.title)}</h1><h2>当前领读顺序</h2><ol>{listing}</ol>{guide}{pair}'
            f'{reviews}<h2>课程单原卡</h2><ul>{catalog}</ul>')


def render_card_page(
    card: DraftCard, protected: Sequence[TextRange] = (), proof_id: int | None = None,
    message: str = '',
) -> str:
    content = (f'<h1>{escape(card.cue.name)} · 原卡 {card.card_id}</h1>{notice(message)}'
               f'<p>当前修订 {card.revision}</p>{draft_body(card)}')
    if proof_id is not None:
        return content + f'<p>请在<a href="/pair?proof={proof_id}">开放的校样</a>中编辑。</p>'
    if protected:
        ranges = '、'.join(f'[{span.start}, {span.end})' for span in protected)
        content += f'<p>待归属选区 {ranges}。可编辑其他文字。</p>'
    fields = (hidden('kind', 'card') + hidden('object', card.card_id)
              + hidden('version', card.revision) + selection_fields(card.text))
    return content + action_form('card-edit', '/edit', fields, '保存原卡改写')
