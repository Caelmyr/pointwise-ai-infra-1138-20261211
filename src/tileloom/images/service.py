"""Renderer-facing image and layer publisher operations."""

from ..contracts import check, hexbytes, name, obj
from ..strips.models import read_window
from .api import announced, current, retry_version, version_by_source, write_revision
from .models import Publication, fingerprint_window, render_digest


def read_image(db, packet):
    obj(packet, ('strip',), ('start', 'limit'))
    strip = name(packet['strip'], 'strip')
    geometry, generation, tiles = current(db, strip)
    window = read_window(geometry, packet.get('start', 0), packet.get('limit', geometry.tile_count))
    return {'strip': strip, 'generation': generation, 'digest': render_digest(tiles), 'window': window,
            'tiles': [{'slot': slot, 'data': tiles[slot].hex()} for slot in range(window['start'], window['stop'])]}


def publish_layer(db, packet):
    work = Publication.parse(packet)
    geometry, generation, tiles = current(db, work.strip)
    replacements = work.replacements(geometry)
    fingerprint = work.fingerprint(replacements)
    prior = version_by_source(db, work.strip, 'layer', work.source)
    if prior is not None:
        return retry_version(prior, fingerprint)
    check(generation == work.generation, 'renderer generation advanced before publisher write', 409)
    result = write_revision(db, work.strip, generation, tiles, replacements, 'layer', work.source, fingerprint)
    return {'strip': work.strip, 'replayed': False, **result}


def sample_bytes(db, packet):
    obj(packet, ('strip', 'start', 'stop'))
    strip = name(packet['strip'], 'strip')
    geometry, generation, tiles = current(db, strip)
    start, stop = geometry.byte_window(packet['start'], packet['stop'])
    data = b''.join(tiles)[start:stop]
    return {'strip': strip, 'generation': generation, 'start': start, 'stop': stop, 'data': data.hex()}


def verify_image(db, packet):
    obj(packet, ('strip',))
    strip = name(packet['strip'], 'strip')
    geometry, generation, tiles = current(db, strip)
    result = announced(db, strip, generation, tiles)
    return result | {'tile_count': geometry.tile_count, 'tile_bytes': geometry.tile_bytes,
                     'checked_bytes': geometry.length}


def read_slots(db, packet):
    obj(packet, ('strip', 'slots'))
    strip = name(packet['strip'], 'strip')
    geometry, generation, tiles = current(db, strip)
    slots = packet['slots']
    check(isinstance(slots, list) and 1 <= len(slots) <= geometry.tile_count, 'invalid slot list')
    positions = [geometry.slot(slot) for slot in slots]
    check(len(set(positions)) == len(positions), 'duplicate image slot')
    return {'strip': strip, 'generation': generation,
            'tiles': [{'slot': slot, 'data': tiles[slot].hex()} for slot in positions]}


def tile_digests(db, packet):
    obj(packet, ('strip',), ('start', 'limit'))
    strip = name(packet['strip'], 'strip')
    geometry, generation, tiles = current(db, strip)
    window = read_window(geometry, packet.get('start', 0), packet.get('limit', geometry.tile_count))
    return {'strip': strip, 'generation': generation, 'window': window,
            'hashes': fingerprint_window(geometry, tiles, window['start'], window['stop'])}


def match_material(db, packet):
    obj(packet, ('strip', 'slot', 'data'))
    strip = name(packet['strip'], 'strip')
    geometry, generation, tiles = current(db, strip)
    slot = geometry.slot(packet['slot'])
    expected = hexbytes(packet['data'], 'data', geometry.tile_bytes)
    result = fingerprint_window(geometry, tiles, slot, slot + 1)[0]
    return {'strip': strip, 'generation': generation, **result, 'matches': tiles[slot] == expected}
