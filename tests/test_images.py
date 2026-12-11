import hashlib

from support import DeskCase, EDGE, REG


class TestImages(DeskCase):
    def setUp(self):
        super().setUp()
        self.op('register-strip', REG)

    def test_publisher_changes_only_its_declared_coordinates(self):
        published = self.layer()
        self.assertEqual((published['slots'], published['generation']), ([1], 1))
        image = self.op('read-image', EDGE)
        self.assertEqual([row['data'] for row in image['tiles']], ['414243', '4e4557', '58595a'])
        self.assertEqual(image['digest'], hashlib.sha256(b'ABCNEWXYZ').hexdigest())

    def test_replay_preserves_original_receipt_after_head_has_advanced(self):
        first = self.layer()
        self.layer(slot=0, source='other', data='333435', expected=1)
        replay = self.layer()
        self.assertEqual(replay, first | {'replayed': True})
        self.assertEqual(self.op('read-image', EDGE)['generation'], 2)

    def test_publisher_rejects_rebound_source_and_wrong_parent(self):
        self.layer()
        body = EDGE | {'source': 'fresh', 'expect_generation': 0, 'tiles': [{'slot': 1, 'data': '222324'}]}
        self.reject(409, 'publish-layer', body, 'different material')
        self.reject(409, 'publish-layer', body | {'source': 'cold'}, 'advanced')
        self.assertEqual(self.op('read-image', EDGE)['generation'], 1)

    def test_absolute_byte_slice_and_tile_fingerprint_share_material(self):
        self.layer()
        view = self.op('image-bytes', EDGE | {'start': 2, 'stop': 7})
        self.assertEqual(bytes.fromhex(view['data']), b'CNEWX')
        fingerprints = self.op('tile-digests', EDGE | {'start': 1, 'limit': 1})
        self.assertEqual(fingerprints['hashes'], [{'slot': 1, 'start': 3, 'stop': 6,
                                                  'digest': hashlib.sha256(b'NEW').hexdigest()}])
        self.assertTrue(self.op('match-material', EDGE | {'slot': 1, 'data': '4e4557'})['matches'])

    def test_multi_tile_publication_is_atomic_on_malformed_second_tile(self):
        body = EDGE | {'source': 'failed', 'expect_generation': 0,
                       'tiles': [{'slot': 1, 'data': '4e4557'}, {'slot': 2, 'data': '33'}]}
        self.reject(400, 'publish-layer', body, 'byte length')
        result = self.op('verify-image', EDGE)
        self.assertEqual(result['head']['generation'], 0)
        self.assertTrue(result['verified'])
        self.assertEqual(self.op('read-slots', EDGE | {'slots': [2, 1]})['tiles'],
                         [{'slot': 2, 'data': '58595a'}, {'slot': 1, 'data': '646566'}])

    def test_publisher_retry_equivalent_coordinate_order(self):
        rows = [{'slot': 0, 'data': '4e4557'}, {'slot': 2, 'data': '949596'}]
        body = EDGE | {'source': 'two', 'expect_generation': 0, 'tiles': rows}
        first = self.op('publish-layer', body)
        repeated = self.op('publish-layer', body | {'tiles': rows[::-1]})
        self.assertEqual(first, repeated | {'replayed': False})
        self.assertEqual(first['slots'], [0, 2])
