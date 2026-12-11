from support import DeskCase, EDGE, REG


class TestStrips(DeskCase):
    def test_registration_preserves_fixed_geometry_and_is_replayable(self):
        first = self.op('register-strip', REG)
        replay = self.op('register-strip', REG)
        self.assertEqual(first['extent'], 9)
        self.assertTrue(first['created'])
        self.assertEqual(replay, first | {'created': False})
        self.assertEqual(self.op('read-image', EDGE)['generation'], 0)

    def test_conflicting_registration_does_not_replace_initial_bytes(self):
        self.op('register-strip', REG)
        self.reject(409, 'register-strip', REG | {'tiles': ['414244', '646566', '58595a']}, 'already')
        self.assertEqual(self.op('image-bytes', EDGE | {'start': 0, 'stop': 3})['data'], '414243')

    def test_slot_and_byte_windows_use_exclusive_end(self):
        self.op('register-strip', REG)
        result = self.op('describe', EDGE | {'start': 1, 'limit': 1})
        self.assertEqual(result['slots'], [{'slot': 1, 'start': 3, 'stop': 6}])
        location = self.op('locate', EDGE | {'byte': 6})
        self.assertEqual((location['slot'], location['inside']), (2, 0))
        empty = self.op('describe', EDGE | {'start': 3})
        self.assertEqual(empty['slots'], [])
        self.assertFalse(empty['window']['more'])

    def test_registry_indexes_station_and_cursor(self):
        self.op('register-strip', REG)
        self.op('register-strip', REG | {'strip': 'west'})
        self.op('register-strip', REG | {'strip': 'isle', 'station': 'headland'})
        first = self.op('list-strips', {'station': 'valley', 'limit': 1})
        self.assertEqual(first['next'], 'bend')
        next_page = self.op('list-strips', {'station': 'valley', 'after': first['next']})
        self.assertEqual([item['strip'] for item in next_page['strips']], ['west'])
        self.assertIsNone(next_page['next'])

    def test_rejects_wrong_width_and_nonhex_material(self):
        self.reject(400, 'register-strip', REG | {'tiles': ['41']}, 'byte length')
        self.reject(400, 'register-strip', REG | {'tiles': ['41424G']}, 'lowercase hex')
        self.reject(404, 'describe', EDGE, 'unknown strip')

    def test_station_overview_uses_distinct_widths(self):
        self.op('register-strip', REG)
        self.op('register-strip', REG | {'strip': 'west', 'tiles': ['4142', '4344'], 'tile_bytes': 2})
        counts = self.op('capacities', {'station': 'valley'})
        self.assertEqual(counts['extent'], 13)
        self.assertEqual([row['tile_bytes'] for row in counts['widths']], [2, 3])
        station = self.op('station-overview', {'station': 'valley'})
        self.assertEqual(station['stations'][0]['width_range'], {'minimum': 2, 'maximum': 3})
