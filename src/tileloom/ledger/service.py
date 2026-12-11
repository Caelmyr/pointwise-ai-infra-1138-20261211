"""Operator audit views for persistent work and render activity."""

from ..contracts import check, integer, name, obj
from ..images.api import current, version_window
from ..receiver.api import list_receipts
from ..strips.api import fetch
from .api import activity, audit_version, current_proofs, verify_work
from .models import activity_summary, page, publication_request, timeline_request, work_request


def timeline(db, packet):
    strip, after, limit = timeline_request(packet)
    fetch(db, strip)
    return {'strip': strip, **page(version_window(db, strip, after, limit + 1), limit, 'generation')}


def check_work(db, packet):
    strip, work = work_request(packet)
    return verify_work(db, strip, work)


def publications(db, packet):
    strip, after, limit = publication_request(packet)
    fetch(db, strip)
    return {'strip': strip, **page(list_receipts(db, strip, after, limit + 1), limit, 'work')}


def slot_history(db, packet):
    obj(packet, ('strip', 'slot'), ('after', 'until'))
    strip = name(packet['strip'], 'strip')
    geometry, generation, _ = current(db, strip)
    slot = geometry.slot(packet['slot'])
    after = integer(packet.get('after', -1), 'after', -1, generation)
    until = integer(packet.get('until', generation), 'until', 0, generation)
    check(until >= after, 'until precedes after')
    changes = [{key: row[key] for key in ('generation', 'action', 'source')} for row in activity(db, strip, after, until)
               if slot in row['slots']]
    return {'strip': strip, 'slot': slot, 'after': after, 'until': until, 'changes': changes}


def inspect_version(db, packet):
    obj(packet, ('strip', 'generation'))
    strip = name(packet['strip'], 'strip')
    fetch(db, strip)
    generation = integer(packet['generation'], 'generation', 0, 2**53 - 1)
    return audit_version(db, strip, generation)


def verify_timeline(db, packet):
    strip, after, limit = timeline_request(packet)
    _, generation, _ = current(db, strip)
    check(after <= generation, 'timeline cursor is beyond the current generation')
    rows = version_window(db, strip, after, limit + 1)
    visible = rows[:limit]
    expected = list(range(after + 1, min(generation, after + limit) + 1))
    actual = [record['generation'] for record in visible]
    defects = [{'generation': row['generation'], 'reason': 'unbound receipt'} for row in visible
               if row['action'] == 'repair' and not verify_work(db, strip, row['source'])['proof_valid']]
    return {'strip': strip, 'head': generation, 'expected': expected, 'seen': actual,
            'contiguous': expected == actual, 'defects': defects, 'next_after': page(rows, limit, 'generation')['next_after']}


def version_totals(db, packet):
    obj(packet, ('strip',), ('after', 'until'))
    strip = name(packet['strip'], 'strip')
    _, head, _ = current(db, strip)
    after = integer(packet.get('after', -1), 'after', -1, head)
    until = integer(packet.get('until', head), 'until', max(after, 0), head)
    records = activity(db, strip, after, until)
    return {'strip': strip, 'after': after, 'until': until, 'versions': len(records), **activity_summary(records)}


def inspect_head(db, packet):
    obj(packet, ('strip',))
    return current_proofs(db, name(packet['strip'], 'strip'))
