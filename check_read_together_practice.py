"""Check the READ_TOGETHER practice flow end to end over loopback HTTP.

Mirrors check_read_together_seed.py: uses the same sample packet and the real
WSGI server through tests.loopback.Browser, then prints a machine-readable
READ_TOGETHER_PRACTICE marker.
"""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from catalog.intake import load_lesson_packet
from tests.loopback import running_app


ROOT = Path(__file__).resolve().parent
PACKET = ROOT / 'samples' / 'read_together.json'


class ReadTogetherPracticeCheck(unittest.TestCase):
    def test_riddle_partition_and_result_readback(self):
        packet = load_lesson_packet(PACKET)
        with TemporaryDirectory() as folder:
            database = Path(folder) / 'practice.sqlite3'
            with running_app(database, packet) as browser:
                home = browser.get('/')
                jia, yi, bing = home.order
                self.assertEqual((jia, yi, bing), (1, 2, 3))

                issue = browser.get('/issue')
                self.assertEqual(issue.status, 200)
                opened = browser.submit(
                    issue, 'practice-issue',
                    lesson='qinghe-together', mode='practice',
                    cards=[jia, yi, bing], omit_first=[jia, yi, bing],
                )
                self.assertEqual(opened.status, 200, opened.html)
                number = opened.number
                self.assertIsNotNone(number)

                state = json.loads(browser.get(
                    '/practice', number=number, format='json').html)
                self.assertEqual(state['cards'][0], {
                    'card_id': jia, 'position': 1, 'name': '甲 · 开句',
                    'text': '哈哈', 'omit_first': True,
                })
                self.assertIsNone(state['transcript'])
                self.assertIsNone(state['compatible'])

                page = browser.get('/practice', number=number)
                recorded = browser.submit(page, 'practice-record', transcript='哈哈哈哈')
                self.assertEqual(recorded.status, 200)

                first = browser.submit(recorded, f'credit-{jia}',
                                       card=jia, start=0, end=2)
                self.assertEqual(first.status, 200, first.html)
                state = json.loads(browser.get(
                    '/practice', number=number, format='json').html)
                self.assertEqual(state['credits'], [{'card_id': jia, 'start': 0, 'end': 2}])
                self.assertEqual(
                    {(item['card_id'], item['start'], item['end']) for item in state['available']},
                    {(yi, 2, 3), (bing, 3, 4)},
                )

                # 同卡同区间重投复领原核认
                replay = browser.submit(recorded, f'credit-{jia}',
                                         card=jia, start=0, end=2)
                self.assertEqual(replay.status, 200)
                self.assertEqual(
                    len(json.loads(browser.get('/practice', number=number, format='json').html)['credits']),
                    1,
                )

                # 首尾各认两字则乙无段：第二笔必须 409 且现况不变
                conflict = browser.submit(first, f'credit-{bing}',
                                          card=bing, start=2, end=4)
                self.assertEqual(conflict.status, 409)
                self.assertIn('完整划界', conflict.html)
                state = json.loads(browser.get(
                    '/practice', number=number, format='json').html)
                self.assertEqual(state['credits'], [{'card_id': jia, 'start': 0, 'end': 2}])
                self.assertTrue(state['compatible'])

                yi_credit = browser.submit(conflict, f'credit-{yi}',
                                           card=yi, start=2, end=3)
                self.assertEqual(yi_credit.status, 200, yi_credit.html)
                bing_credit = browser.submit(yi_credit, f'credit-{bing}',
                                             card=bing, start=3, end=4)
                self.assertEqual(bing_credit.status, 200, bing_credit.html)

                finished = browser.submit(bing_credit, 'practice-finish', number=number)
                self.assertEqual(finished.status, 200, finished.html)
                result_number = finished.number
                self.assertIsNotNone(result_number)

                result = json.loads(browser.get(
                    '/practice/result', number=result_number, format='json').html)
                self.assertEqual(result['result_number'], result_number)
                self.assertEqual(result['practice_number'], number)
                self.assertEqual(result['transcript'], '哈哈哈哈')
                self.assertEqual([card['card_id'] for card in result['cards']],
                                 [jia, yi, bing])
                self.assertEqual(result['credits'], [
                    {'card_id': jia, 'start': 0, 'end': 2},
                    {'card_id': yi, 'start': 2, 'end': 3},
                    {'card_id': bing, 'start': 3, 'end': 4},
                ])
                result_page = browser.get('/practice/result', number=result_number)
                self.assertEqual(result_page.status, 200)

                # 普通签发与旧领取照常
                ordinary = browser.submit(browser.get('/issue'), 'issue',
                                          cards=[jia, yi, bing])
                self.assertEqual(ordinary.status, 200)
                read = browser.get('/read', number=ordinary.number)
                self.assertEqual(
                    read.issued,
                    [(jia, 1, '哈哈'), (yi, 2, '哈哈'), (bing, 3, '哈哈')],
                )

            # 重开可续办，结课号从网页与 JSON 查回同一固定件
            with running_app(database, packet) as restarted:
                again = json.loads(restarted.get(
                    '/practice/result', number=result_number, format='json').html)
                self.assertEqual(again['transcript'], '哈哈哈哈')
                self.assertEqual(again['credits'], result['credits'])
                self.assertEqual(restarted.get('/practice/result', number=result_number).status, 200)

        print('READ_TOGETHER_PRACTICE ' + json.dumps({
            'practice_number': number,
            'result_number': result_number,
            'transcript': '哈哈哈哈',
            'credits': result['credits'],
            'cards': [(card['card_id'], card['position'], card['name'],
                       card['text'], card['omit_first']) for card in result['cards']],
        }, ensure_ascii=False), flush=True)


if __name__ == '__main__':
    unittest.main(verbosity=2)
