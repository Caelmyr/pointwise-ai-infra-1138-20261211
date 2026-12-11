"""Manual field repairs and read-only comparison of packet forms."""

from ..captures.api import require_sealed
from ..contracts import check, integer, name, obj
from ..diagnosis.api import marks
from ..images.api import current
from ..strips.api import fetch
from .api import assemble, bind_request, decode, load, lookup, normalized_slots, stage, staged_page
from .models import LAYOUTS, Limits, Request, instructions, measurements, occupied_intervals


def select(db, request, geometry):
    return normalized_slots(geometry, request.slots)


def material(db, strip, run, slots):
    references = marks(db, strip, run)
    check(all(slot in references for slot in slots), 'repair needs an approved reference for every requested slot', 409)
    return {slot: bytes.fromhex(references[slot]['replacement']) for slot in slots}


def prepare(db, packet):
    request = Request.parse(packet)
    geometry, generation, tiles = current(db, request.strip)
    state = require_sealed(db, request.strip, request.run)
    slots = select(db, request, geometry)
    request_digest = bind_request(request, slots)
    exists = lookup(db, request.strip, request.work)
    if exists is not None:
        check(exists['fingerprint'] == request_digest, 'work name already bound to different scope', 409)
        return decode(exists, request.strip, request.work) | {'replayed': True}
    replacements = material(db, request.strip, request.run, slots)
    plan = assemble(request, geometry, generation, tiles, replacements, state['receipt'])
    stage(db, request, request_digest, plan)
    return plan | {'replayed': False}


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
