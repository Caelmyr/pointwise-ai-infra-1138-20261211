"""Prepare work packets without changing the active image."""

import json

from ..contracts import check, checksum, encode
from .models import fingerprint, instructions, measurements


def stage(db, request, request_digest, plan):
    db.execute('INSERT INTO staging VALUES (?,?,?,?)',
               (request.strip, request.work, request_digest, encode(plan)))


def lookup(db, strip, work):
    return db.execute('SELECT fingerprint,packet FROM staging WHERE strip=? AND work=?', (strip, work)).fetchone()


def load(db, strip, work):
    row = lookup(db, strip, work)
    check(row is not None, 'unknown work packet', 404)
    return decode(row, strip, work)


def decode(row, strip, work):
    plan = json.loads(row['packet'])
    check(plan['strip'] == strip and plan['work'] == work, 'stored packet identity changed', 500)
    check(plan['proof'] == fingerprint(plan), 'stored packet digest changed', 500)
    counts = measurements(plan['instructions'])
    check(counts['commands'] > 0 and counts['payload_bytes'] > 0, 'stored packet has no material', 500)
    check(all(plan[key] == value for key, value in counts.items()), 'stored packet accounting differs', 500)
    return plan


def normalized_slots(geometry, slots):
    ordered = sorted(geometry.slot(item) for item in slots)
    check(len(set(ordered)) == len(ordered), 'duplicate repair slot')
    check(ordered, 'repair packet has no approved target')
    return ordered


def bind_request(request, slots):
    return checksum({'run': request.run, 'layout': request.layout, 'slots': slots})


def assemble(request, geometry, generation, current, replacements, seal):
    targets = [{'slot': slot, 'before': current[slot].hex(), 'after': data.hex()}
               for slot, data in replacements.items()]
    writes = instructions(request.layout, geometry, current, replacements)
    plan = {'strip': request.strip, 'run': request.run, 'work': request.work, 'layout': request.layout,
            'seal': seal, 'base_generation': generation, 'tile_bytes': geometry.tile_bytes,
            'extent': geometry.length, 'targets': targets, 'instructions': writes, **measurements(writes)}
    return plan | {'proof': fingerprint(plan)}


def staged_page(db, strip, after, limit):
    query = '''SELECT s.work,s.packet,r.report IS NOT NULL AS released FROM staging s
               LEFT JOIN receipt r ON s.strip=r.strip AND s.work=r.work
               WHERE s.strip=? AND s.work>? ORDER BY s.work LIMIT ?'''
    values = []
    for row in db.execute(query, (strip, after, limit + 1)):
        plan = decode(row, strip, row['work'])
        fields = ('work', 'run', 'layout', 'base_generation', 'proof', 'commands', 'payload_bytes')
        values.append({key: plan[key] for key in fields} | {'published': bool(row['released'])})
    return values[:limit], values[limit - 1]['work'] if len(values) > limit else None
