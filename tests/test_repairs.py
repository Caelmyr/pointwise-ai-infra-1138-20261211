from support import CASE, DeskCase, EDGE


class TestRepairs(DeskCase):
    def setUp(self):
        super().setUp()
        self.reviewed()

    def test_different_layouts_count_bytes_at_physical_renderer_offsets(self):
        local = self.stage(work='local')
        stripe = self.stage('stripe', work='stripe')
        self.assertEqual(local['instructions'], [{'start': 0, 'data': '616263'}, {'start': 6, 'data': '78797a'}])
        self.assertEqual(stripe['instructions'], [{'start': 0, 'data': '61626364656678797a'}])
        self.assertEqual((local['payload_bytes'], stripe['payload_bytes']), (6, 9))
        self.assertEqual((local['commands'], stripe['commands']), (2, 1))

    def test_prepare_only_accepts_explicit_reviewed_distinct_slots(self):
        body = CASE | {'work': 'one', 'layout': 'stripe', 'slots': [1]}
        self.reject(409, 'prepare', body, 'approved reference')
        self.reject(400, 'prepare', body | {'slots': [0, 0]}, 'duplicate')
        self.reject(404, 'inspect-plan', EDGE | {'work': 'one'}, 'unknown work')

    def test_prepared_bytes_and_proof_survive_later_publication(self):
        first = self.stage('stripe')
        self.layer()
        replay = self.stage('stripe', slots=[2, 0])
        self.assertEqual(replay, first | {'replayed': True})
        self.assertEqual(replay['base_generation'], 0)
        self.assertEqual(self.op('read-image', EDGE)['generation'], 1)

    def test_work_key_rejects_new_layout_or_scope(self):
        plan = self.stage()
        packet = CASE | {'work': 'field', 'layout': 'stripe', 'slots': [0, 2]}
        self.reject(409, 'prepare', packet, 'different scope')
        result = self.op('inspect-ranges', EDGE | {'work': 'field'})
        self.assertEqual(result['proof'], plan['proof'])
        self.assertEqual(result['ranges'], [{'start': 0, 'stop': 3, 'bytes': 3},
                                            {'start': 6, 'stop': 9, 'bytes': 3}])

    def test_contiguous_slots_coalesce_under_spans(self):
        self.op('mark-reference', CASE | {'slot': 1, 'replacement': '6d6964', 'note': 'contiguous'})
        result = self.stage(slots=[1, 0])
        self.assertEqual(result['instructions'], [{'start': 0, 'data': '6162636d6964'}])
        self.assertEqual(result['commands'], 1)
        self.assertEqual(result['payload_bytes'], 6)

    def test_estimate_reports_exact_slack_and_mutates_no_work(self):
        estimate = self.op('estimate', CASE | {'slots': [2, 0], 'limits': {'commands': 1, 'payload_bytes': 8}})
        layouts = estimate['estimates']
        self.assertEqual(layouts['spans']['remaining'], {'commands': -1, 'payload_bytes': 2})
        self.assertEqual(layouts['stripe']['remaining'], {'commands': 0, 'payload_bytes': -1})
        self.assertFalse(layouts['stripe']['fits'])
        self.assertEqual(self.op('list-work', EDGE)['work'], [])
