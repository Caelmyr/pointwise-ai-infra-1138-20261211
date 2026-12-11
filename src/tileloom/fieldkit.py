"""Reproducible field exercise and measurable processing work."""

import random
import statistics
import time
import tracemalloc
from pathlib import Path
from tempfile import TemporaryDirectory

from .captures.models import MASKS
from .contracts import Invalid, check
from .dispatch import apply
from .repairs.models import instructions
from .storage import CacheDesk
from .strips.models import Geometry


def seed(desk, strip='coast', run='cameras'):
    apply(desk, 'register-strip', {'strip': strip, 'station': 'north', 'tile_bytes': 3,
                                  'tiles': ['414243', '646566', '58595a']})
    capture = {'strip': strip, 'run': run}
    apply(desk, 'start-run', capture | {'sensor': 'camera-a'})
    rows = [{'slot': slot, 'flags': flags, 'score': 4 * slot + index}
            for slot in range(3) for index, flags in enumerate(MASKS)]
    apply(desk, 'record-capture', capture | {'batch': 'one', 'rows': rows})
    apply(desk, 'seal-run', capture)
    for slot, data in [(0, '616263'), (2, '78797a')]:
        apply(desk, 'mark-reference', capture | {'slot': slot, 'replacement': data, 'note': 'camera desk review'})
    return capture


def exercise():
    with TemporaryDirectory() as tmp:
        desk = CacheDesk(Path(tmp) / 'cache.sqlite3')
        capture = seed(desk)
        estimate = apply(desk, 'estimate', capture | {'slots': [0, 2]})
        prepared = apply(desk, 'prepare', capture | {'work': 'reviewed', 'slots': [0, 2], 'layout': 'spans'})
        delivery = {'strip': capture['strip'], 'work': prepared['work'], 'proof': prepared['proof']}
        published = apply(desk, 'activate', delivery)
        return {'estimate': estimate, 'published': published,
                'image': apply(desk, 'read-image', {'strip': capture['strip']})}


def replay():
    with TemporaryDirectory() as tmp:
        desk = CacheDesk(Path(tmp) / 'cache.sqlite3')
        capture = seed(desk)
        absent = {'strip': capture['strip'], 'work': 'field', 'proof': '0' * 64}
        attempts = [('activate', absent, 404),
                    ('publish-layer', {'strip': capture['strip'], 'source': 'too-early', 'expect_generation': 2,
                                       'tiles': [{'slot': 1, 'data': '4e4557'}]}, 409),
                    ('record-capture', capture | {'batch': 'after-seal',
                                                  'rows': [{'slot': 0, 'flags': '000', 'score': 3}]}, 409)]
        outcomes = []
        for action, request, expected in attempts:
            try:
                apply(desk, action, request)
            except Invalid as exc:
                check(exc.status == expected, f'unexpected response from {action}')
                outcomes.append({'action': action, 'status': exc.status, 'detail': str(exc)})
            else:
                raise RuntimeError(f'{action} accepted an invalid request')
        head = apply(desk, 'read-image', {'strip': capture['strip']})
        check(head['generation'] == 0, 'fault attempt changed the cache')
        return {'checks': outcomes, 'generation': head['generation']}


def bench(iterations):
    check(10 <= iterations <= 100_000, 'iterations must be 10..100000')
    rng = random.Random(1743)
    geometry = Geometry('bench', 'terminal', 64, 16, '')
    initial = tuple(rng.randbytes(16) for _ in range(geometry.tile_count))
    changes = {slot: rng.randbytes(16) for slot in range(0, geometry.tile_count, 5)}
    ticks = []
    byte_count = 0
    tracemalloc.start()
    wall = time.perf_counter()
    for step in range(iterations):
        started = time.perf_counter_ns()
        output = instructions('spans' if step % 2 else 'stripe', geometry, initial, changes)
        byte_count += sum(len(write['data']) // 2 for write in output)
        ticks.append((time.perf_counter_ns() - started) / 1_000_000)
    seconds = time.perf_counter() - wall
    _, peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    p95 = statistics.quantiles(ticks, n=100, method='inclusive')[94]
    return {'iterations': iterations, 'seconds': seconds, 'ops_per_second': iterations / seconds,
            'p95_ms': p95, 'peak_bytes': peak, 'payload_bytes': byte_count}
