"""Renderer range writes use byte offsets and full tile alignment."""

from ..contracts import check, hexbytes, integer, name, obj
from ..repairs.models import LAYOUTS, fingerprint, measurements


def request(packet):
    obj(packet, ('strip', 'work', 'proof'))
    strip, work = (name(packet[key], key) for key in ('strip', 'work'))
    hexbytes(packet['proof'], 'proof', 32)
    return strip, work, packet['proof']


def apply_instructions(geometry, tiles, instructions):
    check(isinstance(instructions, list) and instructions, 'work must contain writes', 409)
    image = bytearray(b''.join(tiles))
    touched = set()
    previous = 0
    for row in instructions:
        obj(row, ('start', 'data'))
        start = integer(row['start'], 'start', 0, geometry.length - 1)
        data = hexbytes(row['data'], 'write data')
        stop = start + len(data)
        check(start >= previous and stop <= geometry.length, 'write exceeds range or overlaps another command', 409)
        covered = geometry.aligned_slots(start, stop)
        image[start:stop] = data
        touched.update(covered)
        previous = stop
    result = {}
    for slot in sorted(touched):
        left, right = geometry.edge(slot)
        result[slot] = bytes(image[left:right])
    return result


def verified(plan, proof, geometry):
    check(plan['proof'] == proof == fingerprint(plan), 'work proof mismatch', 409)
    check(plan['extent'] == geometry.length and plan['tile_bytes'] == geometry.tile_bytes,
          'work geometry mismatch', 409)
    check(plan['layout'] in LAYOUTS, 'work layout is unsupported', 409)
    counts = measurements(plan['instructions'])
    check(all(plan[key] == value for key, value in counts.items()), 'work byte accounting mismatch', 409)
    targets = plan['targets']
    check(isinstance(targets, list) and targets, 'work has no targets', 409)
    previous = -1
    for item in targets:
        obj(item, ('slot', 'before', 'after'))
        slot = geometry.slot(item['slot'])
        check(slot > previous, 'work targets must be distinct and sorted', 409)
        hexbytes(item['before'], 'before', geometry.tile_bytes)
        hexbytes(item['after'], 'after', geometry.tile_bytes)
        previous = slot


def verify_targets(plan, resulting):
    for item in plan['targets']:
        slot = item['slot']
        check(slot in resulting and resulting[slot].hex() == item['after'],
              'staged write does not deliver a reviewed replacement', 409)


def release_view(report):
    version = report['version']
    return {'strip': report['strip'], 'work': report['work'], 'active_digest': version['digest'],
            'source': version['source'], 'generation': version['generation'], 'changed_slots': version['slots'],
            'commands': report['writes']['commands'], 'payload_bytes': report['writes']['payload_bytes']}
