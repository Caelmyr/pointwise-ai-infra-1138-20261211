"""Inspection views and reviewed tile replacement sources."""

from ..contracts import check, integer, name, obj
from .api import contrast, cross_run, interaction_contrast, mark
from .interaction import ANALYSIS
from .models import Comparison, InteractionQuery, Mark, distribution, extent


def authorize(db, packet):
    request = Mark.parse(packet)
    created = mark(db, request)
    return {'strip': request.strip, 'run': request.run, 'slot': request.slot,
            'replacement': request.replacement, 'created': created}


def report(db, packet):
    # A threshold-bearing diagnose packet is the three-switch interaction
    # report; the original two-mask comparison stays the default path.
    if 'threshold' in packet:
        return interaction_report(db, packet)
    comparison = Comparison.parse(packet)
    strip, run, control, trial = comparison.strip, comparison.run, comparison.control, comparison.trial
    seal, rows = contrast(db, strip, run, control, trial)
    return {'strip': strip, 'run': run, 'seal': seal, 'control': control, 'trial': trial,
            'rows': rows, 'signs': distribution(rows), 'extent': extent(rows),
            'manual_slots': [row['slot'] for row in rows if row['manual_reference'] is not None]}


def interaction_report(db, packet):
    query = InteractionQuery.parse(packet)
    seal, rows, summary = interaction_contrast(
        db, query.strip, query.run, query.threshold, query.slot)
    return {'strip': query.strip, 'run': query.run, 'seal': seal,
            'analysis': ANALYSIS, 'threshold': query.threshold,
            'rows': rows, **summary}


def compare_runs(db, packet):
    obj(packet, ('strip', 'before', 'after'))
    strip, before, after = (name(packet[key], key) for key in ('strip', 'before', 'after'))
    return {'strip': strip, 'before': before, 'after': after, **cross_run(db, strip, before, after)}


def baseline_material(db, packet):
    obj(packet, ('strip', 'run'))
    strip, run = (name(packet[key], key) for key in ('strip', 'run'))
    seal, results = contrast(db, strip, run, '000', '111')
    on_file = [row for row in results if row['manual_reference'] is not None]
    return {
        'strip': strip,
        'run': run,
        'seal': seal,
        'references': [{
            'slot': row['slot'],
            'replacement': row['manual_reference']['replacement'],
            'complete_endpoints': row['comparison']['delta'] is not None,
        } for row in on_file],
    }


def compare_slot(db, packet):
    obj(packet, ('strip', 'run', 'slot'), ('control', 'trial'))
    comparison = Comparison.parse({key: val for key, val in packet.items() if key != 'slot'})
    slot = integer(packet['slot'], 'slot', 0, 127)
    seal, rows = contrast(db, comparison.strip, comparison.run, comparison.control, comparison.trial,
                          slot)
    return {'strip': comparison.strip, 'run': comparison.run, 'seal': seal,
            'control': comparison.control, 'trial': comparison.trial, **rows[0]}


def reference_at(db, packet):
    entry = compare_slot(db, packet)
    check(entry['manual_reference'] is not None, 'no reviewed reference at this slot', 404)
    fields = ('strip', 'run', 'seal', 'slot')
    return {key: entry[key] for key in fields} | entry['manual_reference']
