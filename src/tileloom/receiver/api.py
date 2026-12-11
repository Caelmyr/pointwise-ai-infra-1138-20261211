"""Bind renderer activation to a persisted receipt and a cache generation."""

import json

from ..contracts import check, encode
from ..images.api import write_revision
from ..repairs.models import measurements


def receipt(db, strip, work):
    row = db.execute('SELECT report FROM receipt WHERE strip=? AND work=?', (strip, work)).fetchone()
    if row is None:
        return None
    result = json.loads(row['report'])
    check(result['strip'] == strip and result['work'] == work, 'stored receipt identity changed', 500)
    check(result['version']['source'] == work and result['version']['action'] == 'repair',
          'stored receipt refers to a foreign publication', 500)
    check(result['version']['generation'] == result['before_generation'] + 1,
          'stored receipt version cannot follow its parent', 500)
    return result


def release(db, plan, generation, tiles, replacements, writes, merge=None):
    strip, work, proof = (plan[key] for key in ('strip', 'work', 'proof'))
    published = write_revision(db, strip, generation, tiles, replacements, 'repair', work, proof)
    result = {'strip': strip, 'work': work, 'proof': proof, 'run': plan['run'], 'seal': plan['seal'],
              'staged_generation': plan['base_generation'], 'before_generation': generation,
              'version': published, 'targets': [item['slot'] for item in plan['targets']],
              'writes': measurements(writes)}
    result['delivery'] = []
    for row in writes:
        start = row['start']
        size = len(row['data']) // 2
        stop = start + size
        result['delivery'].append({'start': start, 'stop': stop, 'bytes': size})
    # Payloads actually handed to the device.  After a rebase a whole-band
    # (stripe) command carries the current bytes of non-target neighbour slots.
    result['executed_writes'] = [{'start': row['start'], 'data': row['data']} for row in writes]
    if merge is not None:
        result['merge'] = merge
    inserted = db.execute('INSERT INTO receipt VALUES (?,?,?)', (strip, work, encode(result)))
    check(inserted.rowcount == 1, 'renderer did not record the installation', 500)
    return result


def list_receipts(db, strip, after, limit):
    query = 'SELECT report FROM receipt WHERE strip=? AND work>? ORDER BY work LIMIT ?'
    return [json.loads(row['report']) for row in db.execute(query, (strip, after, limit))]


def require_receipt(db, strip, work):
    found = receipt(db, strip, work)
    check(found is not None, 'work has no published receipt', 404)
    return found
