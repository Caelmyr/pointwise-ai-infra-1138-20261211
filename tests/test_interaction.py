"""Tests for the three-switch A/B/C interaction diagnosis and threshold repair."""

import json
import os
import subprocess
import sys
import unittest
from pathlib import Path
from threading import Thread
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from support import CASE, DeskCase, EDGE
from tileloom.contracts import Invalid
from tileloom.dispatch import apply
from tileloom.httpd import RendererServer
from tileloom.storage import CacheDesk

SRC = str(Path(__file__).resolve().parents[1] / 'src')
MASKS = [f'{index:03b}' for index in range(8)]

#: Three cells, eight mask readings in 000..111 order.
CANONICAL = [
    [20, 22, 27, 33, 23, 17, 41, 44],
    [21, 23, 28, 34, 24, 18, 42, 40],
    [22, 24, 29, 35, 25, 19, 43, 37],
]
REFERENCES = {0: '616263', 1: '6d6964', 2: '78797a'}  # abc / mid / xyz


class TestThreeSwitchInteraction(DeskCase):
    def seed_canonical(self, refs=(0, 1, 2), run='evening'):
        self.open_run(run=run)
        for slot, scores in enumerate(CANONICAL):
            rows = [(slot, MASKS[index], score) for index, score in enumerate(scores)]
            self.captures(rows, batch=f'batch-slot-{slot}', run=run)
        self.op('seal-run', CASE | {'run': run})
        for slot in refs:
            self.op('mark-reference', CASE | {'run': run, 'slot': slot,
                                               'replacement': REFERENCES[slot],
                                               'note': f'reviewed reference {slot}'})

    def interaction(self, threshold=3, run='evening', action='interaction'):
        return self.op(action, {'strip': 'bend', 'run': run, 'threshold': threshold})

    def test_canonical_contrast_values_select_outer_cells(self):
        self.seed_canonical()
        report = self.interaction(3)
        rows = {row['slot']: row for row in report['rows']}
        self.assertEqual([rows[s]['interaction']['delta'] for s in range(3)], [5, 0, -4])
        self.assertEqual([rows[0]['interaction']['a_off'], rows[0]['interaction']['a_on']], [4, 9])
        self.assertEqual([rows[1]['interaction']['a_off'], rows[1]['interaction']['a_on']], [4, 4])
        self.assertEqual([rows[2]['interaction']['a_off'], rows[2]['interaction']['a_on']], [4, 0])
        self.assertEqual(report['selected_slots'], [0, 2])
        self.assertEqual(report['zero_delta_slots'], [1])
        self.assertEqual(report['missing_slots'], [])
        self.assertEqual(report['repair_slots'], [0, 2])
        self.assertEqual(report['blocked_slots'], [])
        self.assertTrue(report['repairable'])
        # The complete zero is a computed zero, not missing evidence.
        middle = rows[1]
        self.assertTrue(middle['evidence_complete'])
        self.assertEqual(middle['missing_masks'], [])
        self.assertEqual(middle['abs_delta'], 0)
        self.assertFalse(middle['selected'])
        self.assertEqual(middle['decision'], 'below_threshold')
        # Threshold is inclusive on absolute value: |-4| reaches 4.
        self.assertEqual(self.interaction(4)['selected_slots'], [0, 2])
        self.assertEqual(self.interaction(5)['selected_slots'], [0])

    def test_missing_evidence_is_marked_and_never_auto_selected(self):
        self.op('register-strip', {
            'strip': 'bend', 'station': 'valley', 'tile_bytes': 3,
            'tiles': ['414243', '646566', '58595a']})
        self.op('start-run', {'strip': 'bend', 'run': 'partial', 'sensor': 'cam'})
        rows = [(0, MASKS[i], score) for i, score in enumerate(CANONICAL[0])]
        rows += [(1, '000', 0), (1, '001', 100), (1, '010', -100)]
        self.captures(rows, batch='partial-block', run='partial')
        self.op('seal-run', {'strip': 'bend', 'run': 'partial'})
        report = self.interaction(1, run='partial')
        by_slot = {row['slot']: row for row in report['rows']}
        self.assertEqual(report['selected_slots'], [0])
        self.assertTrue(by_slot[0]['selected'])
        incomplete = by_slot[1]
        self.assertFalse(incomplete['evidence_complete'])
        self.assertIsNone(incomplete['interaction']['delta'])
        self.assertIsNone(incomplete['abs_delta'])
        self.assertFalse(incomplete['selected'])
        self.assertEqual(incomplete['decision'], 'missing_evidence')
        self.assertIn('011', incomplete['missing_masks'])
        self.assertIn('111', incomplete['missing_masks'])
        # Slot 2 has no readings at all, so it is incomplete as well.
        self.assertEqual(report['missing_slots'], [1, 2])
        self.assertFalse(by_slot[2]['selected'])
        # Only the complete, referenced coordinate can become a ticket.
        self.op('mark-reference', {'strip': 'bend', 'run': 'partial', 'slot': 0,
                                   'replacement': '616263', 'note': 'only cell 0 reviewed'})
        plan = self.op('prepare-interaction',
                       {'strip': 'bend', 'run': 'partial', 'work': 'partial-fix',
                        'layout': 'spans', 'threshold': 1})
        self.assertEqual([target['slot'] for target in plan['targets']], [0])

    def test_threshold_prepare_installs_only_selected_reviewed_cells(self):
        self.seed_canonical()
        plan = self.op('prepare-interaction', CASE | {
            'work': 'auto-fix', 'layout': 'spans', 'threshold': 3})
        self.assertEqual([item['slot'] for item in plan['targets']], [0, 2])
        self.assertEqual([item['before'] for item in plan['targets']], ['414243', '58595a'])
        self.assertEqual([item['after'] for item in plan['targets']], ['616263', '78797a'])
        self.assertEqual(plan['instructions'],
                         [{'start': 0, 'data': '616263'}, {'start': 6, 'data': '78797a'}])
        self.assertEqual((plan['commands'], plan['payload_bytes']), (2, 6))
        self.assertRegex(plan['proof'], r'^[0-9a-f]{64}$')
        self.assertEqual(plan['diagnosis']['deltas'], {'0': 5, '2': -4})
        released = self.activate(plan)
        self.assertEqual(released['version']['generation'], 1)
        self.assertEqual(released['version']['slots'], [0, 2])
        self.assertEqual(released['writes'], {'commands': 2, 'payload_bytes': 6})
        self.assertEqual(released['merge']['mode'], 'exact')
        image = self.op('read-image', EDGE)
        self.assertEqual(image['generation'], 1)
        self.assertEqual([tile['data'] for tile in image['tiles']],
                         ['616263', '646566', '78797a'])
        self.assertEqual(image['digest'], released['version']['digest'])

    def test_threshold_prepare_reports_empty_and_missing_reference_without_staging(self):
        self.seed_canonical(refs=())
        with self.assertRaises(Invalid) as caught:
            self.op('prepare-interaction', CASE | {
                'work': 'empty', 'layout': 'spans', 'threshold': 100})
        self.assertEqual(caught.exception.status, 409)
        self.assertEqual(caught.exception.details['reason'], 'no-selected')
        self.assertEqual(self.op('list-work', EDGE)['work'], [])

        with self.assertRaises(Invalid) as caught:
            self.op('prepare-interaction', CASE | {
                'work': 'blocked', 'layout': 'spans', 'threshold': 3})
        self.assertEqual(caught.exception.status, 409)
        self.assertEqual(caught.exception.details['reason'], 'missing-reference')
        self.assertEqual(caught.exception.details['blocked_slots'], [0, 2])
        self.assertEqual(self.op('list-work', EDGE)['work'], [])

        self.op('mark-reference', CASE | {'slot': 0, 'replacement': '616263', 'note': 'only 0'})
        with self.assertRaises(Invalid) as caught:
            self.op('prepare-interaction', CASE | {
                'work': 'blocked2', 'layout': 'spans', 'threshold': 3})
        self.assertEqual(caught.exception.details['blocked_slots'], [2])
        self.assertEqual(self.op('list-work', EDGE)['work'], [])

        self.op('mark-reference', CASE | {'slot': 2, 'replacement': '78797a', 'note': 'then 2'})
        plan = self.op('prepare-interaction', CASE | {
            'work': 'ready', 'layout': 'spans', 'threshold': 3})
        self.assertEqual([t['slot'] for t in plan['targets']], [0, 2])
        # The generic prepare entry also accepts the threshold-driven form.
        via_generic = self.op('prepare', CASE | {
            'work': 'generic-threshold', 'layout': 'stripe', 'threshold': 3})
        self.assertEqual([t['slot'] for t in via_generic['targets']], [0, 2])

    def test_rebased_ticket_survives_independent_layer_on_unselected_cell(self):
        self.seed_canonical()
        plan = self.op('prepare-interaction', CASE | {
            'work': 'rebased', 'layout': 'stripe', 'threshold': 3})
        original_proof = plan['proof']
        self.persist()

        layer_desk = CacheDesk(self.path)
        published = apply(layer_desk, 'publish-layer', EDGE | {
            'source': 'map-layer', 'expect_generation': 0,
            'tiles': [{'slot': 1, 'data': '4e4557'}]})
        self.assertEqual((published['generation'], published['slots']), (1, [1]))

        # Reopen the receiver in a fresh desk/process boundary and activate
        # with the same credential prepared before the layer publication.
        receiver_desk = CacheDesk(self.path)
        released = apply(receiver_desk, 'activate', EDGE | {
            'work': 'rebased', 'proof': original_proof})
        self.assertFalse(released['replayed'])
        self.assertEqual(released['merge']['mode'], 'rebase')
        self.assertEqual(released['merge']['preserved_neighbor_slots'], [1])
        self.assertEqual((released['staged_generation'], released['before_generation']), (0, 1))
        self.assertEqual((released['version']['generation'], released['version']['slots']), (2, [0, 2]))
        self.assertEqual(released['writes'], {'commands': 1, 'payload_bytes': 9})
        self.assertEqual(released['executed_writes'],
                         [{'start': 0, 'data': '6162634e455778797a'}])

        image = apply(receiver_desk, 'read-image', EDGE)
        self.assertEqual((image['generation'], image['digest']),
                         (2, released['version']['digest']))
        self.assertEqual([tile['data'] for tile in image['tiles']],
                         ['616263', '4e4557', '78797a'])
        receipt = apply(receiver_desk, 'receipt', EDGE | {'work': 'rebased'})
        self.assertEqual(receipt['version']['digest'], image['digest'])
        comparison = apply(receiver_desk, 'compare-publication', EDGE | {'work': 'rebased'})
        self.assertTrue(comparison['same_content'])
        self.assertEqual(comparison['current_generation'], 2)
        check = apply(receiver_desk, 'check-work', EDGE | {'work': 'rebased'})
        self.assertEqual(check['state'], 'published')
        self.assertTrue(check['active'])

        # A second activation in yet another reopened process is a replay.
        again = apply(CacheDesk(self.path), 'activate', EDGE | {
            'work': 'rebased', 'proof': original_proof})
        self.assertTrue(again['replayed'])
        self.assertEqual(again['version']['digest'], released['version']['digest'])

    def test_drifted_selected_coordinate_conflicts_through_threshold_ticket(self):
        self.seed_canonical()
        plan = self.op('prepare-interaction', CASE | {
            'work': 'drift', 'layout': 'spans', 'threshold': 3})
        self.op('publish-layer', EDGE | {'source': 'moving-layer', 'expect_generation': 0,
                                           'tiles': [{'slot': 2, 'data': '515253'}]})
        with self.assertRaises(Invalid) as caught:
            self.activate(plan)
        self.assertEqual(caught.exception.status, 409)
        self.assertEqual(caught.exception.details['reason'], 'target-drift')
        self.assertEqual(caught.exception.details['conflicts'],
                         [{'slot': 2, 'prepared_before': '58595a', 'current': '515253'}])
        image = self.op('read-image', EDGE)
        self.assertEqual(image['generation'], 1)
        self.assertEqual([tile['data'] for tile in image['tiles']],
                         ['414243', '646566', '515253'])
        self.reject(404, 'receipt', EDGE | {'work': 'drift'}, 'no published')

    def test_cli_and_http_expose_interaction_diagnosis(self):
        self.seed_canonical()
        self.persist()
        env = os.environ | {'PYTHONDONTWRITEBYTECODE': '1',
                            'PYTHONPATH': SRC + os.pathsep + os.environ.get('PYTHONPATH', '')}
        packet = json.dumps({'strip': 'bend', 'run': 'evening', 'threshold': 3})
        cli = subprocess.run([sys.executable, '-m', 'tileloom', '--db', str(self.path),
                              'interaction', '--json', packet],
                             capture_output=True, text=True, env=env, timeout=8)
        self.assertEqual(cli.returncode, 0, cli.stderr)
        cli_report = json.loads(cli.stdout)
        self.assertEqual(cli_report['selected_slots'], [0, 2])

        bad = subprocess.run([sys.executable, '-m', 'tileloom', '--db', str(self.path),
                              'interaction', '--json', json.dumps(CASE | {'threshold': 0})],
                             capture_output=True, text=True, env=env, timeout=8)
        self.assertEqual(bad.returncode, 1)
        self.assertEqual(json.loads(bad.stderr)['status'], 400)

        with RendererServer(('127.0.0.1', 0), self.desk) as server:
            thread = Thread(target=server.serve_forever, kwargs={'poll_interval': 0.01})
            thread.start()
            try:
                base = f'http://127.0.0.1:{server.server_port}'
                with urlopen(base + '/routes', timeout=2) as reply:
                    routes = {row['action'] for row in json.load(reply)['routes']}
                self.assertIn('interaction', routes)
                self.assertIn('prepare-interaction', routes)
                request = Request(base + '/v1/interaction', data=packet.encode(),
                                  headers={'Content-Type': 'application/json'})
                with urlopen(request, timeout=2) as reply:
                    http_report = json.load(reply)
                self.assertEqual(http_report['selected_slots'], [0, 2])
                image_request = Request(base + '/v1/read-image',
                                       data=json.dumps(EDGE).encode(),
                                       headers={'Content-Type': 'application/json'})
                with urlopen(image_request, timeout=2) as reply:
                    image = json.load(reply)
                self.assertEqual([tile['data'] for tile in image['tiles']],
                                 ['414243', '646566', '58595a'])
                # Structured guard errors travel over HTTP too.
                blocked = Request(base + '/v1/prepare-interaction',
                                  data=json.dumps({'strip': 'bend', 'run': 'evening',
                                                   'work': 'http-empty', 'layout': 'spans',
                                                   'threshold': 100}).encode(),
                                  headers={'Content-Type': 'application/json'})
                with self.assertRaises(HTTPError) as failure:
                    urlopen(blocked, timeout=2)
                self.assertEqual(failure.exception.code, 409)
                error_body = json.load(failure.exception)
                self.assertEqual(error_body['details']['reason'], 'no-selected')
            finally:
                server.shutdown()
                thread.join(timeout=2)
                self.assertFalse(thread.is_alive())


if __name__ == '__main__':
    unittest.main()
