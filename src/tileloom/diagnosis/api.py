"""Read approved reference material and compare sealed edge observations."""

from ..captures.api import observations, require_sealed
from ..captures.models import per_slot
from ..contracts import check, hexbytes
from ..strips.api import fetch
from .interaction import build_rows, summarize
from .models import simple_difference


def mark(db, request):
    geometry = fetch(db, request.strip)
    require_sealed(db, request.strip, request.run)
    slot = geometry.slot(request.slot)
    replacement = hexbytes(request.replacement, 'replacement', geometry.tile_bytes)
    existing = db.execute('SELECT replacement,note FROM marks WHERE strip=? AND run=? AND slot=?',
                          (request.strip, request.run, slot)).fetchone()
    if existing is not None:
        check(existing['replacement'] == replacement and existing['note'] == request.note,
              'review reference is immutable', 409)
        return False
    db.execute('INSERT INTO marks VALUES (?,?,?,?,?)', (request.strip, request.run, slot, replacement, request.note))
    return True


def marks(db, strip, run):
    query = 'SELECT slot,replacement,note FROM marks WHERE strip=? AND run=? ORDER BY slot'
    return {row['slot']: {'replacement': row['replacement'].hex(), 'note': row['note']}
            for row in db.execute(query, (strip, run))}


def contrast(db, strip, run, control, trial, slot_filter=None):
    config = fetch(db, strip)
    state = require_sealed(db, strip, run)
    if slot_filter is None:
        slots = range(config.tile_count)
    else:
        slots = (config.slot(slot_filter),)
    rows = observations(db, strip, run, slot_filter)
    samples = per_slot(rows)
    references = marks(db, strip, run)
    report = []
    for slot in slots:
        profile = samples.get(slot, {})
        candidate = references.get(slot)
        report.append({
            'slot': slot,
            'observed_masks': sorted(profile),
            'comparison': simple_difference(profile, control, trial),
            'manual_reference': candidate,
        })
    return state['receipt'], report


def interaction_contrast(db, strip, run, threshold, slot_filter=None):
    """Build the three-switch B*C interaction report from one sealed capture."""
    config = fetch(db, strip)
    state = require_sealed(db, strip, run)
    if slot_filter is None:
        slots = list(range(config.tile_count))
    else:
        slots = [config.slot(slot_filter)]
    rows = observations(db, strip, run, slot_filter)
    samples = per_slot(rows)
    references = marks(db, strip, run)
    report = build_rows(slots, samples, references, threshold)
    return state['receipt'], report, summarize(report)


def cross_run(db, strip, before, after):
    one = require_sealed(db, strip, before)
    two = require_sealed(db, strip, after)
    first = per_slot(observations(db, strip, before))
    second = per_slot(observations(db, strip, after))
    rows = []
    for slot in sorted(first.keys() | second.keys()):
        left, right = first.get(slot, {}), second.get(slot, {})
        differences = {flags: right[flags] - left[flags] for flags in sorted(left.keys() & right.keys())}
        rows.append({'slot': slot, 'deltas': differences, 'missing_first': sorted(right.keys() - left.keys()),
                     'missing_second': sorted(left.keys() - right.keys())})
    return {'before_seal': one['receipt'], 'after_seal': two['receipt'], 'rows': rows}
