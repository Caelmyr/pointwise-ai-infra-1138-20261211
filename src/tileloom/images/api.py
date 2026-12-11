"""Read and replace actual fixed-width cache material in one writer transaction."""

import json

from ..contracts import check, encode
from ..strips.api import fetch
from .models import render_digest


def current(db, strip):
    geometry = fetch(db, strip)
    rows = db.execute('SELECT slot,data FROM cache WHERE strip=? ORDER BY slot', (strip,))
    ordered = []
    for index, row in enumerate(rows):
        check(row['slot'] == index, 'cache coordinate is missing', 500)
        check(len(row['data']) == geometry.tile_bytes, 'stored tile has the wrong width', 500)
        ordered.append(row['data'])
    generation = db.execute('SELECT MAX(generation) FROM versions WHERE strip=?', (strip,)).fetchone()[0]
    check(len(ordered) == geometry.tile_count and generation is not None, 'incomplete cache image', 500)
    return geometry, generation, tuple(ordered)


def version_at(db, strip, generation):
    return db.execute('SELECT * FROM versions WHERE strip=? AND generation=?', (strip, generation)).fetchone()


def display_version(row):
    return {key: row[key] for key in ('generation', 'action', 'source', 'digest')} | {
        'slots': json.loads(row['slots']),
    }


def version_by_source(db, strip, action, source):
    return db.execute('SELECT * FROM versions WHERE strip=? AND action=? AND source=?',
                      (strip, action, source)).fetchone()


def write_revision(db, strip, generation, tiles, replacements, action, source, request_digest):
    previous = version_at(db, strip, generation)
    check(previous is not None and previous['digest'] == render_digest(tiles),
          'cache does not match the version being replaced', 500)
    head = db.execute('SELECT MAX(generation) FROM versions WHERE strip=?', (strip,)).fetchone()[0]
    check(head == generation, 'attempted to publish from a noncurrent version', 409)
    content = list(tiles)
    changed = []
    for slot, replacement in sorted(replacements.items()):
        check(0 <= slot < len(content), 'write is outside the cache', 409)
        check(len(replacement) == len(content[slot]), 'replacement width changed', 409)
        if content[slot] != replacement:
            cursor = db.execute('UPDATE cache SET data=? WHERE strip=? AND slot=? AND data=?',
                                (replacement, strip, slot, content[slot]))
            check(cursor.rowcount == 1, 'image changed while publishing', 409)
            content[slot] = replacement
            changed.append(slot)
    result = {'generation': generation + 1, 'action': action, 'source': source,
              'digest': render_digest(content), 'slots': changed}
    inserted = db.execute('''INSERT INTO versions (strip,generation,action,source,digest,slots,request_digest)
                  VALUES (?,?,?,?,?,?,?)''', (strip, result['generation'], action, source, result['digest'],
                                              encode(changed), request_digest))
    check(inserted.rowcount == 1, 'image version was not registered', 500)
    return result


def version_window(db, strip, after, limit):
    query = '''SELECT * FROM versions WHERE strip=? AND generation>?
               ORDER BY generation LIMIT ?'''
    return [display_version(row) for row in db.execute(query, (strip, after, limit))]


def announced(db, strip, generation, tiles):
    row = version_at(db, strip, generation)
    check(row is not None, 'renderer head has no version record', 500)
    recorded = display_version(row)
    observed = render_digest(tiles)
    return {'strip': strip, 'head': recorded, 'checked_digest': observed,
            'verified': recorded['digest'] == observed}


def retry_version(prior, fingerprint):
    check(prior['request_digest'] == fingerprint, 'publisher source already used for different material', 409)
    original = display_version(prior)
    return {'strip': prior['strip'], 'replayed': True, **original}
