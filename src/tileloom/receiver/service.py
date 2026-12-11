"""Apply one manual work packet at the renderer and expose its receipt."""

from ..captures.api import require_sealed
from ..contracts import Invalid, check, name, obj
from ..images.api import current
from ..images.models import render_digest
from ..repairs.api import load
from ..repairs.models import instructions as build_instructions
from .api import receipt, release, require_receipt
from .models import apply_instructions, release_view, request, verified, verify_targets


def target_conflicts(plan, tiles):
    """Return target slots whose current bytes drifted from the prepared base."""
    conflicts = []
    for item in plan['targets']:
        slot = item['slot']
        actual = tiles[slot].hex()
        if actual != item['before']:
            conflicts.append({'slot': slot, 'prepared_before': item['before'], 'current': actual})
    return conflicts


def rebased_instructions(plan, geometry, tiles):
    """Rebuild device writes against the current image.

    Target slots always carry the approved ``after`` material.  A ``spans``
    packet only covers target ranges, so its payload is unchanged.  A
    ``stripe`` packet covers the whole band between the first and last target;
    the non-target gap bytes are taken from the current cache so a parallel
    independent layer publication on an unselected neighbour is preserved.
    """
    replacements = {item['slot']: bytes.fromhex(item['after']) for item in plan['targets']}
    return build_instructions(plan['layout'], geometry, tiles, replacements)


def prepare_write(db, strip, work, proof):
    plan = load(db, strip, work)
    geometry, generation, tiles = current(db, strip)
    verified(plan, proof, geometry)
    sealed = require_sealed(db, strip, plan['run'])
    check(sealed['receipt'] == plan['seal'], 'work is bound to a different seal', 409)
    conflicts = target_conflicts(plan, tiles)
    if conflicts:
        raise Invalid(
            'a repair coordinate drifted from the base image seen when the work was prepared; '
            'conflict reported and the existing image kept',
            409, details={'reason': 'target-drift',
                          'base_generation': plan['base_generation'],
                          'current_generation': generation, 'conflicts': conflicts})
    writes = rebased_instructions(plan, geometry, tiles)
    changes = apply_instructions(geometry, tiles, writes)
    verify_targets(plan, changes)
    target_slots = {item['slot'] for item in plan['targets']}
    preserved = sorted(set(changes) - target_slots)
    merge = {
        'mode': 'rebase' if generation != plan['base_generation'] else 'exact',
        'base_generation': plan['base_generation'],
        'current_generation': generation,
        'preserved_neighbor_slots': preserved,
        'executed_commands': len(writes),
        'executed_payload_bytes': sum(len(row['data']) // 2 for row in writes),
    }
    return plan, generation, tiles, changes, writes, merge


def activate(db, packet):
    strip, work, proof = request(packet)
    earlier = receipt(db, strip, work)
    if earlier is not None:
        check(earlier['proof'] == proof, 'receipt is bound to another proof', 409)
        return earlier | {'replayed': True}
    plan, generation, tiles, changes, writes, merge = prepare_write(db, strip, work, proof)
    return release(db, plan, generation, tiles, changes, writes, merge) | {'replayed': False}


def inspect_receipt(db, packet):
    obj(packet, ('strip', 'work'))
    strip, work = (name(packet[key], key) for key in ('strip', 'work'))
    return require_receipt(db, strip, work)


def preview(db, packet):
    strip, work, proof = request(packet)
    plan, generation, tiles, changes, writes, merge = prepare_write(db, strip, work, proof)
    altered = [slot for slot, replacement in changes.items() if tiles[slot] != replacement]
    return {'strip': strip, 'work': work, 'generation': generation, 'changes': altered,
            'targets': [item['slot'] for item in plan['targets']], 'writes': writes,
            'merge': merge}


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
