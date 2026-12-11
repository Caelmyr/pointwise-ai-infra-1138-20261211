import sys
from pathlib import Path

# Allow `python -m unittest discover -s tests` from the project root even when
# PYTHONPATH=src has not been exported; the package lives under src/.
SRC_DIR = Path(__file__).resolve().parents[1] / 'src'
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

import sqlite3
import unittest
from contextlib import contextmanager
from tempfile import TemporaryDirectory

from tileloom.contracts import Invalid
from tileloom.dispatch import apply
from tileloom.storage import CacheDesk, SCHEMA


REG = {'strip': 'bend', 'station': 'valley', 'tile_bytes': 3, 'tiles': ['414243', '646566', '58595a']}
CASE = {'strip': 'bend', 'run': 'evening'}
EDGE = {'strip': 'bend'}


class MemoryDesk:
    def __init__(self):
        self.db = sqlite3.connect(':memory:', isolation_level=None)
        self.db.row_factory = sqlite3.Row
        self.db.executescript(SCHEMA)
        self.db.execute('PRAGMA foreign_keys=ON')

    @contextmanager
    def connect(self, write=False):
        self.db.execute('BEGIN IMMEDIATE' if write else 'BEGIN')
        try:
            yield self.db
        except BaseException:
            self.db.rollback()
            raise
        else:
            self.db.commit()


class DeskCase(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name) / 'cache.sqlite3'
        self.desk = self.memory()

    def memory(self):
        desk = MemoryDesk()
        self.addCleanup(desk.db.close)
        return desk

    def persist(self):
        with sqlite3.connect(self.path) as connection:
            self.desk.db.backup(connection)
        self.desk = CacheDesk(self.path)

    def op(self, action, packet):
        return apply(self.desk, action, packet)

    def reject(self, code, action, packet, text):
        with self.assertRaises(Invalid) as pending:
            self.op(action, packet)
        self.assertEqual(pending.exception.status, code)
        self.assertIn(text, str(pending.exception))

    def open_run(self, run='evening'):
        self.op('register-strip', REG)
        self.op('start-run', {'strip': 'bend', 'run': run, 'sensor': 'signed-cam'})

    def captures(self, rows, batch='block', run='evening'):
        return self.op('record-capture', {'strip': 'bend', 'run': run, 'batch': batch, 'rows': [
            {'slot': slot, 'flags': flags, 'score': score} for slot, flags, score in rows]})

    def reviewed(self):
        self.open_run()
        self.captures([(0, '000', -5), (0, '111', 2), (1, '000', 0), (2, '111', -4)])
        self.op('seal-run', CASE)
        for slot, data in [(0, '616263'), (2, '78797a')]:
            self.op('mark-reference', CASE | {'slot': slot, 'replacement': data, 'note': 'bench review'})

    def stage(self, layout='spans', slots=None, work='field'):
        return self.op('prepare', CASE | {'work': work, 'layout': layout, 'slots': slots or [0, 2]})

    def activate(self, plan):
        return self.op('activate', EDGE | {'work': plan['work'], 'proof': plan['proof']})

    def layer(self, slot=1, source='fresh', data='4e4557', expected=0):
        return self.op('publish-layer', EDGE | {'source': source, 'expect_generation': expected,
                                                'tiles': [{'slot': slot, 'data': data}]})
