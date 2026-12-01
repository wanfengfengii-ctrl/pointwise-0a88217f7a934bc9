from dataclasses import replace

from catalog.lessons import CatalogError
from tests.loopback import WebCase, rows, running_app, sample_packet
from workspace.application import create_app


class PrepareTest(WebCase):
    def test_edit_original_cue(self):
        arranged = self.browser.submit(self.home, 'guide', keys='jia yi bing')
        self.assertEqual((arranged.status, arranged.order), (200, [self.jia, self.yi, self.bing]))
        original = self.browser.get('/card', card=self.jia)
        self.assertEqual(original.drafts, {self.jia: '先 慢'})
        edited = self.browser.submit(original, 'card-edit', start=0, end=1, replacement='请')
        self.assertEqual((edited.status, edited.drafts, edited.revisions),
                         (200, {self.jia: '请 慢'}, {self.jia: 1}))
        self.assertEqual(self.browser.get('/card', card=self.yi).drafts, {self.yi: '读 后'})
        self.assertEqual(self.browser.get('/').order, arranged.order)
        self.assertEqual(rows(self.db, 'SELECT card_id, version FROM draft_revisions'), [(self.jia, 1)])

    def test_reject_range_outside_text(self):
        original = self.browser.get('/card', card=self.bing)
        bad = self.browser.submit(original, 'card-edit', start=1, end=3, replacement='唱')
        self.assertEqual(bad.status, 400)
        self.assertIn('选区', bad.html)
        self.assertEqual(bad.drafts, {self.bing: '合读'})
        self.assertEqual(bad.revisions, {self.bing: 0})
        self.assertEqual(self.count('draft_revisions'), 0)

    def test_range_boundaries(self):
        card = self.browser.get('/card', card=self.bing)
        for start, end in ((-1, 1), (0, 3), (2, 1)):
            with self.subTest(span=(start, end)):
                bad = self.browser.submit(card, 'card-edit', start=start, end=end, replacement='唱')
                self.assertEqual((bad.status, bad.drafts), (400, {self.bing: '合读'}))
        added = self.browser.submit(card, 'card-edit', start=2, end=2, replacement='好')
        self.assertEqual(added.drafts, {self.bing: '合读好'})
        stale = self.browser.submit(card, 'card-edit', start=0, end=1, replacement='错')
        self.assertEqual((stale.status, stale.drafts), (409, {self.bing: '合读好'}))
        deleted = self.browser.submit(added, 'card-edit', start=0, end=3, replacement='')
        self.assertEqual((deleted.status, deleted.drafts), (200, {self.bing: ''}))
        self.assertEqual(self.count('draft_revisions'), 2)

    def test_same_text_reorder(self):
        path = self.folder / 'equal.sqlite3'
        with running_app(path, sample_packet(jia='先读', yi='先读')) as browser:
            home = browser.get('/')
            jia, yi, bing = home.order
            self.assertNotEqual(jia, yi)
            reordered = browser.submit(home, 'guide', keys='yi jia bing')
            self.assertEqual(reordered.order, [yi, jia, bing])
            edit = browser.submit(browser.get('/card', card=yi), 'card-edit', start=0, end=1, replacement='齐')
            self.assertEqual(edit.drafts, {yi: '齐读'})
            self.assertEqual(browser.get('/card', card=jia).drafts, {jia: '先读'})
            self.assertEqual(browser.get('/').order, reordered.order)

    def test_unknown_guide_keeps_order(self):
        lesson_id = self.home.forms['guide'].fields['lesson']
        unknown_cue = self.browser.submit(self.home, 'guide', keys='yi missing jia')
        unknown_lesson = self.browser.submit(self.home, 'guide', lesson=lesson_id + '-missing')
        self.assertEqual((unknown_cue.status, unknown_lesson.status), (400, 404))
        self.assertEqual(self.browser.get('/').order, self.home.order)
        self.assertEqual(self.count('cue_order'), 3)

    def test_seed_restart(self):
        path = self.folder / 'restart.sqlite3'
        with running_app(path) as browser:
            home = browser.get('/')
            jia, yi, bing = home.order
            card = browser.get('/card', card=jia)
            self.assertEqual(browser.submit(card, 'card-edit', start=0, end=1, replacement='请').status, 200)
            self.assertEqual(browser.submit(home, 'guide', keys='bing yi jia').order, [bing, yi, jia])
            issued = browser.submit(browser.get('/issue'), 'issue', cards=[jia, yi])
            self.assertIsNotNone(issued.number)
        with running_app(path) as reopened:
            self.assertEqual(reopened.get('/').order, [bing, yi, jia])
            card = reopened.get('/card', card=jia)
            self.assertEqual((card.drafts, card.revisions), ({jia: '请 慢'}, {jia: 1}))
            self.assertEqual(reopened.get('/read', number=issued.number).issued,
                             [(yi, 2, '读 后'), (jia, 3, '请 慢')])
        self.assertEqual(rows(path, 'SELECT count(*) FROM cues'), [(3,)])
        self.assertEqual(rows(path, 'SELECT count(*) FROM lessons'), [(1,)])

    def test_first_intake_rolls_back(self):
        path = self.folder / 'intake.sqlite3'
        packet = sample_packet()
        with self.assertRaises(CatalogError):
            create_app(path, replace(packet, order=('jia', 'missing')))
        self.assertEqual(rows(path, 'SELECT count(*) FROM lessons'), [(0,)])
        self.assertEqual(rows(path, 'SELECT count(*) FROM cues'), [(0,)])
        self.assertEqual(rows(path, 'SELECT count(*) FROM cue_order'), [(0,)])
        with running_app(path, packet) as browser:
            self.assertEqual(len(browser.get('/').order), 3)
