import sqlite3

from support import DeskCase, EDGE
from tileloom.contracts import Invalid
from tileloom.receiver.models import apply_instructions
from tileloom.storage import CacheDesk
from tileloom.strips.api import fetch


class TestReceiver(DeskCase):
    def setUp(self):
        super().setUp()
        self.reviewed()

    def test_activation_after_reopen_publishes_pixels_and_one_receipt(self):
        self.persist()
        plan = self.stage('stripe')
        self.desk = CacheDesk(self.path)
        first = self.activate(plan)
        again = self.activate(plan)
        self.assertEqual(first | {'replayed': True}, again)
        self.assertEqual(first['version']['slots'], [0, 2])
        image = self.op('read-image', EDGE)
        self.assertEqual((image['generation'], image['digest']), (1, first['version']['digest']))
        self.assertEqual([tile['data'] for tile in image['tiles']], ['616263', '646566', '78797a'])

    def test_activation_validates_exact_proof_before_writing_bytes(self):
        self.stage()
        self.reject(409, 'activate', EDGE | {'work': 'field', 'proof': '1' * 64}, 'proof mismatch')
        self.reject(404, 'receipt', EDGE | {'work': 'field'}, 'no published')
        self.assertEqual(self.op('read-image', EDGE)['generation'], 0)

    def test_old_work_rebases_when_layer_only_touches_unselected_slot(self):
        plan = self.stage('stripe')
        self.layer()
        released = self.activate(plan)
        self.assertEqual(released['replayed'], False)
        self.assertEqual(released['merge']['mode'], 'rebase')
        self.assertEqual(released['merge']['base_generation'], 0)
        self.assertEqual(released['merge']['current_generation'], 1)
        self.assertEqual(released['merge']['preserved_neighbor_slots'], [1])
        self.assertEqual((released['before_generation'], released['version']['generation']), (1, 2))
        self.assertEqual(released['version']['slots'], [0, 2])
        self.assertEqual(released['writes'], {'commands': 1, 'payload_bytes': 9})
        image = self.op('read-image', EDGE)
        self.assertEqual((image['generation'], image['digest']), (2, released['version']['digest']))
        self.assertEqual([tile['data'] for tile in image['tiles']], ['616263', '4e4557', '78797a'])
        receipt = self.op('receipt', EDGE | {'work': 'field'})
        self.assertEqual(receipt['executed_writes'],
                         [{'start': 0, 'data': '6162634e455778797a'}])
        self.assertTrue(self.op('compare-publication', EDGE | {'work': 'field'})['same_content'])

    def test_drifted_target_conflicts_and_keeps_existing_image(self):
        plan = self.stage('spans')
        self.layer(slot=0, source='moving', data='515253', expected=0)
        with self.assertRaises(Invalid) as pending:
            self.activate(plan)
        self.assertEqual(pending.exception.status, 409)
        self.assertEqual(pending.exception.details['reason'], 'target-drift')
        self.assertEqual(pending.exception.details['conflicts'],
                         [{'slot': 0, 'prepared_before': '414243', 'current': '515253'}])
        image = self.op('read-image', EDGE)
        self.assertEqual(image['generation'], 1)
        self.assertEqual([tile['data'] for tile in image['tiles']],
                         ['515253', '646566', '58595a'])
        self.reject(404, 'receipt', EDGE | {'work': 'field'}, 'no published')

    def test_foreign_overlapping_or_partial_writes_cannot_form_an_image(self):
        with self.desk.connect() as conn:
            geometry = fetch(conn, 'bend')
        tiles = (b'ABC', b'def', b'XYZ')
        with self.assertRaisesRegex(Invalid, 'whole tiles'):
            apply_instructions(geometry, tiles, [{'start': 1, 'data': '616263'}])
        with self.assertRaisesRegex(Invalid, 'overlaps'):
            apply_instructions(geometry, tiles, [{'start': 0, 'data': '616263646566'},
                                                 {'start': 3, 'data': '78797a'}])
        with self.assertRaisesRegex(Invalid, 'exceeds'):
            apply_instructions(geometry, tiles, [{'start': 6, 'data': '616263646566'}])

    def test_preview_reports_real_edits_before_publishing(self):
        plan = self.stage('stripe')
        query = EDGE | {'work': 'field', 'proof': plan['proof']}
        preview = self.op('preview', query)
        self.assertEqual(preview['changes'], [0, 2])
        self.assertEqual(preview['writes'], plan['instructions'])
        self.assertEqual(self.op('read-image', EDGE)['generation'], 0)
        audit = self.op('inspect-target', EDGE | {'work': 'field', 'slot': 0})
        self.assertEqual((audit['expected'], audit['actual']), ('616263', '414243'))

    def test_receipt_keeps_written_ranges_after_target_has_changed(self):
        plan = self.stage()
        released = self.activate(plan)
        self.layer(slot=0, expected=1)
        summary = self.op('render-receipt', EDGE | {'work': 'field'})
        self.assertEqual(summary['active_digest'], released['version']['digest'])
        self.assertEqual(summary['changed_slots'], [0, 2])
        comparison = self.op('compare-receipt', EDGE | {'work': 'field'})
        self.assertEqual(comparison['installed_generation'], 1)
        self.assertEqual(comparison['generation'], 2)
        self.assertEqual([row['matches_approved'] for row in comparison['rows']], [False, True])

    def test_failure_recording_receipt_rolls_back_material_and_generation(self):
        plan = self.stage()
        with self.desk.connect(write=True) as conn:
            conn.execute("CREATE TRIGGER slipped BEFORE INSERT ON receipt BEGIN SELECT RAISE(ABORT,'offline'); END")
        with self.assertRaisesRegex(sqlite3.IntegrityError, 'offline'):
            self.activate(plan)
        image = self.op('read-image', EDGE)
        self.assertEqual(image['generation'], 0)
        self.assertEqual([tile['data'] for tile in image['tiles']], ['414243', '646566', '58595a'])
        with self.desk.connect(write=True) as conn:
            conn.execute('DROP TRIGGER slipped')
        released = self.activate(plan)
        self.assertEqual(released['version']['generation'], 1)

    def test_replayed_receipt_rejects_a_different_proof(self):
        plan = self.stage()
        first = self.activate(plan)
        self.reject(409, 'activate', EDGE | {'work': 'field', 'proof': '9' * 64}, 'another proof')
        comparison = self.op('compare-publication', EDGE | {'work': 'field'})
        self.assertEqual(comparison['installed_digest'], first['version']['digest'])
        self.assertTrue(comparison['same_content'])
