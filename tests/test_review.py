from dataclasses import replace

from catalog.lessons import Lesson
from tests.loopback import WebCase, rows, running_app, sample_packet
from workspace.application import create_app


class ReviewTest(WebCase):
    def test_same_text_keeps_card_origin(self):
        for side, start in (('jia', 0), ('yi', 1)):
            with self.subTest(side=side):
                with running_app(self.folder / f'{side}.sqlite3', sample_packet(jia='A', yi='A')) as browser:
                    home = browser.get('/')
                    jia, yi, _ = home.order
                    proof = browser.submit(home, 'pair', left=jia, right=yi)
                    edited = browser.submit(proof, 'proof-edit', start=start, end=start + 1, replacement='AA')
                    self.assertEqual(edited.proof_text, 'AAA')
                    separated = browser.submit(edited, 'separate')
                    expected = {jia: 'AA', yi: 'A'} if side == 'jia' else {jia: 'A', yi: 'AA'}
                    self.assertEqual((separated.status, separated.drafts), (200, expected))
                    self.assertEqual(separated.ready, {jia: True, yi: True})
                    self.assertFalse(separated.replacements)
                    self.assertNotIn('resolve', separated.forms)

    def test_reject_nonadjacent_pair(self):
        bad = self.browser.submit(self.home, 'pair', left=self.jia, right=self.bing)
        self.assertEqual(bad.status, 400)
        self.assertIn('不相邻', bad.html)
        self.assertEqual(self.count('proofs'), 0)
        self.assertEqual(self.count('draft_cards'), 0)
        card = self.browser.get('/card', card=self.bing)
        self.assertEqual(card.drafts, {self.bing: '合读'})
        self.assertEqual(self.browser.submit(card, 'card-edit', start=0, end=1, replacement='齐').status, 200)

    def test_pair_uses_current_order(self):
        changed = self.browser.submit(self.home, 'guide', keys='jia bing yi')
        self.assertEqual(changed.order, [self.jia, self.bing, self.yi])
        self.assertEqual(self.browser.submit(changed, 'pair', left=self.jia, right=self.yi).status, 400)
        good = self.browser.submit(changed, 'pair', left=self.bing, right=self.jia)
        self.assertEqual((good.status, good.proof_text, good.boundary), (200, '先 慢合读', 3))
        self.assertEqual(rows(self.db, 'SELECT left_id, right_id FROM proofs'), [(self.jia, self.bing)])

    def test_same_or_other_lesson_cannot_pair(self):
        packet = replace(sample_packet(), lesson=Lesson('qinghe-other', '另一班'))
        create_app(self.db, packet)
        other = self.browser.get('/', lesson='qinghe-other').order[0]
        for right in (self.jia, other):
            with self.subTest(right=right):
                rejected = self.browser.submit(self.home, 'pair', left=self.jia, right=right)
                self.assertEqual(rejected.status, 400)
        self.assertEqual(self.count('proofs'), 0)
        self.assertEqual(self.count('draft_cards'), 0)

    def test_assign_cross_card_replacement(self):
        separated = self.cross()
        self.assertEqual(separated.status, 200)
        self.assertEqual(list(separated.replacements.values()), ['轻声'])
        self.assertEqual(separated.drafts, {self.jia: '先 慢', self.yi: '读 后'})
        self.assertEqual(separated.ready, {self.jia: False, self.yi: False})
        self.assertEqual(separated.forms['resolve'].options['target'], ['', str(self.jia), str(self.yi)])
        resolved = self.browser.submit(separated, 'resolve', target=self.yi)
        self.assertEqual((resolved.status, resolved.confirmed), (200, self.yi))
        self.assertEqual(resolved.drafts, {self.jia: '先', self.yi: '轻声 后'})
        self.assertEqual(resolved.ready, {self.jia: True, self.yi: True})

    def test_equal_flattened_text(self):
        cases = ((1, 'AA', False), (2, 'AAA', True))
        for end, replacement, pending in cases:
            with self.subTest(end=end):
                path = self.folder / f'collision-{end}.sqlite3'
                with running_app(path, sample_packet(jia='A', yi='A')) as browser:
                    home = browser.get('/')
                    jia, yi, _ = home.order
                    proof = browser.submit(home, 'pair', left=jia, right=yi)
                    self.assertEqual((proof.proof_text, proof.boundary), ('AA', 1))
                    edited = browser.submit(proof, 'proof-edit', start=0, end=end, replacement=replacement)
                    self.assertEqual(edited.proof_text, 'AAA')
                    separated = browser.submit(edited, 'separate')
                    self.assertEqual(separated.status, 200)
                    self.assertEqual(separated.ready, {jia: not pending, yi: not pending})
                    if pending:
                        self.assertEqual(list(separated.replacements.values()), ['AAA'])
                        self.assertEqual(separated.drafts, {jia: 'A', yi: 'A'})
                        self.assertEqual(separated.forms['resolve'].options['target'], ['', str(jia), str(yi)])
                    else:
                        self.assertFalse(separated.replacements)
                        self.assertEqual(separated.drafts, {jia: 'AA', yi: 'A'})

    def test_empty_cross_replacement(self):
        separated = self.cross(replacement='')
        self.assertEqual(list(separated.replacements.values()), [''])
        self.assertEqual(separated.ready, {self.jia: False, self.yi: False})
        resolved = self.browser.submit(separated, 'resolve', target=self.yi)
        self.assertEqual(resolved.drafts, {self.jia: '先', self.yi: ' 后'})
        self.assertEqual(resolved.confirmed, self.yi)

    def test_unknown_proof_does_not_change_cards(self):
        result = self.browser.request('POST', '/separate', {'proof': 9999})
        self.assertEqual(result.status, 404)
        self.assertEqual(self.count('draft_revisions'), 0)
        self.assertEqual(self.count('pending_replacements'), 0)

    def test_choose_left(self):
        resolved = self.browser.submit(self.cross(), 'resolve', target=self.jia)
        self.assertEqual((resolved.status, resolved.confirmed), (200, self.jia))
        self.assertEqual(resolved.drafts, {self.jia: '先轻声', self.yi: ' 后'})

    def test_resolve_after_independent_edit(self):
        separated = self.cross()
        original = self.browser.get('/card', card=self.jia)
        edited = self.browser.submit(original, 'card-edit', start=0, end=1, replacement='请')
        self.assertEqual((edited.status, edited.drafts), (200, {self.jia: '请 慢'}))
        resolved = self.browser.submit(separated, 'resolve', target=self.yi)
        self.assertEqual(resolved.drafts, {self.jia: '请', self.yi: '轻声 后'})
        self.assertEqual(resolved.confirmed, self.yi)
        accepted = self.count('draft_revisions')
        repeated = self.browser.submit(separated, 'resolve', target=self.yi)
        self.assertEqual(repeated.status, 409)
        self.assertEqual(self.count('draft_revisions'), accepted)
        self.assertEqual(self.browser.get('/card', card=self.jia).drafts, {self.jia: '请'})

    def test_longer_independent_edit(self):
        separated = self.cross()
        page = self.browser.get('/card', card=self.jia)
        protected = self.browser.submit(page, 'card-edit', start=1, end=3, replacement='越过')
        self.assertEqual((protected.status, protected.drafts), (400, {self.jia: '先 慢'}))
        edited = self.browser.submit(page, 'card-edit', start=0, end=1, replacement='现在请')
        self.assertEqual(edited.drafts, {self.jia: '现在请 慢'})
        self.assertIn('[3, 5)', edited.html)
        right = self.browser.get('/card', card=self.yi)
        right = self.browser.submit(right, 'card-edit', start=1, end=3, replacement=' 再读')
        self.assertEqual(right.drafts, {self.yi: '读 再读'})
        resolved = self.browser.submit(separated, 'resolve', target=self.yi)
        self.assertEqual((resolved.status, resolved.drafts), (200, {self.jia: '现在请', self.yi: '轻声 再读'}))
        self.assertEqual(self.browser.get('/card', card=self.jia).drafts, {self.jia: '现在请'})

    def test_invalid_target_leaves_pending_open(self):
        separated = self.cross()
        invalid = self.browser.submit(separated, 'resolve', target=self.bing)
        self.assertEqual(invalid.status, 409)
        self.assertEqual(self.count('draft_revisions'), 0)
        self.assertEqual(rows(self.db, 'SELECT target_id FROM pending_replacements'), [(None,)])
        valid = self.browser.submit(separated, 'resolve', target=self.yi)
        self.assertEqual(valid.confirmed, self.yi)

    def test_replay_once(self):
        page = self.cross()
        confirmed = self.browser.submit(page, 'resolve', target=self.yi)
        revisions = rows(self.db, 'SELECT * FROM draft_revisions ORDER BY card_id, version')
        self.assertEqual(len(revisions), 2)
        for target in (self.yi, self.jia):
            self.assertEqual(self.browser.submit(page, 'resolve', target=target).status, 409)
        proof_id = rows(self.db, 'SELECT proof_id FROM pending_replacements')[0][0]
        reread = self.browser.get('/separate', proof=proof_id)
        self.assertEqual((reread.confirmed, reread.drafts), (self.yi, confirmed.drafts))
        self.assertEqual(rows(self.db, 'SELECT * FROM draft_revisions ORDER BY card_id, version'), revisions)

    def test_real_boundary_and_unicode_coordinates(self):
        path = self.folder / 'unicode.sqlite3'
        with running_app(path, sample_packet(jia='朗🙂', yi='读后')) as browser:
            home = browser.get('/')
            jia, yi, _ = home.order
            proof = browser.submit(home, 'pair', left=jia, right=yi)
            self.assertEqual((proof.proof_text, proof.boundary), ('朗🙂读后', 2))
            ambiguous = browser.submit(proof, 'proof-edit', start=2, end=2, replacement='齐')
            self.assertEqual((ambiguous.status, ambiguous.proof_text), (400, '朗🙂读后'))
            invalid = browser.submit(proof, 'proof-edit', start=0, end=5, replacement='齐')
            self.assertEqual((invalid.status, invalid.proof_text), (400, '朗🙂读后'))
            self.assertEqual(rows(path, 'SELECT count(*) FROM proof_edits'), [(0,)])
            local = browser.submit(proof, 'proof-edit', start=1, end=2, replacement='声')
            self.assertEqual((local.status, local.proof_text), (200, '朗声读后'))
            stale = browser.submit(proof, 'proof-edit', start=2, end=3, replacement='错')
            self.assertEqual((stale.status, stale.proof_text), (409, '朗声读后'))
            later = browser.submit(local, 'proof-edit', start=2, end=3, replacement='诵')
            separated = browser.submit(later, 'separate')
            self.assertEqual(separated.drafts, {jia: '朗声', yi: '诵后'})
            self.assertFalse(separated.replacements)

    def test_overlap_open_proof_and_return_to_cards(self):
        proof = self.browser.submit(self.home, 'pair', left=self.jia, right=self.yi)
        blocked = self.browser.submit(self.home, 'pair', left=self.yi, right=self.bing)
        self.assertEqual(blocked.status, 409)
        self.assertNotIn('card-edit', self.browser.get('/card', card=self.yi).forms)
        self.assertEqual(self.browser.submit(proof, 'separate').status, 200)
        card = self.browser.get('/card', card=self.yi)
        self.assertEqual(self.browser.submit(card, 'card-edit', start=0, end=1, replacement='诵').status, 200)
