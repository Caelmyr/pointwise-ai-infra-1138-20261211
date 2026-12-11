from support import CASE, DeskCase


class TestCaptures(DeskCase):
    def setUp(self):
        super().setUp()
        self.open_run()

    def test_reorders_repeated_upload_without_rewriting(self):
        data = [(0, '010', 4), (1, '001', -8)]
        first = self.captures(data)
        repeated = self.captures(list(reversed(data)))
        self.assertEqual(repeated, first | {'created': False})
        rows = self.op('inspect-upload', CASE | {'batch': 'block'})
        self.assertEqual(rows['masks']['001'], 1)
        self.assertEqual(rows['slots'], [0, 1])

    def test_seal_independent_of_packet_boundaries(self):
        data = [(0, '000', 0), (0, '111', 5), (2, '100', -8)]
        self.captures(data)
        fixed = self.op('seal-run', CASE)
        self.desk = self.memory()
        self.open_run()
        self.captures(data[1:], 'later')
        self.captures(data[:1], 'before')
        fragmented = self.op('seal-run', CASE)
        self.assertEqual(fixed['receipt'], fragmented['receipt'])
        self.assertEqual(fragmented['state'], 'sealed')

    def test_rejects_duplicate_coordinate_without_partial_slot(self):
        self.captures([(0, '000', 5)])
        row = {'slot': 0, 'flags': '000', 'score': -3}
        extra = {'slot': 1, 'flags': '111', 'score': 8}
        self.reject(409, 'record-capture', CASE | {'batch': 'other', 'rows': [extra, row]}, 'already exists')
        result = self.op('observations', CASE)
        self.assertEqual(result['total'], 1)
        self.assertEqual(result['rows'][0]['score'], 5)

    def test_sealed_run_only_accepts_exact_existing_upload(self):
        data = [(0, '000', 0)]
        self.captures(data)
        sealed = self.op('seal-run', CASE)
        self.assertFalse(self.captures(data)['created'])
        new = {'slot': 1, 'flags': '001', 'score': 5}
        self.reject(409, 'record-capture', CASE | {'batch': 'after', 'rows': [new]}, 'sealed')
        self.assertEqual(self.op('seal-run', CASE), sealed | {'created': False})

    def test_paging_keeps_camera_coverage_and_filtered_slot(self):
        self.captures([(2, '111', 3), (0, '000', 1), (0, '111', 2)], 'c')
        self.captures([(1, '011', 5)], 'a')
        part = self.op('observations', CASE | {'slot': 0, 'limit': 1})
        self.assertEqual((part['next'], part['total'], part['rows'][0]['flags']), (1, 2, '000'))
        self.assertEqual(part['masks']['111'], 1)
        uploads = self.op('list-uploads', CASE | {'limit': 1})
        self.assertEqual(uploads['next_after'], 'a')

    def test_empty_capture_cannot_be_sealed(self):
        self.reject(409, 'seal-run', CASE, 'no observations')
        self.captures([(0, '000', 0)])
        self.assertTrue(self.op('seal-run', CASE)['created'])

    def test_upload_check_detects_corrupted_material_with_same_row_count(self):
        self.captures([(0, '000', 3), (0, '111', 8)])
        with self.desk.connect(write=True) as conn:
            conn.execute("UPDATE readings SET score=4 WHERE strip='bend' AND slot=0 AND flags='000'")
        self.reject(500, 'inspect-upload', CASE | {'batch': 'block'}, 'digest changed')
        self.assertEqual(self.op('observations', CASE)['total'], 2)
