from tests.loopback import WebCase, running_app


class IssueTest(WebCase):
    def test_issue_blocks_both_affected_cards(self):
        self.assertEqual(self.cross().status, 200)
        issue = self.browser.get('/issue')
        self.assertEqual(issue.ready, {self.jia: False, self.yi: False, self.bing: True})
        for target in (self.jia, self.yi):
            blocked = self.browser.submit(issue, 'issue', cards=[target])
            self.assertEqual(blocked.status, 409)
            self.assertIn('待归属', blocked.html)
            self.assertIsNone(blocked.number)
        self.assertEqual(self.count('issued_sets'), 0)
        self.assertEqual(self.count('issued_cards'), 0)

    def test_mixed_selection_and_after_confirmation(self):
        separated = self.cross()
        issue = self.browser.get('/issue')
        blocked = self.browser.submit(issue, 'issue', cards=[self.bing, self.yi])
        self.assertEqual((blocked.status, self.count('issued_sets'), self.count('issued_cards')), (409, 0, 0))
        unrelated = self.browser.submit(issue, 'issue', cards=[self.bing])
        self.assertEqual(unrelated.status, 200)
        self.assertEqual(self.browser.get('/read', number=unrelated.number).issued, [(self.bing, 3, '合读')])
        self.assertEqual(self.browser.submit(separated, 'resolve', target=self.yi).status, 200)
        cleared = self.browser.get('/issue')
        self.assertEqual(cleared.ready, {self.jia: True, self.yi: True, self.bing: True})
        new = self.browser.submit(cleared, 'issue', cards=[self.yi, self.jia])
        self.assertEqual(self.browser.get('/read', number=new.number).issued,
                         [(self.jia, 1, '先'), (self.yi, 2, '轻声 后')])
        self.assertEqual(self.count('issued_sets'), 2)

    def test_issued_card_reads_original_text(self):
        issued = self.browser.submit(self.browser.get('/issue'), 'issue', cards=[self.yi, self.jia])
        expected = [(self.jia, 1, '先 慢'), (self.yi, 2, '读 后')]
        self.assertEqual(issued.status, 200)
        self.assertEqual(self.browser.get('/read', number=issued.number).issued, expected)
        yi = self.browser.get('/card', card=self.yi)
        self.assertEqual(self.browser.submit(yi, 'card-edit', start=0, end=1, replacement='诵').status, 200)
        self.assertEqual(self.browser.get('/read', number=issued.number).issued, expected)

    def test_ordered_subset(self):
        issue = self.browser.get('/issue')
        issued = self.browser.submit(issue, 'issue', cards=[self.bing, self.jia])
        reader = self.browser.get('/read', number=issued.number)
        self.assertEqual((reader.status, reader.issued), (200, [(self.jia, 1, '先 慢'), (self.bing, 3, '合读')]))

    def test_new_issue_old_number_after_restart(self):
        path = self.folder / 'issued-restart.sqlite3'
        with running_app(path) as browser:
            home = browser.get('/')
            jia, yi, _ = home.order
            old = browser.submit(browser.get('/issue'), 'issue', cards=[jia, yi])
            card = browser.get('/card', card=yi)
            self.assertEqual(browser.submit(card, 'card-edit', start=0, end=1, replacement='诵').status, 200)
            self.assertEqual(browser.submit(home, 'guide', keys='yi jia bing').status, 200)
            new = browser.submit(browser.get('/issue'), 'issue', cards=[jia, yi])
            self.assertEqual((old.status, new.status), (200, 200))
            self.assertNotEqual(old.number, new.number)
        with running_app(path) as restarted:
            self.assertEqual(restarted.get('/read', number=old.number).issued,
                             [(jia, 1, '先 慢'), (yi, 2, '读 后')])
            self.assertEqual(restarted.get('/read', number=new.number).issued,
                             [(yi, 1, '诵 后'), (jia, 2, '先 慢')])

    def test_unknown_number(self):
        lookup = self.browser.get('/read')
        unknown = self.browser.submit(lookup, 'read', number=9999)
        self.assertEqual(unknown.status, 404)
        self.assertIn('未找到', unknown.html)
        self.assertFalse(unknown.issued)
        self.assertEqual(self.count('issued_sets'), 0)
