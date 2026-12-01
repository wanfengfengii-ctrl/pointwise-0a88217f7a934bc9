"""连读练习的网页与 JSON 现况渲染。"""

from html import escape
import json
from collections.abc import Sequence

from practice.partition import Span
from practice.service import PracticeState
from practice.store import PracticeRecord
from workspace.cards import action_form, hidden, notice


def _ruler(text: str) -> str:
    symbols = {' ': '␠', '\n': '↵', '\t': '⇥'}
    positions = ''.join(
        f'<span><small>{index}</small>{escape(symbols.get(character, character))}</span>'
        for index, character in enumerate(text)
    )
    return (
        '<p>码点编号（区间含起点、不含终点；␠ 空格、↵ 换行均占位置）：</p>'
        f'<div class="positions" data-transcript-ruler>{positions}'
        f'<span><small>{len(text)}</small>末尾</span></div>'
    )


def _rules() -> str:
    items = (
        '练习在原签发页按当前领读顺序开通，开练习时冻结原卡号、当次正文与逐卡省首字许可，'
        '沿用签发资格；待归属未清的原卡不能开练习。',
        '领读员凭练习号交一条无分隔实录，收后固定；正文按 Unicode 码点零基编号，'
        '区间 [start, end) 为半开区间，空格与换行同样参与比较。',
        '实录必须依冻结顺序完整划给每一张卡：每卡段只能是该卡冻结全文，'
        '或在获准省首字时为去掉第一个码点后的后缀；每段必须非空。',
        '教师在本页逐卡核认原卡与区间；已认不可改。同卡同区间重复提交时，复领原核认，不产生新项。',
        '所有已认区间必须共同符合至少一份完整划界；不相容的核认不予受理并返回 409，'
        '页面保留收后现况。例如四字「哈哈哈哈」若先认甲 [0,2) 再认丙 [2,4)，'
        '乙将无段可读，第二笔会被拒绝。',
        '首认时可填写 cut1、cut2 明确锁定整段内部卡界；锁定后划界固定，但仍须逐卡核认。'
        '不填卡界则只锁定各卡已认区间，系统保留所有相容划界。',
        '本页显示规则、实录码点、可认区间、已认项与划界锁定状态；'
        '同一现况可用查询参数 format=json 查回。',
        '全部卡片核齐且存在共同完整划界后才可结课；结课按结课号从网页或 JSON 查回'
        '固定实录、签发原卡与实认区间。',
    )
    return '<section id="rules"><h2>办理规则</h2><ol>' + ''.join(
        f'<li>{escape(item)}</li>' for item in items
    ) + '</ol></section>'


def _status_bar(practice: PracticeRecord, state: PracticeState) -> str:
    policy = 'fixed' if practice.locked else 'per_card'
    lock_text = '已明确锁定整段划界' if practice.locked else '未锁定整段：仅锁已认区间，保留所有相容划界'
    if state.compatible is None:
        compatible_attr, compatible_text = 'unknown', '尚未交实录，相容性待查'
    elif state.compatible:
        compatible_attr, compatible_text = 'true', '当前存在相容的完整划界'
    else:
        compatible_attr, compatible_text = 'false', '无解：当前实录与已认区间不能组成完整划界'
    cuts = ''
    if practice.locked and practice.transcript is not None:
        boundaries = (0,) + practice.cuts + (len(practice.transcript),)
        parts = '、'.join(
            f'第 {i + 1} 卡 [{boundaries[i]}, {boundaries[i + 1]})'
            for i in range(len(practice.cards))
        )
        cut_labels = '，'.join(
            f'cut{index}={offset}' for index, offset in enumerate(practice.cuts, start=1)
        )
        cuts = (
            f'<p>锁定卡界：{escape(cut_labels)}；各卡固定区间 {escape(parts)}。</p>'
        )
    return (
        '<section id="status">'
        f'<p data-practice-number="{practice.number}" data-policy="{policy}" '
        f'data-locked="{ "yes" if practice.locked else "no" }">{escape(lock_text)}</p>'
        f'<p data-compatible="{compatible_attr}" role="status">{escape(compatible_text)}</p>'
        f'{cuts}'
        '</section>'
    )


def _transcript_section(practice: PracticeRecord) -> str:
    if practice.transcript is None:
        fields = hidden('number', practice.number) + (
            '<label>无分隔实录（一条正文，勿加分卡标记；换行按 LF）'
            '<textarea name="transcript" rows="3" required></textarea></label>'
        )
        return (
            '<section id="record"><h2>交实录</h2>'
            '<p>领读员凭练习号提交一条无分隔实录，接收后即固定。</p>'
            + action_form('practice-record', '/practice/record', fields, '收存实录')
            + '</section>'
        )
    return (
        '<section id="transcript"><h2>固定实录</h2>'
        f'<div class="body" data-transcript="{practice.number}">{escape(practice.transcript)}</div>'
        + _ruler(practice.transcript)
        + '<p>实录已收存固定，不能改交。</p></section>'
    )


def _available_chips(card_id: int, spans: Sequence[Span], form_id: str, transcript: str | None) -> str:
    if not spans:
        return '<p class="available-empty">当前没有可扩展为完整划界的新区间。</p>'
    chips = []
    for span in spans:
        text = transcript[span.start:span.end] if transcript is not None else ''
        chips.append(
            '<button type="button" class="interval-chip" data-fill-interval='
            f'"{escape(form_id)}" data-form="{escape(form_id)}" data-card="{card_id}" '
            f'data-start="{span.start}" data-end="{span.end}" '
            f'title="填入核认表单">[{span.start}, {span.end}) '
            f'{escape(text)}]</button>'
        )
    return (
        '<p class="available-label">可认区间（点击可填入下表）：</p>'
        f'<div class="available" data-available-for="{card_id}">{"".join(chips)}</div>'
    )


def _card_section(
    practice: PracticeRecord, state: PracticeState, card
) -> str:
    credit = practice.credit_for(card.card_id)
    permitted = '是' if card.omit_first else '否'
    readings = f'全文「{card.text}」'
    if card.omit_first and len(card.text) >= 2:
        readings += f'；省首码点「{card.text[1:]}」'
    body = (
        f'<section class="practice-card" data-practice-card="{card.card_id}">'
        f'<h2>{card.position}. {escape(card.name)} · 原卡 {card.card_id}</h2>'
        f'<div class="body" data-practice-card-text="{card.card_id}" '
        f'data-omit-first="{ "yes" if card.omit_first else "no" }">{escape(card.text)}</div>'
        f'<p>冻结正文读法：{escape(readings)}。省首字许可：{permitted}。</p>'
    )
    if credit is not None:
        segment = practice.transcript[credit.start:credit.end] if practice.transcript else ''
        body += (
            f'<p class="credited" data-credit-card="{card.card_id}" '
            f'data-start="{credit.start}" data-end="{credit.end}">'
            f'已核认 <strong>[{credit.start}, {credit.end})</strong> '
            f'实录段「{escape(segment)}」——已认不可改。</p></section>'
        )
        return body
    available = [span for span in state.available if span.card_id == card.card_id]
    form_id = f'credit-{card.card_id}'
    body += _available_chips(card.card_id, available, form_id, practice.transcript)
    if practice.finished:
        body += '<p>练习已结课，不再受理核认。</p></section>'
        return body
    max_end = len(practice.transcript) if practice.transcript is not None else ''
    fields = hidden('number', practice.number) + hidden('card', card.card_id)
    fields += (
        '<label>起点 <input type="number" name="start" min="0" max="'
        f'{max_end}" required></label>'
        f'<label>终点 <input type="number" name="end" min="1" max="{max_end}" required></label>'
    )
    if not practice.credits and not practice.locked:
        cut_fields = []
        for boundary in range(1, len(practice.cards)):
            cut_fields.append(
                f'<label>cut{boundary} · 第 {boundary} 卡与第 {boundary + 1} 卡之间的码点偏移 '
                f'<input type="number" name="cut{boundary}" min="1" max="{max_end}"></label>'
            )
        fields += (
            '<fieldset class="lock-cuts"><legend>首认时锁定整段划界（可选）</legend>'
            + ''.join(cut_fields)
            + '<p>全部卡界都填写时，本笔核认须与锁定整段一致；全部留空则只锁本卡区间，'
            '保留所有相容划界。</p></fieldset>'
        )
    body += action_form(form_id, '/practice/credit', fields, f'核认 {card.name} 的区间')
    return body + '</section>'


def _finish_section(practice: PracticeRecord) -> str:
    credited = len(practice.credits)
    total = len(practice.cards)
    if practice.finished and practice.result_number is not None:
        return (
            '<section id="finish"><h2>结课</h2>'
            f'<p>练习已结课。结课号 '
            f'<a data-result-number="{practice.result_number}" '
            f'href="/practice/result?number={practice.result_number}">{practice.result_number}</a>'
            f'（<a href="/practice/result?number={practice.result_number}&amp;format=json">JSON</a>）。</p>'
            '</section>'
        )
    ready = credited == total
    button_attr = '' if ready else ' disabled'
    fields = hidden('number', practice.number)
    form = action_form('practice-finish', '/practice/finish', fields, '结课')
    return (
        '<section id="finish"><h2>结课</h2>'
        f'<p>逐卡核认进度：{credited}/{total}。三卡核齐且共同符合完整划界后才可结课。</p>'
        + form.replace('<button type="submit">结课</button>',
                      f'<button type="submit"{button_attr}>三卡核齐后结课</button>')
        + '</section>'
    )


_PAGE_SCRIPT = '''<script>
document.addEventListener('click', function (event) {
  var chip = event.target.closest('[data-fill-interval]');
  if (!chip) return;
  var form = document.getElementById(chip.getAttribute('data-form'));
  if (!form) return;
  var start = form.querySelector('[name="start"]');
  var end = form.querySelector('[name="end"]');
  if (start) start.value = chip.getAttribute('data-start');
  if (end) end.value = chip.getAttribute('data-end');
  if (start) start.focus();
});
</script>'''


def render_practice_page(
    practice: PracticeRecord, state: PracticeState, message: str = ''
) -> str:
    cards_html = ''.join(
        _card_section(practice, state, card)
        for card in practice.cards
    )
    return (
        f'<h1>连读练习 {practice.number}</h1>'
        f'<p>班次 {escape(practice.lesson_id)} · 冻结卡片 {len(practice.cards)} 张 · '
        f'已核认 {len(practice.credits)} 项</p>'
        + notice(message)
        + _rules()
        + _status_bar(practice, state)
        + _transcript_section(practice)
        + f'<h2>逐卡核认</h2>{cards_html}'
        + _finish_section(practice)
        + '<p><a href="/practice">按练习号查练习</a> · '
        '<a href="/issue">回到签发页</a></p>'
        + _PAGE_SCRIPT
    )


def render_practice_lookup(numbers: Sequence[int] = (), result_numbers: Sequence[int] = ()) -> str:
    field = '<label>练习号 <input name="number" type="number" min="1" required></label>'
    lookup = f'<form id="practice-lookup" action="/practice" method="get">{field}<button>打开练习</button></form>'
    results_field = '<label>结课号 <input name="number" type="number" min="1" required></label>'
    result_lookup = (
        '<form id="practice-result-lookup" action="/practice/result" method="get">'
        f'{results_field}<button>查结课件</button></form>'
    )
    practice_links = ''.join(
        f'<li><a href="/practice?number={number}">练习 {number}</a></li>' for number in numbers
    )
    result_links = ''.join(
        f'<li><a href="/practice/result?number={number}">结课件 {number}</a></li>'
        for number in result_numbers
    )
    lists = ''
    if practice_links:
        lists += f'<h2>本机已开练习（重开可续办）</h2><ul>{practice_links}</ul>'
    if result_links:
        lists += f'<h2>已结课</h2><ul>{result_links}</ul>'
    return (
        '<h1>青禾连读练习</h1><p>在原签发页为同班卡片开通练习后，凭练习号办理；'
        '结课后凭结课号查回固定实录与核认。</p>'
        + lookup + result_lookup + lists
    )


def render_practice_opened(practice: PracticeRecord) -> str:
    cards = ''.join(
        f'<li data-order="{card.card_id}">{card.position}. {escape(card.name)} · 原卡 {card.card_id}'
        f' · 冻结正文「{escape(card.text)}」 · 省首字许可：{"是" if card.omit_first else "否"}</li>'
        for card in practice.cards
    )
    return (
        '<h1>连读练习已开</h1>'
        f'<p>练习号 <a data-number="{practice.number}" href="/practice?number={practice.number}">'
        f'{practice.number}</a></p>'
        f'<ul>{cards}</ul>'
        f'<p>请领读员凭练习号在<a href="/practice?number={practice.number}">练习页</a>'
        '交一条无分隔实录，随后教师逐卡核认。</p>'
    )


def render_practice_finished(practice: PracticeRecord) -> str:
    result_number = practice.result_number or practice.number
    return (
        '<h1>结课成功</h1>'
        f'<p>结课号 <a data-number="{result_number}" '
        f'href="/practice/result?number={result_number}">{result_number}</a></p>'
        f'<p>练习号 <a href="/practice?number={practice.number}">{practice.number}</a>；'
        '固定实录、签发原卡与实认区间已随结课件查回。</p>'
    )


def render_practice_result(practice: PracticeRecord, result_number: int) -> str:
    transcript = practice.transcript or ''
    cards = ''.join(
        '<section>'
        f'<h2>{card.position}. {escape(card.name)} · 原卡 {card.card_id}</h2>'
        f'<div class="body" data-result-card="{card.card_id}">{escape(card.text)}</div>'
        f'<p>省首字许可：{"是" if card.omit_first else "否"}</p>'
        '</section>'
        for card in practice.cards
    )
    credits = ''.join(
        '<li data-result-credit-card="{card_id}" data-start="{start}" data-end="{end}">'
        '原卡 {card_id}（{name}）实认 [{start}, {end})：「{segment}」</li>'.format(
            card_id=credit.card_id,
            name=escape(practice.card(credit.card_id).name) if practice.card(credit.card_id) else '',
            start=credit.start,
            end=credit.end,
            segment=escape(transcript[credit.start:credit.end]),
        )
        for credit in practice.credits
    )
    return (
        f'<h1>结课件 {result_number}</h1>'
        f'<p>练习号 <a href="/practice?number={practice.number}">{practice.number}</a> · '
        f'<a href="/practice/result?number={result_number}&amp;format=json">JSON 回读</a></p>'
        '<h2>固定实录</h2>'
        f'<div class="body" data-result-transcript="{result_number}">{escape(transcript)}</div>'
        f'<h2>签发原卡（冻结）</h2>{cards}'
        f'<h2>实认区间</h2><ul>{credits}</ul>'
    )


def practice_json(practice: PracticeRecord, state: PracticeState) -> str:
    payload = {
        'practice_number': practice.number,
        'cards': [
            {
                'card_id': card.card_id,
                'position': card.position,
                'name': card.name,
                'text': card.text,
                'omit_first': card.omit_first,
            }
            for card in practice.cards
        ],
        'transcript': practice.transcript,
        'policy': 'fixed' if practice.locked else 'per_card',
        'locked': practice.locked,
        'compatible': state.compatible,
        'available': [
            {'card_id': span.card_id, 'start': span.start, 'end': span.end}
            for span in state.available
        ],
        'credits': [
            {'card_id': credit.card_id, 'start': credit.start, 'end': credit.end}
            for credit in practice.credits
        ],
    }
    return json.dumps(payload, ensure_ascii=False)


def result_json(practice: PracticeRecord, result_number: int) -> str:
    payload = {
        'result_number': result_number,
        'practice_number': practice.number,
        'transcript': practice.transcript,
        'cards': [
            {
                'card_id': card.card_id,
                'position': card.position,
                'name': card.name,
                'text': card.text,
                'omit_first': card.omit_first,
            }
            for card in practice.cards
        ],
        'credits': [
            {'card_id': credit.card_id, 'start': credit.start, 'end': credit.end}
            for credit in practice.credits
        ],
    }
    return json.dumps(payload, ensure_ascii=False)


def json_error(message: str) -> str:
    return json.dumps({'error': message}, ensure_ascii=False)
