"""Check that the sample works through ordinary issuance and readback."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from catalog.intake import load_lesson_packet
from tests.loopback import running_app


ROOT = Path(__file__).resolve().parent


class ReadTogetherSeedTest(unittest.TestCase):
    def test_same_text_originals_in_ordinary_issue(self):
        packet = load_lesson_packet(ROOT / 'samples' / 'read_together.json')
        with TemporaryDirectory() as folder:
            database = Path(folder) / 'lesson.sqlite3'
            with running_app(database, packet) as browser:
                home = browser.get('/')
                self.assertEqual(home.status, 200)
                card_ids = home.order
                self.assertEqual(len(card_ids), 3)
                self.assertEqual(len(set(card_ids)), 3)
                issue = browser.get('/issue')
                self.assertEqual(issue.status, 200)
                self.assertEqual(issue.ready, dict.fromkeys(card_ids, True))
                reply = browser.submit(issue, 'issue', cards=card_ids[::-1])
                self.assertEqual(reply.status, 200)
                self.assertIsNotNone(reply.number)
                expected = [(card_id, position, '哈哈')
                            for position, card_id in enumerate(card_ids, 1)]
                first_read = browser.get('/read', number=reply.number)
                self.assertEqual((first_read.status, first_read.issued), (200, expected))
                reorder = browser.submit(home, 'guide', keys='bing yi jia')
                self.assertEqual((reorder.status, reorder.order), (200, card_ids[::-1]))
            with running_app(database, packet) as restarted:
                home = restarted.get('/')
                self.assertEqual((home.status, home.order), (200, card_ids[::-1]))
                frozen = restarted.get('/read', number=reply.number)
                self.assertEqual((frozen.status, frozen.issued), (200, expected))
        print('READ_TOGETHER_SEED ' + json.dumps({'number': reply.number, 'cards': frozen.issued},
                                                 ensure_ascii=False), flush=True)


if __name__ == '__main__':
    unittest.main(verbosity=2)
