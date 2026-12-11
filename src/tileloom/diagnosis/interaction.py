"""Three-switch (A/B/C) edge interaction contrast.

The recorded three-bit masks are written ``ABC`` in that order
(``000``..``111``, see :data:`tileloom.captures.models.MASKS`).  For a fixed
A level the B*C interaction is the difference of the C effect at B=1 and
at B=0::

    I_BC(A=a) = (y[a,1,1] - y[a,1,0]) - (y[a,0,1] - y[a,0,0])

The reported quantity is the signed change of that interaction when A is
switched on minus when it is off::

    delta = I_BC(A=1) - I_BC(A=0)

Expanded over the eight sealed readings this is

    y111 - y110 - y101 + y100 - y011 + y010 + y001 - y000.

All eight combinations must come from the same sealed capture and the same
slot.  A missing combination makes the cell incomplete (``delta is None``)
and it can never be auto-selected; a complete cell whose contrast is zero
stays a real, computed zero and is distinguishable from missing evidence.
"""

from ..captures.models import MASKS

#: Mask characters in display order; index 0 is the most significant bit.
BITS = ('A', 'B', 'C')

ANALYSIS = {
    'kind': 'three-switch-bc-interaction',
    'bits': list(BITS),
    'mask_order': list(MASKS),
    'quantity': 'I_BC(A=1) - I_BC(A=0)',
    'direction': 'A-on minus A-off',
    'interaction': 'I_BC(A=a) = (y_a11 - y_a10) - (y_a01 - y_a00)',
    'selection_rule': 'all eight masks present and abs(delta) >= threshold',
}

THRESHOLD_MAX = 10_000_000_000


def quadrant_masks(a):
    """The four ABC masks belonging to one fixed A level, in B/C order."""
    return [f'{a}{b}{c}' for b in (0, 1) for c in (0, 1)]


def bc_interaction(profile, a):
    """Return ``(interaction, missing_masks)`` for one A level.

    ``profile`` maps mask strings to sealed scores for one slot.  When any
    of the four required combinations is absent the interaction is ``None``
    and the missing masks are reported in canonical mask order.
    """
    required = quadrant_masks(a)
    missing = [mask for mask in MASKS if mask in required and mask not in profile]
    if missing:
        return None, missing
    score = lambda b, c: profile[f'{a}{b}{c}']  # noqa: E731 - local notation
    value = (score(1, 1) - score(1, 0)) - (score(0, 1) - score(0, 0))
    return value, []


def cell(profile):
    """Compute the full evidence record for one slot profile."""
    at_off, missing_off = bc_interaction(profile, 0)
    at_on, missing_on = bc_interaction(profile, 1)
    missing = sorted(set(missing_off) | set(missing_on), key=MASKS.index)
    complete = not missing
    delta = at_on - at_off if complete else None
    return {
        'evidence_complete': complete,
        'missing_masks': missing,
        'a_off': at_off,
        'a_on': at_on,
        'delta': delta,
    }


def build_row(slot, profile, reference, threshold):
    """Assemble one coordinate report row."""
    computed = cell(profile)
    delta = computed['delta']
    if not computed['evidence_complete']:
        decision = 'missing_evidence'
        selected = False
    elif abs(delta) >= threshold:
        decision = 'selected'
        selected = True
    else:
        decision = 'below_threshold'
        selected = False
    return {
        'slot': slot,
        'readings': {mask: profile[mask] for mask in MASKS if mask in profile},
        'observed_masks': sorted(profile),
        'evidence_complete': computed['evidence_complete'],
        'missing_masks': computed['missing_masks'],
        'interaction': {
            'a_off': computed['a_off'],
            'a_on': computed['a_on'],
            'delta': delta,
        },
        'threshold': threshold,
        'abs_delta': abs(delta) if delta is not None else None,
        'selected': selected,
        'decision': decision,
        'manual_reference': reference,
        'reference_ready': reference is not None,
    }


def build_rows(slots, samples, references, threshold):
    """Build ordered rows for every requested coordinate."""
    return [build_row(slot, samples.get(slot, {}), references.get(slot), threshold)
            for slot in slots]


def summarize(rows):
    selected = [row['slot'] for row in rows if row['selected']]
    return {
        'threshold': rows[0]['threshold'] if rows else None,
        'selected_slots': selected,
        'selected_count': len(selected),
        'complete_slots': [row['slot'] for row in rows if row['evidence_complete']],
        'missing_slots': [row['slot'] for row in rows if not row['evidence_complete']],
        'zero_delta_slots': [
            row['slot'] for row in rows
            if row['evidence_complete'] and row['interaction']['delta'] == 0],
        'reference_ready_slots': [row['slot'] for row in rows if row['reference_ready']],
        'repair_slots': [row['slot'] for row in rows if row['selected'] and row['reference_ready']],
        'blocked_slots': [row['slot'] for row in rows if row['selected'] and not row['reference_ready']],
        'repairable': bool(selected) and all(row['reference_ready'] for row in rows if row['selected']),
    }
