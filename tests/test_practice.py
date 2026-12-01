"""连读练习（READ_TOGETHER.md）的端到端回归。"""

import json
import unittest
from http.client import HTTPConnection
from pathlib import Path
from tempfile import TemporaryDirectory

from catalog.intake import load_lesson_packet
from practice.partition import solve_partition
from tests.loopback import ROOT, running_app


TOGETHER_PACKET = ROOT / 'samples' / 'read_together.json'


def together_app(folder: Path):
    return running_app(folder / 'together.sqlite3', load_lesson_packet(TOGETHER_PACKET))


class ReadTogetherPracticeTest(unittest.TestCase):
    def setUp(self):
        self.folder = Path(self.enterContext(TemporaryDirectory()))
        self.ctx = together_app(self.folder)
        self.browser = self.enterContext(self.ctx)
        self.home = self.browser.get('/')
        self.jia, self.yi, self.bing = self.home.order
        self.assertEqual((self.jia, self.yi, self.bing), (1, 2, 3))

    def open_practice(self, cards=None, omit=None, **overrides):
        issue = self.browser.get('/issue')
        self.assertEqual(issue.status, 200)
        form = issue.forms['practice-issue']
        self.assertIsNotNone(form)
        payload = {'cards': list(cards or (self.jia, self.yi, self.bing)),
                   'omit_first': list(omit if omit is not None else (self.jia, self.yi, self.bing))}
        payload.update(overrides)
        opened = self.browser.submit(issue, 'practice-issue', **payload)
        self.assertEqual(opened.status, 200, opened.html)
        self.assertIsNotNone(opened.number)
        return opened.number

    def practice_json(self, number, **query):
        page = self.browser.get('/practice', number=number, format='json', **query)
        self.assertEqual(page.status, 200, page.html)
        return json.loads(page.html)

    def credit(self, page, card, start, end, form_id=None, **cuts):
        form_id = form_id or f'credit-{card}'
        return self.browser.submit(page, form_id, card=card, start=start, end=end, **cuts)

    def post_credit(self, number, card, start, end, **cuts):
        fields = {'number': number, 'card': card, 'start': start, 'end': end}
        fields.update(cuts)
        return self.browser.request('POST', '/practice/credit', fields)

    def post_finish(self, number):
        return self.browser.request('POST', '/practice/finish', {'number': number})

    def test_seed_riddle_conflicting_head_tail_credits(self):
        number = self.open_practice()
        state = self.practice_json(number)
        self.assertEqual(state['practice_number'], number)
        self.assertEqual([c['card_id'] for c in state['cards']], [1, 2, 3])
        self.assertEqual([c['text'] for c in state['cards']], ['哈哈', '哈哈', '哈哈'])
        self.assertTrue(all(c['omit_first'] for c in state['cards']))
        self.assertIsNone(state['transcript'])
        self.assertIsNone(state['compatible'])
        self.assertEqual(state['policy'], 'per_card')
        self.assertFalse(state['locked'])

        page = self.browser.get('/practice', number=number)
        self.assertEqual(page.status, 200)
        recorded = self.browser.submit(page, 'practice-record', transcript='哈哈哈哈')
        self.assertEqual(recorded.status, 200, recorded.html)

        state = self.practice_json(number)
        self.assertEqual(state['transcript'], '哈哈哈哈')
        self.assertTrue(state['compatible'])
        available = {(a['card_id'], a['start'], a['end']) for a in state['available']}
        # 首卡只能从 0 起：[0,1) 省首或 [0,2) 全文
        self.assertIn((self.jia, 0, 1), available)
        self.assertIn((self.jia, 0, 2), available)
        # 尾卡只能终于 4：[3,4) 省首或 [2,4) 全文
        self.assertIn((self.bing, 3, 4), available)
        self.assertIn((self.bing, 2, 4), available)

        # 首认甲 [0,2)（读全文），相容划界被唯一收窄为 甲[0,2) 乙[2,3) 丙[3,4)
        jia_credit = self.credit(recorded, self.jia, 0, 2)
        self.assertEqual(jia_credit.status, 200, jia_credit.html)
        state = self.practice_json(number)
        self.assertEqual(state['credits'], [{'card_id': self.jia, 'start': 0, 'end': 2}])
        self.assertTrue(state['compatible'])
        available = {(a['card_id'], a['start'], a['end']) for a in state['available']}
        self.assertEqual(available, {(self.yi, 2, 3), (self.bing, 3, 4)})

        # 同卡同区间重投：复领原核认，不新增（用首认前页面的同一表单重投）
        replay = self.credit(recorded, self.jia, 0, 2)
        self.assertEqual(replay.status, 200)
        state = self.practice_json(number)
        self.assertEqual(len(state['credits']), 1)

        # 丙 [2,4) 与甲 [0,2) 不能同时成立：乙将无段可读 -> 409 且现况不变
        bad = self.credit(jia_credit, self.bing, 2, 4)
        self.assertEqual(bad.status, 409)
        self.assertIn('不能共同符合一份完整划界', bad.html)
        state = self.practice_json(number)
        self.assertEqual(state['credits'], [{'card_id': self.jia, 'start': 0, 'end': 2}])
        self.assertTrue(state['compatible'])
        self.assertEqual(
            {(a['card_id'], a['start'], a['end']) for a in state['available']},
            {(self.yi, 2, 3), (self.bing, 3, 4)},
        )

        # 乙必须读到非空一段；补齐乙 [2,3)、丙 [3,4)
        yi_credit = self.credit(bad, self.yi, 2, 3)
        self.assertEqual(yi_credit.status, 200, yi_credit.html)
        bing_credit = self.credit(yi_credit, self.bing, 3, 4)
        self.assertEqual(bing_credit.status, 200, bing_credit.html)
        state = self.practice_json(number)
        self.assertEqual(
            state['credits'],
            [
                {'card_id': self.jia, 'start': 0, 'end': 2},
                {'card_id': self.yi, 'start': 2, 'end': 3},
                {'card_id': self.bing, 'start': 3, 'end': 4},
            ],
        )
        self.assertEqual(state['available'], [])

        # 未核齐不能结课（此时已齐）；结课
        finished = self.browser.submit(bing_credit, 'practice-finish', number=number)
        self.assertEqual(finished.status, 200, finished.html)
        self.assertIsNotNone(finished.number)
        result_number = finished.number

        result = self.browser.get('/practice/result', number=result_number, format='json')
        self.assertEqual(result.status, 200)
        payload = json.loads(result.html)
        self.assertEqual(
            payload,
            {
                'result_number': result_number,
                'practice_number': number,
                'transcript': '哈哈哈哈',
                'cards': state['cards'],
                'credits': state['credits'],
            },
        )
        html_result = self.browser.get('/practice/result', number=result_number)
        self.assertEqual(html_result.status, 200)
        self.assertIn('哈哈哈哈', html_result.html)
        self.assertIn('实认区间', html_result.html)

        # 结课后再改核认被拒；同区间重放仍复领
        after = self.post_credit(number, self.yi, 2, 3)
        self.assertEqual(after.status, 200)
        changed = self.post_credit(number, self.yi, 1, 2)
        self.assertEqual(changed.status, 409)
        # 重复结课复领同一结课号
        again = self.post_finish(number)
        self.assertEqual(again.status, 200)
        self.assertIsNotNone(again.number)
        self.assertEqual(again.number, result_number)

    def test_reverse_order_tail_first_then_head_conflicts(self):
        number = self.open_practice()
        page = self.browser.get('/practice', number=number)
        recorded = self.browser.submit(page, 'practice-record', transcript='哈哈哈哈')
        # 丙 [2,4) 先认（读全文）：相容划界收窄为 甲[0,1) 乙[1,2) 丙[2,4)
        bing_first = self.credit(recorded, self.bing, 2, 4)
        self.assertEqual(bing_first.status, 200, bing_first.html)
        state = self.practice_json(number)
        self.assertEqual(state['credits'], [{'card_id': self.bing, 'start': 2, 'end': 4}])
        self.assertEqual(
            {(a['card_id'], a['start'], a['end']) for a in state['available']},
            {(self.jia, 0, 1), (self.yi, 1, 2)},
        )
        # 随后甲 [0,2) 与丙的已认区间冲突 -> 409 现况不变
        conflict = self.credit(bing_first, self.jia, 0, 2)
        self.assertEqual(conflict.status, 409)
        state = self.practice_json(number)
        self.assertEqual(len(state['credits']), 1)
        self.assertEqual(state['credits'][0]['card_id'], self.bing)
        # 按收窄划界补齐即可结课
        jia_ok = self.credit(conflict, self.jia, 0, 1)
        self.assertEqual(jia_ok.status, 200, jia_ok.html)
        yi_ok = self.credit(jia_ok, self.yi, 1, 2)
        self.assertEqual(yi_ok.status, 200, yi_ok.html)
        finished = self.browser.submit(yi_ok, 'practice-finish', number=number)
        self.assertEqual(finished.status, 200, finished.html)
        result = json.loads(self.browser.get(
            '/practice/result', number=finished.number, format='json').html)
        self.assertEqual(result['credits'], [
            {'card_id': self.jia, 'start': 0, 'end': 1},
            {'card_id': self.yi, 'start': 1, 'end': 2},
            {'card_id': self.bing, 'start': 2, 'end': 4},
        ])

    def test_locked_whole_boundary_at_first_credit(self):
        number = self.open_practice()
        page = self.browser.get('/practice', number=number)
        recorded = self.browser.submit(page, 'practice-record', transcript='哈哈哈哈')
        # 首认甲 [0,1)（省首），同时锁 cut1=1、cut2=3：甲[0,1) 乙[1,3) 丙[3,4)
        first = self.credit(recorded, self.jia, 0, 1, cut1=1, cut2=3)
        self.assertEqual(first.status, 200, first.html)
        state = self.practice_json(number)
        self.assertTrue(state['locked'])
        self.assertEqual(state['policy'], 'fixed')
        self.assertEqual(state['credits'], [{'card_id': self.jia, 'start': 0, 'end': 1}])
        self.assertEqual(
            {(a['card_id'], a['start'], a['end']) for a in state['available']},
            {(self.yi, 1, 3), (self.bing, 3, 4)},
        )
        # 锁定后甲不能改区间（原始重投不同区间 -> 409）
        relock_attempt = self.post_credit(number, self.jia, 0, 2)
        self.assertEqual(relock_attempt.status, 409)
        # 乙必须按锁定区间 [1,3) 核认；错区间被拒
        wrong_yi = self.credit(first, self.yi, 1, 2)
        self.assertEqual(wrong_yi.status, 409)
        yi = self.credit(first, self.yi, 1, 3)
        self.assertEqual(yi.status, 200, yi.html)
        bing = self.credit(yi, self.bing, 3, 4)
        self.assertEqual(bing.status, 200, bing.html)
        finished = self.browser.submit(bing, 'practice-finish', number=number)
        self.assertEqual(finished.status, 200, finished.html)
        payload = json.loads(self.browser.get(
            '/practice/result', number=finished.number, format='json').html)
        self.assertEqual(payload['credits'], [
            {'card_id': self.jia, 'start': 0, 'end': 1},
            {'card_id': self.yi, 'start': 1, 'end': 3},
            {'card_id': self.bing, 'start': 3, 'end': 4},
        ])

    def test_locked_cuts_must_form_valid_partition(self):
        number = self.open_practice()
        page = self.browser.get('/practice', number=number)
        recorded = self.browser.submit(page, 'practice-record', transcript='哈哈哈哈')
        # cut1=2 cut2=2 非严格递增 -> 无效整段
        bad = self.credit(recorded, self.jia, 0, 2, cut1=2, cut2=2)
        self.assertEqual(bad.status, 409)
        state = self.practice_json(number)
        self.assertFalse(state['locked'])
        self.assertEqual(state['credits'], [])
        # 非法 cut 数量（只给 cut1）-> 400 表单错误并回显练习页
        malformed = self.browser.submit(
            recorded, f'credit-{self.jia}', card=self.jia, start=0, end=2, cut1=2)
        self.assertEqual(malformed.status, 400)

    def test_no_solution_shown_for_short_transcript(self):
        number = self.open_practice()
        page = self.browser.get('/practice', number=number)
        recorded = self.browser.submit(page, 'practice-record', transcript='哈哈')
        self.assertEqual(recorded.status, 200)
        state = self.practice_json(number)
        self.assertFalse(state['compatible'])
        self.assertEqual(state['available'], [])
        # 任何核认都无法共同组成三非空段
        attempt = self.credit(recorded, self.jia, 0, 2)
        self.assertEqual(attempt.status, 409)
        self.assertIn('完整划界', attempt.html)
        finish = self.browser.submit(recorded, 'practice-finish', number=number)
        self.assertEqual(finish.status, 409)

    def test_credit_text_must_match_reading(self):
        # 只有甲获准省首：合法总长只能是 1+2+2=5
        number = self.open_practice(omit=(self.jia,))
        page = self.browser.get('/practice', number=number)
        recorded = self.browser.submit(page, 'practice-record', transcript='哈哈哈哈哈')
        self.assertEqual(recorded.status, 200)
        self.assertTrue(self.practice_json(number)['compatible'])
        # 乙没有省首许可：[1,2) 段「哈」不是乙的全文「哈哈」 -> 409
        bad = self.credit(recorded, self.yi, 1, 2)
        self.assertEqual(bad.status, 409)
        self.assertIn('冻结全文', bad.html)
        # 甲省首 [0,1) 合法，且唯一相容划界为 甲[0,1) 乙[1,3) 丙[3,5)
        ok = self.credit(recorded, self.jia, 0, 1)
        self.assertEqual(ok.status, 200, ok.html)
        state = self.practice_json(number)
        self.assertEqual(
            {(a['card_id'], a['start'], a['end']) for a in state['available']},
            {(self.yi, 1, 3), (self.bing, 3, 5)},
        )

    def test_finish_requires_all_credits(self):
        number = self.open_practice()
        page = self.browser.get('/practice', number=number)
        recorded = self.browser.submit(page, 'practice-record', transcript='哈哈哈哈')
        finish = self.browser.submit(recorded, 'practice-finish', number=number)
        self.assertEqual(finish.status, 409)
        self.assertIn('未逐卡核认', finish.html)
        self.assertEqual(self.count('practice_results'), 0)

    def test_unknown_numbers_are_404(self):
        self.assertEqual(self.browser.get('/practice', number=9999).status, 404)
        self.assertEqual(self.browser.get('/practice', number=9999, format='json').status, 404)
        self.assertEqual(self.browser.get('/practice/result', number=9999).status, 404)
        page = self.browser.get('/practice')
        self.assertEqual(page.status, 200)
        self.assertIsNotNone(page.forms.get('practice-lookup'))

    def test_restart_resumes_and_result_persists(self):
        path = self.folder / 'restart.sqlite3'
        with running_app(path, load_lesson_packet(TOGETHER_PACKET)) as browser:
            home = browser.get('/')
            jia, yi, bing = home.order
            issue = browser.get('/issue')
            opened = browser.submit(issue, 'practice-issue',
                                     cards=[jia, yi, bing], omit_first=[jia, yi, bing])
            number = opened.number
            page = browser.get('/practice', number=number)
            recorded = browser.submit(page, 'practice-record', transcript='哈哈哈哈')
            c1 = browser.submit(recorded, f'credit-{jia}', card=jia, start=0, end=2)
            browser.submit(c1, f'credit-{yi}', card=yi, start=2, end=3)
            c3 = browser.submit(c1, f'credit-{bing}', card=bing, start=3, end=4)
            finished = browser.submit(c3, 'practice-finish', number=number)
            result_number = finished.number
        with running_app(path, load_lesson_packet(TOGETHER_PACKET)) as reopened:
            state = json.loads(reopened.get('/practice', number=number, format='json').html)
            self.assertEqual(len(state['credits']), 3)
            self.assertTrue(state['compatible'])
            result = json.loads(reopened.get(
                '/practice/result', number=result_number, format='json').html)
            self.assertEqual(result['transcript'], '哈哈哈哈')
            self.assertEqual([c['card_id'] for c in result['cards']], [jia, yi, bing])
            self.assertEqual([c['omit_first'] for c in result['cards']], [True, True, True])
            page = reopened.get('/practice/result', number=result_number)
            self.assertEqual(page.status, 200)
            self.assertIn('结课件', page.html)

    def test_restart_allows_continuation_mid_practice(self):
        path = self.folder / 'continue.sqlite3'
        with running_app(path, load_lesson_packet(TOGETHER_PACKET)) as browser:
            jia, yi, bing = browser.get('/').order
            issue = browser.get('/issue')
            opened = browser.submit(issue, 'practice-issue',
                                   cards=[jia, yi, bing], omit_first=[jia, yi, bing])
            number = opened.number
            page = browser.get('/practice', number=number)
            recorded = browser.submit(page, 'practice-record', transcript='哈哈哈哈')
            first = browser.submit(recorded, f'credit-{jia}', card=jia, start=0, end=2)
            self.assertEqual(first.status, 200)
            state = json.loads(browser.get('/practice', number=number, format='json').html)
            self.assertEqual(len(state['credits']), 1)
        with running_app(path, load_lesson_packet(TOGETHER_PACKET)) as reopened:
            state = json.loads(reopened.get('/practice', number=number, format='json').html)
            self.assertEqual(state['credits'], [{'card_id': jia, 'start': 0, 'end': 2}])
            yi_page = reopened.get('/practice', number=number)
            yi_credit = reopened.submit(yi_page, f'credit-{yi}', card=yi, start=2, end=3)
            self.assertEqual(yi_credit.status, 200, yi_credit.html)
            bing_credit = reopened.submit(yi_credit, f'credit-{bing}', card=bing, start=3, end=4)
            self.assertEqual(bing_credit.status, 200, bing_credit.html)
            finished = reopened.submit(bing_credit, 'practice-finish', number=number)
            self.assertEqual(finished.status, 200, finished.html)
            result = json.loads(reopened.get(
                '/practice/result', number=finished.number, format='json').html)
            self.assertEqual(result['transcript'], '哈哈哈哈')
            self.assertEqual(len(result['credits']), 3)

    def test_practice_keeps_ordinary_issue_and_old_reads(self):
        # 同一课单的普通签发与旧领取号照常
        issue = self.browser.get('/issue')
        ordinary = self.browser.submit(issue, 'issue', cards=[self.bing, self.jia])
        self.assertEqual(ordinary.status, 200)
        read = self.browser.get('/read', number=ordinary.number)
        self.assertEqual(
            read.issued,
            [(self.jia, 1, '哈哈'), (self.bing, 3, '哈哈')],
        )
        # 开练习不影响普通签件
        number = self.open_practice()
        self.assertEqual(self.browser.get('/read', number=ordinary.number).issued,
                         [(self.jia, 1, '哈哈'), (self.bing, 3, '哈哈')])
        self.assertEqual(self.count('practice_sets'), 1)
        self.assertEqual(self.count('issued_sets'), 1)

    def test_form_validation_and_unknown_omit(self):
        issue = self.browser.get('/issue')
        bad_omit = self.browser.submit(
            issue, 'practice-issue', cards=[self.jia, self.yi, self.bing],
            omit_first=[self.jia, 999])
        self.assertEqual(bad_omit.status, 400)
        dup = self.browser.submit(
            issue, 'practice-issue', cards=[self.jia, self.jia], omit_first=[])
        self.assertEqual(dup.status, 400)
        empty = self.browser.submit(issue, 'practice-issue', cards=[], omit_first=[])
        self.assertEqual(empty.status, 400)
        bad_mode = self.browser.submit(
            issue, 'practice-issue', mode='other', cards=[self.jia], omit_first=[])
        self.assertEqual(bad_mode.status, 400)
        self.assertEqual(self.count('practice_sets'), 0)

    def count(self, table: str) -> int:
        from tests.loopback import rows
        return rows(self.folder / 'together.sqlite3', f'SELECT count(*) FROM {table}')[0][0]

    def test_blocked_cards_disqualify_practice(self):
        # 待归属未清时，开练习沿用签发资格：409 并回显签发页现况
        proof = self.browser.submit(self.home, 'pair', left=self.jia, right=self.yi)
        self.assertEqual((proof.status, proof.boundary), (200, 2))
        edited = self.browser.submit(proof, 'proof-edit', start=1, end=4, replacement='轻声')
        separated = self.browser.submit(edited, 'separate')
        self.assertEqual(separated.status, 200)
        issue = self.browser.get('/issue')
        blocked = self.browser.submit(
            issue, 'practice-issue', cards=[self.jia, self.yi, self.bing], omit_first=[])
        self.assertEqual(blocked.status, 409)
        self.assertIn('待归属', blocked.html)
        self.assertEqual(self.count('practice_sets'), 0)
        # 确认归属后资格恢复，练习可开
        resolved = self.browser.submit(separated, 'resolve', target=self.yi)
        self.assertEqual(resolved.status, 200)
        reopened_issue = self.browser.get('/issue')
        opened = self.browser.submit(
            reopened_issue, 'practice-issue',
            cards=[self.jia, self.yi, self.bing], omit_first=[self.jia, self.yi, self.bing])
        self.assertEqual(opened.status, 200, opened.html)
        self.assertIsNotNone(opened.number)
        self.assertEqual(self.count('practice_sets'), 1)

    def test_practice_freezes_current_draft_text(self):
        # 开练习前改写原卡工作稿，练习冻结当次正文而非课程单原文字
        card = self.browser.get('/card', card=self.jia)
        changed = self.browser.submit(card, 'card-edit', start=0, end=2, replacement='甲乙')
        self.assertEqual(changed.status, 200)
        number = self.open_practice(omit=(self.jia,))
        state = self.practice_json(number)
        self.assertEqual(state['cards'][0]['text'], '甲乙')
        self.assertTrue(state['cards'][0]['omit_first'])
        self.assertFalse(state['cards'][1]['omit_first'])
        # 开练习后再改原卡，练习内冻结正文不变
        card_after = self.browser.get('/card', card=self.jia)
        self.browser.submit(card_after, 'card-edit', start=0, end=2, replacement='丙丁')
        self.assertEqual(self.practice_json(number)['cards'][0]['text'], '甲乙')

    def test_raw_json_http_content_type(self):
        number = self.open_practice()
        port = self.browser.port
        conn = HTTPConnection('127.0.0.1', port, timeout=5)
        conn.request('GET', f'/practice?number={number}&format=json')
        response = conn.getresponse()
        self.assertEqual(response.status, 200)
        self.assertIn('application/json', response.getheader('Content-Type'))
        payload = json.loads(response.read().decode('utf-8'))
        self.assertEqual(payload['practice_number'], number)
        conn.close()


class PartitionUnitTest(unittest.TestCase):
    def test_riddle_partitions(self):
        cards = [
            type('C', (), {'card_id': 1, 'text': '哈哈', 'omit_first': True})(),
            type('C', (), {'card_id': 2, 'text': '哈哈', 'omit_first': True})(),
            type('C', (), {'card_id': 3, 'text': '哈哈', 'omit_first': True})(),
        ]
        witness = solve_partition(cards, '哈哈哈哈', {1: (0, 2), 3: (2, 4)})
        self.assertIsNone(witness)
        witness = solve_partition(cards, '哈哈哈哈', {1: (0, 2)})
        self.assertEqual(witness, ((0, 2), (2, 3), (3, 4)))
        witness = solve_partition(cards, '哈哈哈哈', {3: (2, 4)})
        self.assertEqual(witness, ((0, 1), (1, 2), (2, 4)))

    def test_omit_without_permission_unavailable(self):
        cards = [
            type('C', (), {'card_id': 1, 'text': '哈哈', 'omit_first': False})(),
            type('C', (), {'card_id': 2, 'text': '哈哈', 'omit_first': False})(),
            type('C', (), {'card_id': 3, 'text': '哈哈', 'omit_first': False})(),
        ]
        # 三张都只能读两字 -> 实录长度必须为 6
        self.assertIsNone(solve_partition(cards, '哈哈哈哈', ()))
        self.assertIsNotNone(solve_partition(cards, '哈哈哈哈哈哈', ()))


if __name__ == '__main__':
    unittest.main(verbosity=2)
