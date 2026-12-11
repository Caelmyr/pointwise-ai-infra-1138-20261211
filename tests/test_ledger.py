import json

from tileloom.contracts import encode

from support import DeskCase, EDGE


class TestLedger(DeskCase):
    def setUp(self):
        super().setUp()
        self.reviewed()

    def test_timeline_cursor_preserves_every_generation_and_digest(self):
        plan = self.stage()
        receipt = self.activate(plan)
        self.layer(expected=1)
        head = self.op('timeline', EDGE | {'limit': 1})
        self.assertEqual(head['next_after'], 0)
        tail = self.op('timeline', EDGE | {'after': head['next_after'], 'limit': 2})
        self.assertEqual([row['generation'] for row in tail['items']], [1, 2])
        self.assertIsNone(tail['next_after'])
        self.assertEqual(tail['items'][0]['digest'], receipt['version']['digest'])

    def test_active_repair_receipt_always_bound_to_original_publication(self):
        plan = self.stage()
        query = EDGE | {'work': 'field'}
        self.assertEqual(self.op('check-work', query)['state'], 'prepared')
        self.activate(plan)
        first = self.op('check-work', query)
        self.assertEqual(first['state'], 'published')
        self.assertTrue(first['active'])
        self.layer(expected=1)
        final = self.op('check-work', query)
        self.assertFalse(final['active'])
        self.assertEqual((final['current_generation'], final['published_generation']), (2, 1))
        self.assertTrue(final['proof_valid'])

    def test_slot_history_uses_changed_coordinates_not_command_range(self):
        plan = self.stage('stripe')
        self.activate(plan)
        self.layer(expected=1)
        history = self.op('slot-history', EDGE | {'slot': 1, 'after': 0})
        self.assertEqual(history['changes'], [{'generation': 2, 'action': 'layer', 'source': 'fresh'}])
        totals = self.op('version-totals', EDGE | {'after': 0})
        self.assertEqual(totals['actions'], {'initial': 0, 'layer': 1, 'repair': 1})
        self.assertEqual(totals['by_slot'], [{'slot': 0, 'changes': 1}, {'slot': 1, 'changes': 1},
                                            {'slot': 2, 'changes': 1}])

    def test_version_audit_links_parent_content_and_repair_proof(self):
        plan = self.stage()
        self.activate(plan)
        item = self.op('inspect-version', EDGE | {'generation': 1})
        parent = self.op('inspect-version', EDGE | {'generation': 0})
        self.assertEqual(item['parent_digest'], parent['digest'])
        self.assertEqual(item['repair_proof'], plan['proof'])
        self.assertTrue(item['head_digest_matches'])
        self.assertIsNone(parent['head_digest_matches'])
        self.assertTrue(self.op('inspect-head', EDGE)['receipt_valid'])

    def test_unsigned_preparation_never_enters_publications(self):
        self.stage()
        self.assertEqual(self.op('publications', EDGE)['items'], [])
        self.layer()
        result = self.op('check-work', EDGE | {'work': 'field'})
        self.assertEqual(result['state'], 'prepared-on-older-image')
        self.assertIsNone(result['published_generation'])

    def test_verified_timeline_checks_written_scope_and_paginates(self):
        self.activate(self.stage())
        self.layer(expected=1)
        result = self.op('verify-timeline', EDGE | {'limit': 2})
        self.assertTrue(result['contiguous'])
        self.assertEqual(result['seen'], [0, 1])
        self.assertEqual(result['defects'], [])
        self.assertEqual(result['next_after'], 1)
        self.reject(400, 'verify-timeline', EDGE | {'after': 3}, 'beyond')

    def test_ledger_attestation_checks_receipt_against_published_target_set(self):

        plan = self.stage()
        self.activate(plan)
        with self.desk.connect(write=True) as conn:
            payload = conn.execute("SELECT report FROM receipt WHERE strip='bend' AND work='field'").fetchone()[0]
            amended = json.loads(payload) | {'targets': [0, 1, 2]}
            conn.execute("UPDATE receipt SET report=? WHERE strip='bend' AND work='field'", (encode(amended),))
        result = self.op('check-work', EDGE | {'work': 'field'})
        self.assertFalse(result['proof_valid'])
        self.assertEqual(result['published_generation'], 1)
