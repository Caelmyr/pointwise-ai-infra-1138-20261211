"""Apply one manual work packet at the renderer and expose its receipt."""

from ..captures.api import require_sealed
from ..contracts import check, name, obj
from ..images.api import current
from ..images.models import render_digest
from ..repairs.api import load
from .api import receipt, release, require_receipt
from .models import apply_instructions, release_view, request, verified, verify_targets


def resolve_instructions(plan, geometry, generation, tiles):
    check(generation == plan['base_generation'], 'prepared work belongs to an older generation', 409)
    return plan['instructions']


def prepare_write(db, strip, work, proof):
    plan = load(db, strip, work)
    geometry, generation, tiles = current(db, strip)
    verified(plan, proof, geometry)
    sealed = require_sealed(db, strip, plan['run'])
    check(sealed['receipt'] == plan['seal'], 'work is bound to a different seal', 409)
    writes = resolve_instructions(plan, geometry, generation, tiles)
    changes = apply_instructions(geometry, tiles, writes)
    verify_targets(plan, changes)
    return plan, generation, tiles, changes, writes


def activate(db, packet):
    strip, work, proof = request(packet)
    earlier = receipt(db, strip, work)
    if earlier is not None:
        check(earlier['proof'] == proof, 'receipt is bound to another proof', 409)
        return earlier | {'replayed': True}
    plan, generation, tiles, changes, writes = prepare_write(db, strip, work, proof)
    return release(db, plan, generation, tiles, changes, writes) | {'replayed': False}


def inspect_receipt(db, packet):
    obj(packet, ('strip', 'work'))
    strip, work = (name(packet[key], key) for key in ('strip', 'work'))
    return require_receipt(db, strip, work)


def preview(db, packet):
    strip, work, proof = request(packet)
    plan, generation, tiles, changes, writes = prepare_write(db, strip, work, proof)
    altered = [slot for slot, replacement in changes.items() if tiles[slot] != replacement]
    return {'strip': strip, 'work': work, 'generation': generation, 'changes': altered,
            'targets': [item['slot'] for item in plan['targets']], 'writes': writes}


def render_receipt(db, packet):
    return release_view(inspect_receipt(db, packet))


def inspect_target(db, packet):
    obj(packet, ('strip', 'work', 'slot'))
    strip, work = (name(packet[key], key) for key in ('strip', 'work'))
    geometry, generation, tiles = current(db, strip)
    plan = load(db, strip, work)
    slot = geometry.slot(packet['slot'])
    recorded = next((item for item in plan['targets'] if item['slot'] == slot), None)
    check(recorded is not None, 'slot was outside the work targets', 404)
    return {'strip': strip, 'work': work, 'generation': generation, 'slot': slot,
            'expected': recorded['after'], 'actual': tiles[slot].hex()}


def compare_receipt(db, packet):
    report = inspect_receipt(db, packet)
    strip, work = report['strip'], report['work']
    plan = load(db, strip, work)
    _, generation, tiles = current(db, strip)
    rows = []
    for target in plan['targets']:
        slot = target['slot']
        observed = tiles[slot].hex()
        rows.append({'slot': slot, 'data': observed, 'matches_approved': observed == target['after']})
    return {'strip': strip, 'work': work, 'generation': generation,
            'installed_generation': report['version']['generation'], 'rows': rows}


def compare_publication(db, packet):
    report = inspect_receipt(db, packet)
    reference = report['version']['digest']
    _, current_generation, image = current(db, report['strip'])
    actual = render_digest(image)
    return {'strip': report['strip'], 'work': report['work'], 'installed_generation': report['version']['generation'],
            'current_generation': current_generation, 'installed_digest': reference, 'current_digest': actual,
            'same_content': reference == actual}
