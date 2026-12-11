from support import CASE, DeskCase


class TestDiagnosis(DeskCase):
    def test_two_mask_report_distinguishes_missing_and_zero(self):
        self.open_run()
        self.captures([(0, '000', -4), (0, '111', -4), (1, '000', 0), (2, '000', 5), (2, '111', -3)])
        self.op('seal-run', CASE)
        result = self.op('diagnose', CASE)
        self.assertEqual([row['comparison']['delta'] for row in result['rows']], [0, None, -8])
        self.assertEqual(result['signs'], {'positive': 0, 'negative': 1, 'equal': 1, 'unobserved': 1})
        self.assertEqual(result['extent']['min_slots'], [2])

    def test_camera_pair_comparison_stays_at_declared_coordinate(self):
        self.open_run()
        self.captures([(0, '011', 10), (0, '100', 3), (1, '011', 99), (1, '100', 99)])
        self.op('seal-run', CASE)
        slot = self.op('compare-slot', CASE | {'slot': 0, 'control': '011', 'trial': '100'})
        self.assertEqual(slot['comparison'], {'start': 10, 'stop': 3, 'missing': [], 'delta': -7})
        self.assertEqual(slot['observed_masks'], ['011', '100'])

    def test_references_need_seal_and_are_immutable(self):
        self.open_run()
        mark = CASE | {'slot': 0, 'replacement': '616263', 'note': 'signed'}
        self.reject(409, 'mark-reference', mark, 'not been sealed')
        self.captures([(0, '000', 1)])
        self.op('seal-run', CASE)
        self.assertTrue(self.op('mark-reference', mark)['created'])
        self.assertFalse(self.op('mark-reference', mark)['created'])
        self.reject(409, 'mark-reference', mark | {'replacement': '78797a'}, 'immutable')
        self.assertEqual(self.op('reference-at', CASE | {'slot': 0})['replacement'], mark['replacement'])

    def test_report_rejects_identical_capture_masks(self):
        self.reviewed()
        self.reject(400, 'diagnose', CASE | {'control': '011', 'trial': '011'}, 'different')
        self.assertEqual(self.op('diagnose', CASE)['manual_slots'], [0, 2])

    def test_compare_runs_pairs_equal_masks_and_keeps_missing_sides(self):
        self.reviewed()
        self.open_run('morning')
        self.captures([(0, '000', 3), (0, '100', 0)], run='morning')
        self.op('seal-run', CASE | {'run': 'morning'})
        result = self.op('compare-runs', {'strip': 'bend', 'before': 'evening', 'after': 'morning'})
        self.assertEqual(result['rows'][0]['deltas'], {'000': 8})
        self.assertEqual(result['rows'][0]['missing_first'], ['100'])
        self.assertEqual(result['rows'][0]['missing_second'], ['111'])
        self.assertNotEqual(result['before_seal'], result['after_seal'])

    def test_reference_export_marks_incomplete_pair_without_inventing_score(self):
        self.reviewed()
        result = self.op('reference-material', CASE)
        self.assertEqual(result['references'], [{'slot': 0, 'replacement': '616263', 'complete_endpoints': True},
                                                {'slot': 2, 'replacement': '78797a', 'complete_endpoints': False}])

    def test_single_coordinate_requires_a_real_slot(self):
        self.reviewed()
        self.reject(400, 'compare-slot', CASE | {'slot': None}, 'slot must')
        self.reject(400, 'compare-slot', CASE | {'slot': 3}, 'slot must')
        self.assertEqual(self.op('compare-slot', CASE | {'slot': 0})['slot'], 0)
