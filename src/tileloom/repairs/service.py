"""Manual field repairs and read-only comparison of packet forms."""

from ..captures.api import require_sealed
from ..contracts import Invalid, check, integer, name, obj
from ..diagnosis.api import interaction_contrast, marks
from ..images.api import current
from ..strips.api import fetch
from .api import assemble, bind_request, decode, load, lookup, normalized_slots, stage, staged_page
from .models import LAYOUTS, Limits, Request, ThresholdRequest, instructions, measurements, occupied_intervals


def select(db, request, geometry):
    return normalized_slots(geometry, request.slots)


def material(db, strip, run, slots):
    references = marks(db, strip, run)
    check(all(slot in references for slot in slots), 'repair needs an approved reference for every requested slot', 409)
    return {slot: bytes.fromhex(references[slot]['replacement']) for slot in slots}


def stage_plan(db, request, slots):
    """Validate scope/material and persist an immutable work packet.

    Returns ``(plan, replayed)``.  A repeated request for the same work name
    and the same bound scope returns the stored packet instead of rebuilding
    it, so the original proof keeps bridging preparation and activation.
    """
    geometry, generation, tiles = current(db, request.strip)
    state = require_sealed(db, request.strip, request.run)
    ordered = normalized_slots(geometry, slots)
    request_digest = bind_request(request, ordered)
    exists = lookup(db, request.strip, request.work)
    if exists is not None:
        check(exists['fingerprint'] == request_digest, 'work name already bound to different scope', 409)
        return decode(exists, request.strip, request.work), True
    replacements = material(db, request.strip, request.run, ordered)
    plan = assemble(request, geometry, generation, tiles, replacements, state['receipt'])
    stage(db, request, request_digest, plan)
    return plan, False


def prepare(db, packet):
    # The diagnosis-driven entry accepts threshold instead of explicit slots.
    if 'threshold' in packet and 'slots' not in packet:
        return prepare_interaction(db, packet)
    request = Request.parse(packet)
    plan, replayed = stage_plan(db, request, request.slots)
    return plan | {'replayed': replayed}


def prepare_interaction(db, packet):
    request = ThresholdRequest.parse(packet)
    seal, rows, summary = interaction_contrast(
        db, request.strip, request.run, request.threshold)
    selected = summary['selected_slots']
    blocked = summary['blocked_slots']
    if not selected:
        raise Invalid(
            f'no coordinate reaches interaction threshold {request.threshold}; '
            f'complete={len(summary["complete_slots"])} missing={summary["missing_slots"]}',
            409, details={'reason': 'no-selected', 'seal': seal, **summary})
    if blocked:
        raise Invalid(
            'selected coordinate has no reviewed reference in this sealed run: '
            + ', '.join(map(str, blocked)),
            409, details={'reason': 'missing-reference', 'seal': seal, **summary})
    plan, replayed = stage_plan(db, request, selected)
    diagnosis = {
        'threshold': request.threshold,
        'method': 'three-switch-bc-interaction',
        'deltas': {str(row['slot']): row['interaction']['delta']
                   for row in rows if row['slot'] in selected},
        'selected_slots': selected,
        'zero_delta_slots': summary['zero_delta_slots'],
        'missing_slots': summary['missing_slots'],
    }
    return plan | {'replayed': replayed, 'diagnosis': diagnosis}


def inspect_plan(db, packet):
    obj(packet, ('strip', 'work'))
    strip, work = (name(packet[key], key) for key in ('strip', 'work'))
    return load(db, strip, work)


def estimate(db, packet):
    obj(packet, ('strip', 'run', 'slots'), ('limits',))
    strip, run = (name(packet[key], key) for key in ('strip', 'run'))
    geometry, generation, tiles = current(db, strip)
    check(isinstance(packet['slots'], list), 'slots must be a list')
    slots = normalized_slots(geometry, packet['slots'])
    require_sealed(db, strip, run)
    replacements = material(db, strip, run, slots)
    limits = Limits.parse(packet['limits']) if 'limits' in packet else None
    models = {}
    for layout in LAYOUTS:
        writes = instructions(layout, geometry, tiles, replacements)
        summary = measurements(writes)
        if limits is not None:
            summary.update(limits.compare(summary))
        models[layout] = summary
    return {'strip': strip, 'generation': generation, 'slots': slots, 'estimates': models}


def inspect_ranges(db, packet):
    plan = inspect_plan(db, packet)
    return {'strip': plan['strip'], 'work': plan['work'], 'proof': plan['proof'],
            'generation': plan['base_generation'], 'layout': plan['layout'],
            'ranges': occupied_intervals(plan['instructions']), 'extent': plan['extent']}


def list_work(db, packet):
    obj(packet, ('strip',), ('after', 'limit'))
    strip = name(packet['strip'], 'strip')
    fetch(db, strip)
    after = name(packet['after'], 'after') if 'after' in packet else ''
    limit = integer(packet.get('limit', 20), 'limit', 1, 100)
    jobs, cursor = staged_page(db, strip, after, limit)
    return {'strip': strip, 'work': jobs, 'next_after': cursor}
